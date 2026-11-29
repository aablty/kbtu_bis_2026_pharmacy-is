from datetime import UTC, datetime
from decimal import Decimal

from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.csv_export import build_csv
from src.core.exceptions import (
    IdempotencyKeyConflictError,
    InvalidOrderStatusTransitionError,
    MedicineNotFoundError,
    OrderNotFoundError,
    PickupCodeRequiredError,
    PrescriptionNotApprovedError,
    PrescriptionNotFoundError,
    PrescriptionNotOwnedError,
    PrescriptionRequiredError,
)
from src.models.enums import (
    NotificationType,
    OrderStatus,
    OtpPurpose,
    PaymentStatus,
    PrescriptionStatus,
)
from src.models.order import Order
from src.models.order_item import OrderItem
from src.models.order_status_history import OrderStatusHistory
from src.models.payment import Payment
from src.models.stock_batch import OrderItemBatch, StockBatch
from src.models.supplier import Supplier
from src.models.user import User
from src.repositories.batch_repository import BatchRepository
from src.repositories.medicine_repository import MedicineRepository
from src.repositories.order_repository import OrderRepository
from src.repositories.payment_repository import PaymentRepository
from src.repositories.prescription_repository import PrescriptionRepository
from src.repositories.user_repository import UserRepository
from src.schemas.orders import OrderCreate
from src.services.batch_service import BatchService
from src.services.notification_service import NotificationService
from src.services.otp_service import OtpService
from src.services.sale_service import SaleService

# A terminal status (empty set) has no further transitions - COMPLETED and
# CANCELLED are both dead ends by design, matching a real order's lifecycle.
_ALLOWED_TRANSITIONS: dict[OrderStatus, set[OrderStatus]] = {
    OrderStatus.PENDING: {OrderStatus.CONFIRMED, OrderStatus.CANCELLED},
    OrderStatus.CONFIRMED: {OrderStatus.READY, OrderStatus.CANCELLED},
    OrderStatus.READY: {OrderStatus.COMPLETED, OrderStatus.CANCELLED},
    OrderStatus.COMPLETED: set(),
    OrderStatus.CANCELLED: set(),
}


class OrderService:
    def __init__(
        self,
        session: AsyncSession,
        otp_service: OtpService,
        notification_service: NotificationService,
    ) -> None:
        self._session = session
        self._orders = OrderRepository(session)
        self._medicines = MedicineRepository(session)
        self._batches = BatchRepository(session)
        self._batch_service = BatchService(session)
        self._payments = PaymentRepository(session)
        self._prescriptions = PrescriptionRepository(session)
        self._users = UserRepository(session)
        self._sales = SaleService(session, notification_service)
        self._otp = otp_service
        self._notifications = notification_service

    async def place_order(
        self, customer_id: int, data: OrderCreate, idempotency_key: str | None
    ) -> Order:
        if idempotency_key:
            existing = await self._orders.get_by_idempotency_key(idempotency_key)
            if existing is not None:
                # Only a safe replay of this same customer's own request - a
                # match belonging to someone else is a genuine key collision,
                # not something we should ever hand back.
                if existing.customer_id != customer_id:
                    raise IdempotencyKeyConflictError(idempotency_key)
                return existing

        medicines = []
        for item in data.items:
            medicine = await self._medicines.get_by_id(item.medicine_id)
            if medicine is None:
                raise MedicineNotFoundError(item.medicine_id)
            medicines.append(medicine)

        total_amount = sum(
            (
                medicine.price * item.quantity
                for medicine, item in zip(medicines, data.items, strict=True)
            ),
            start=Decimal(0),
        )

        prescription_id: int | None = None
        if any(medicine.requires_prescription for medicine in medicines):
            if data.prescription_id is None:
                raise PrescriptionRequiredError()
            prescription = await self._prescriptions.get_by_id(data.prescription_id)
            if prescription is None:
                raise PrescriptionNotFoundError(data.prescription_id)
            if prescription.customer_id != customer_id:
                raise PrescriptionNotOwnedError(data.prescription_id)
            if prescription.status != PrescriptionStatus.APPROVED:
                raise PrescriptionNotApprovedError(data.prescription_id)
            prescription_id = prescription.prescription_id

        order = Order(
            customer_id=customer_id,
            status=OrderStatus.PENDING,
            fulfillment_type=data.fulfillment_type,
            delivery_address=data.delivery_address,
            prescription_id=prescription_id,
            total_amount=total_amount,
            idempotency_key=idempotency_key,
        )
        self._orders.add(order)
        try:
            # Need order.order_id for the FK rows below - this flush is also
            # where the idempotency_key unique constraint actually fires, not
            # at the final commit, since this INSERT is sent immediately.
            await self._session.flush()
        except IntegrityError:
            # Two concurrent requests with the same key can both pass the
            # check above before either flushes. Whichever loses this race
            # rolls back and returns the winner's order instead of a 500 -
            # the same recovery shape as CategoryService's slug-uniqueness race.
            await self._session.rollback()
            if idempotency_key:
                winner = await self._orders.get_by_idempotency_key(idempotency_key)
                if winner is not None and winner.customer_id == customer_id:
                    return winner
            raise
        self._orders.add_status_history(
            order.order_id, OrderStatus.PENDING, changed_by=customer_id
        )

        for medicine, item in zip(medicines, data.items, strict=True):
            allocations = await self._batch_service.deduct_fefo_atomic(
                medicine, item.quantity
            )
            order_item = OrderItem(
                order_id=order.order_id,
                medicine_id=medicine.medicine_id,
                quantity=item.quantity,
                unit_price=medicine.price,
                medicine_name=medicine.name,
            )
            self._orders.add_item(order_item)
            await (
                self._session.flush()
            )  # need order_item.order_item_id for the ledger rows below
            for batch_id, taken in allocations:
                self._batches.record_allocation(
                    order_item.order_item_id, batch_id, taken
                )
            await self._notifications.notify_staff_low_stock(medicine)

        # Payment is simulated - no real gateway, so it always succeeds instantly
        # and the order moves straight from pending to confirmed.
        self._payments.add(
            Payment(
                order_id=order.order_id,
                amount=total_amount,
                method=data.payment_method,
                status=PaymentStatus.PAID,
                paid_at=datetime.now(UTC),
            )
        )
        order.status = OrderStatus.CONFIRMED
        self._orders.add_status_history(
            order.order_id, OrderStatus.CONFIRMED, changed_by=None
        )

        await self._session.commit()
        return order

    async def get(self, order_id: int) -> Order:
        order = await self._orders.get_by_id(order_id)
        if order is None:
            raise OrderNotFoundError(order_id)
        return order

    async def get_items(self, order_id: int) -> list[OrderItem]:
        return await self._orders.get_items(order_id)

    async def get_history(self, order_id: int) -> list[OrderStatusHistory]:
        return await self._orders.get_history(order_id)

    async def get_history_for_orders(
        self, order_ids: list[int]
    ) -> list[OrderStatusHistory]:
        return await self._orders.get_history_for_orders(order_ids)

    async def get_payment(self, order_id: int) -> Payment | None:
        return await self._payments.get_latest_for_order(order_id)

    async def list_for_customer(self, customer_id: int) -> list[Order]:
        return await self._orders.list_for_customer(customer_id)

    async def list_all(self) -> list[Order]:
        return await self._orders.list_all()

    async def search_by_id(
        self, query: str, limit: int, customer_id: int | None = None
    ) -> list[Order]:
        return await self._orders.search_by_id(query, limit, customer_id)

    async def list_by_date_range(self, start: datetime, end: datetime) -> list[Order]:
        return await self._orders.list_by_date_range(start, end)

    async def export_csv(self, start: datetime, end: datetime) -> str:
        orders = await self.list_by_date_range(start, end)
        rows = [
            [
                order.order_id,
                order.customer_id,
                order.status.value,
                order.fulfillment_type.value,
                order.total_amount,
                order.created_at.isoformat(),
            ]
            for order in orders
        ]
        return build_csv(
            [
                "order_id",
                "customer_id",
                "status",
                "fulfillment_type",
                "total_amount",
                "created_at",
            ],
            rows,
        )

    async def get_items_for_orders(self, order_ids: list[int]) -> list[OrderItem]:
        return await self._orders.get_items_for_orders(order_ids)

    async def get_item_batches(
        self, order_item_ids: list[int]
    ) -> dict[int, list[tuple[OrderItemBatch, StockBatch, Supplier]]]:
        rows = await self._batches.get_allocations_for_order_items(order_item_ids)
        grouped: dict[int, list[tuple[OrderItemBatch, StockBatch, Supplier]]] = {}
        for order_item_id, order_item_batch, batch, supplier in rows:
            grouped.setdefault(order_item_id, []).append(
                (order_item_batch, batch, supplier)
            )
        return grouped

    async def get_payments_for_orders(self, order_ids: list[int]) -> list[Payment]:
        return await self._payments.get_latest_for_orders(order_ids)

    async def get_customers(self, customer_ids: list[int]) -> dict[int, User]:
        """Batch lookup, keyed by user_id - staff views need the customer's
        name/email alongside an order, and this is the one-query way to get
        it for a whole list of orders instead of a lookup per row."""
        return {u.user_id: u for u in await self._users.get_by_ids(customer_ids)}

    async def update_status(
        self,
        order_id: int,
        new_status: OrderStatus,
        changed_by: int | None,
        pickup_code: str | None = None,
    ) -> Order:
        order = await self.get(order_id)
        if new_status not in _ALLOWED_TRANSITIONS[order.status]:
            raise InvalidOrderStatusTransitionError(
                order.status.value, new_status.value
            )

        if order.prescription_id is not None and new_status in (
            OrderStatus.READY,
            OrderStatus.COMPLETED,
        ):
            customer = await self._users.get_by_id(order.customer_id)
            if customer is None:
                # orders.customer_id -> users.user_id is ON DELETE RESTRICT,
                # so this can't actually happen - raised instead of asserted
                # so it can't be silently compiled away under `python -O`.
                raise RuntimeError(
                    f"Order {order.order_id} references a deleted customer"
                )

            if new_status == OrderStatus.READY:
                await self._otp.issue(
                    OtpPurpose.ORDER_PICKUP,
                    customer.email,
                    order_id=order.order_id,
                    phone=customer.phone,
                )
            else:
                if pickup_code is None:
                    raise PickupCodeRequiredError()
                # Verify first, before any other mutation below - same
                # ordering AuthService uses for OTP-gated actions, so a
                # wrong/locked code only ever commits its own attempt_count
                # bump, never a partial order transition.
                await self._otp.verify(
                    OtpPurpose.ORDER_PICKUP,
                    customer.email,
                    pickup_code,
                    order_id=order.order_id,
                )

        if new_status == OrderStatus.CANCELLED:
            for item in await self._orders.get_items(order_id):
                allocations = await self._batches.get_allocations_for_order_item(
                    item.order_item_id
                )
                for allocation in allocations:
                    await self._batches.increment(
                        allocation.batch_id, allocation.quantity
                    )
                await self._medicines.adjust_stock_quantity(
                    item.medicine_id, item.quantity
                )

            # Payment is simulated, so there's no real gateway refund to call -
            # but the record should still reflect that the money isn't owed
            # anymore, rather than leaving a cancelled order showing "paid".
            payment = await self._payments.get_latest_for_order(order_id)
            if payment is not None and payment.status == PaymentStatus.PAID:
                payment.status = PaymentStatus.REFUNDED

        if new_status == OrderStatus.COMPLETED:
            if changed_by is None:
                raise ValueError("completing an order requires an acting employee")
            order_items = await self._orders.get_items(order_id)
            try:
                await self._sales.create_from_order(order, order_items, changed_by)
            except IntegrityError:
                # Two concurrent completion requests can both pass the
                # transition check above before either commits -
                # SALES.order_id's unique constraint catches the loser here.
                # Nothing else in this transaction has been written yet on
                # this path, so rolling back only discards this attempt; the
                # winner already recorded the sale and completed the order,
                # so just return its result instead of erroring.
                await self._session.rollback()
                return await self.get(order_id)

        order.status = new_status
        self._orders.add_status_history(order_id, new_status, changed_by)
        self._notifications.notify_user(
            order.customer_id,
            NotificationType.ORDER_STATUS,
            f"Your order #{order.order_id} is now {new_status.value}.",
            related_id=order.order_id,
            message_key="order_status",
            message_params={"order_id": order.order_id, "status": new_status.value},
        )
        await self._session.commit()
        return order

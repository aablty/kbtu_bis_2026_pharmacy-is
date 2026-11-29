import io
from datetime import UTC, date, datetime, time
from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException, Query, status
from fastapi.responses import StreamingResponse

from src.core.exceptions import (
    IdempotencyKeyConflictError,
    InsufficientStockError,
    InvalidOrderStatusTransitionError,
    MedicineNotFoundError,
    OrderNotFoundError,
    OtpExpiredError,
    OtpInvalidError,
    OtpLockedError,
    PickupCodeRequiredError,
    PrescriptionNotApprovedError,
    PrescriptionNotFoundError,
    PrescriptionNotOwnedError,
    PrescriptionRequiredError,
)
from src.models.enums import UserRole
from src.models.order import Order
from src.models.order_item import OrderItem
from src.models.order_status_history import OrderStatusHistory
from src.models.payment import Payment
from src.models.stock_batch import OrderItemBatch, StockBatch
from src.models.supplier import Supplier
from src.models.user import User
from src.routers.deps import CurrentUser, get_order_service, require_role
from src.schemas.orders import (
    OrderCreate,
    OrderItemBatchResponse,
    OrderItemResponse,
    OrderResponse,
    OrderStatusHistoryResponse,
    OrderStatusUpdateRequest,
    PaymentResponse,
)
from src.services.order_service import OrderService

router = APIRouter(prefix="/orders", tags=["orders"])

OrderServiceDep = Annotated[OrderService, Depends(get_order_service)]
_STAFF_ROLES = (UserRole.ADMIN, UserRole.PHARMACIST, UserRole.CASHIER)


def _to_response(
    order: Order,
    items: list[OrderItem],
    payment: Payment | None,
    history: list[OrderStatusHistory],
    item_batches: dict[int, list[tuple[OrderItemBatch, StockBatch, Supplier]]],
    customer: User | None = None,
) -> OrderResponse:
    return OrderResponse(
        order_id=order.order_id,
        customer_id=order.customer_id,
        customer_name=customer.full_name if customer else None,
        customer_email=customer.email if customer else None,
        status=order.status,
        fulfillment_type=order.fulfillment_type,
        delivery_address=order.delivery_address,
        prescription_id=order.prescription_id,
        total_amount=order.total_amount,
        created_at=order.created_at,
        items=[
            OrderItemResponse(
                order_item_id=item.order_item_id,
                medicine_id=item.medicine_id,
                medicine_name=item.medicine_name,
                quantity=item.quantity,
                unit_price=item.unit_price,
                batches=[
                    OrderItemBatchResponse(
                        batch_id=batch.batch_id,
                        quantity=order_item_batch.quantity,
                        barcode=batch.barcode,
                        expiry_date=batch.expiry_date,
                        supplier_name=supplier.name,
                    )
                    for order_item_batch, batch, supplier in item_batches.get(
                        item.order_item_id, []
                    )
                ],
            )
            for item in items
        ],
        payment=PaymentResponse.model_validate(payment) if payment else None,
        history=[OrderStatusHistoryResponse.model_validate(h) for h in history],
    )


@router.post(
    "",
    response_model=OrderResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_role(UserRole.CUSTOMER))],
)
async def place_order(
    payload: OrderCreate,
    current_user: CurrentUser,
    service: OrderServiceDep,
    idempotency_key: Annotated[
        str | None, Header(alias="Idempotency-Key", max_length=100)
    ] = None,
) -> OrderResponse:
    try:
        order = await service.place_order(
            current_user.user_id, payload, idempotency_key
        )
    except MedicineNotFoundError:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Medicine not found") from None
    except InsufficientStockError as exc:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"Insufficient stock for medicine {exc.medicine_id}",
        ) from None
    except IdempotencyKeyConflictError:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "Idempotency key already used for a different order",
        ) from None
    except PrescriptionRequiredError:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            "One or more items require an approved prescription_id",
        ) from None
    except PrescriptionNotFoundError:
        raise HTTPException(
            status.HTTP_404_NOT_FOUND, "Prescription not found"
        ) from None
    except PrescriptionNotOwnedError:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN, "Prescription does not belong to you"
        ) from None
    except PrescriptionNotApprovedError:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST, "Prescription has not been approved"
        ) from None
    items = await service.get_items(order.order_id)
    item_batches = await service.get_item_batches([i.order_item_id for i in items])
    payment = await service.get_payment(order.order_id)
    history = await service.get_history(order.order_id)
    customer = (await service.get_customers([order.customer_id])).get(order.customer_id)
    return _to_response(order, items, payment, history, item_batches, customer)


@router.get("", response_model=list[OrderResponse])
async def list_orders(
    current_user: CurrentUser, service: OrderServiceDep
) -> list[OrderResponse]:
    """Customers see only their own orders; staff see every order - they
    need the full queue to process fulfillment."""
    orders = (
        await service.list_all()
        if current_user.role in _STAFF_ROLES
        else await service.list_for_customer(current_user.user_id)
    )
    order_ids = [o.order_id for o in orders]
    items_by_order: dict[int, list[OrderItem]] = {oid: [] for oid in order_ids}
    for item in await service.get_items_for_orders(order_ids):
        items_by_order[item.order_id].append(item)
    payment_by_order = {
        p.order_id: p for p in await service.get_payments_for_orders(order_ids)
    }
    history_by_order: dict[int, list[OrderStatusHistory]] = {
        oid: [] for oid in order_ids
    }
    for entry in await service.get_history_for_orders(order_ids):
        history_by_order[entry.order_id].append(entry)
    all_item_ids = [
        item.order_item_id for items in items_by_order.values() for item in items
    ]
    item_batches = await service.get_item_batches(all_item_ids)
    customers_by_id = await service.get_customers(
        list({order.customer_id for order in orders})
    )

    return [
        _to_response(
            order,
            items_by_order[order.order_id],
            payment_by_order.get(order.order_id),
            history_by_order[order.order_id],
            item_batches,
            customers_by_id.get(order.customer_id),
        )
        for order in orders
    ]


@router.get(
    "/export",
    dependencies=[Depends(require_role(*_STAFF_ROLES))],
)
async def export_orders(
    service: OrderServiceDep,
    date_from: Annotated[date, Query(alias="from")],
    date_to: Annotated[date, Query(alias="to")],
) -> StreamingResponse:
    start = datetime.combine(date_from, time.min, tzinfo=UTC)
    end = datetime.combine(date_to, time.max, tzinfo=UTC)
    csv_text = await service.export_csv(start, end)

    return StreamingResponse(
        io.StringIO(csv_text),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=orders.csv"},
    )


@router.get("/{order_id}", response_model=OrderResponse)
async def get_order(
    order_id: int, current_user: CurrentUser, service: OrderServiceDep
) -> OrderResponse:
    try:
        order = await service.get(order_id)
    except OrderNotFoundError:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Order not found") from None

    is_owner = order.customer_id == current_user.user_id
    if not is_owner and current_user.role not in _STAFF_ROLES:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Not your order")

    items = await service.get_items(order_id)
    item_batches = await service.get_item_batches([i.order_item_id for i in items])
    payment = await service.get_payment(order_id)
    history = await service.get_history(order.order_id)
    customer = (await service.get_customers([order.customer_id])).get(order.customer_id)
    return _to_response(order, items, payment, history, item_batches, customer)


@router.patch(
    "/{order_id}/status",
    response_model=OrderResponse,
    dependencies=[Depends(require_role(*_STAFF_ROLES))],
)
async def update_order_status(
    order_id: int,
    payload: OrderStatusUpdateRequest,
    current_user: CurrentUser,
    service: OrderServiceDep,
) -> OrderResponse:
    try:
        order = await service.update_status(
            order_id, payload.status, current_user.user_id, payload.pickup_code
        )
    except OrderNotFoundError:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Order not found") from None
    except InvalidOrderStatusTransitionError as exc:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            f"Cannot move an order from {exc.from_status} to {exc.to_status}",
        ) from None
    except PickupCodeRequiredError:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            "This order requires a pickup_code to complete",
        ) from None
    except OtpInvalidError:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Incorrect code") from None
    except OtpExpiredError:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Code has expired") from None
    except OtpLockedError:
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS, "Too many failed attempts"
        ) from None
    items = await service.get_items(order_id)
    item_batches = await service.get_item_batches([i.order_item_id for i in items])
    payment = await service.get_payment(order_id)
    history = await service.get_history(order.order_id)
    customer = (await service.get_customers([order.customer_id])).get(order.customer_id)
    return _to_response(order, items, payment, history, item_batches, customer)

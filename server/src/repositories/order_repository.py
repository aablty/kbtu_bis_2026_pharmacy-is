from datetime import datetime

from sqlalchemy import cast, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.types import String

from src.models.enums import OrderStatus
from src.models.order import Order
from src.models.order_item import OrderItem
from src.models.order_status_history import OrderStatusHistory


class OrderRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    def add(self, order: Order) -> None:
        self._session.add(order)

    def add_item(self, item: OrderItem) -> None:
        self._session.add(item)

    def add_status_history(
        self, order_id: int, status: OrderStatus, changed_by: int | None
    ) -> None:
        self._session.add(
            OrderStatusHistory(order_id=order_id, status=status, changed_by=changed_by)
        )

    async def get_history(self, order_id: int) -> list[OrderStatusHistory]:
        result = await self._session.execute(
            select(OrderStatusHistory)
            .where(OrderStatusHistory.order_id == order_id)
            .order_by(OrderStatusHistory.changed_at, OrderStatusHistory.history_id)
        )
        return list(result.scalars().all())

    async def get_history_for_orders(
        self, order_ids: list[int]
    ) -> list[OrderStatusHistory]:
        if not order_ids:
            return []
        result = await self._session.execute(
            select(OrderStatusHistory)
            .where(OrderStatusHistory.order_id.in_(order_ids))
            .order_by(OrderStatusHistory.changed_at, OrderStatusHistory.history_id)
        )
        return list(result.scalars().all())

    async def get_by_id(self, order_id: int) -> Order | None:
        return await self._session.get(Order, order_id)

    async def get_by_idempotency_key(self, idempotency_key: str) -> Order | None:
        result = await self._session.execute(
            select(Order).where(Order.idempotency_key == idempotency_key)
        )
        return result.scalar_one_or_none()

    async def list_for_customer(self, customer_id: int) -> list[Order]:
        result = await self._session.execute(
            select(Order)
            .where(Order.customer_id == customer_id)
            .order_by(Order.created_at.desc())
        )
        return list(result.scalars().all())

    async def list_all(self) -> list[Order]:
        result = await self._session.execute(
            select(Order).order_by(Order.created_at.desc())
        )
        return list(result.scalars().all())

    async def list_by_date_range(
        self, start: datetime, end: datetime, limit: int = 50_000
    ) -> list[Order]:
        # shortcut: a hard cap instead of true pagination/streaming - a
        # student-project exam app, not a production system; revisit with
        # chunked streaming if exports ever need to exceed this.
        result = await self._session.execute(
            select(Order)
            .where(Order.created_at >= start, Order.created_at <= end)
            .order_by(Order.created_at.desc())
            .limit(limit)
        )
        return list(result.scalars().all())

    async def search_by_id(
        self, query: str, limit: int, customer_id: int | None = None
    ) -> list[Order]:
        """Partial/exact match on order_id - orders have no separate human
        number, so the PK cast to text is what a search bar matches against."""
        stmt = (
            select(Order)
            .where(cast(Order.order_id, String).ilike(f"%{query}%"))
            .order_by(Order.created_at.desc())
            .limit(limit)
        )
        if customer_id is not None:
            stmt = stmt.where(Order.customer_id == customer_id)
        result = await self._session.execute(stmt)
        return list(result.scalars().all())

    async def get_items(self, order_id: int) -> list[OrderItem]:
        result = await self._session.execute(
            select(OrderItem).where(OrderItem.order_id == order_id)
        )
        return list(result.scalars().all())

    async def get_items_for_orders(self, order_ids: list[int]) -> list[OrderItem]:
        if not order_ids:
            return []
        result = await self._session.execute(
            select(OrderItem).where(OrderItem.order_id.in_(order_ids))
        )
        return list(result.scalars().all())

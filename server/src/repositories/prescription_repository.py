from sqlalchemy import cast, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.types import String

from src.models.prescription import Prescription


class PrescriptionRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    def add(self, prescription: Prescription) -> None:
        self._session.add(prescription)

    async def get_by_id(self, prescription_id: int) -> Prescription | None:
        return await self._session.get(Prescription, prescription_id)

    async def list_for_customer(self, customer_id: int) -> list[Prescription]:
        result = await self._session.execute(
            select(Prescription)
            .where(Prescription.customer_id == customer_id)
            .order_by(Prescription.created_at.desc())
        )
        return list(result.scalars().all())

    async def list_all(self) -> list[Prescription]:
        result = await self._session.execute(
            select(Prescription).order_by(Prescription.created_at.desc())
        )
        return list(result.scalars().all())

    async def search_by_id(
        self, query: str, limit: int, customer_id: int | None = None
    ) -> list[Prescription]:
        """Partial/exact match on prescription_id - file_url is an opaque
        storage URL, not a human-chosen filename, so the PK is what a
        search bar matches against."""
        stmt = (
            select(Prescription)
            .where(cast(Prescription.prescription_id, String).ilike(f"%{query}%"))
            .order_by(Prescription.created_at.desc())
            .limit(limit)
        )
        if customer_id is not None:
            stmt = stmt.where(Prescription.customer_id == customer_id)
        result = await self._session.execute(stmt)
        return list(result.scalars().all())

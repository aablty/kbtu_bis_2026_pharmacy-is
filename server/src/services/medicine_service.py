from decimal import Decimal

from sqlalchemy.ext.asyncio import AsyncSession

from src.core.csv_export import build_csv, csv_safe
from src.core.exceptions import (
    CategoryNotFoundError,
    CategoryNotLeafError,
    MedicineNotFoundError,
    SupplierNotFoundError,
)
from src.models.medicine import Medicine
from src.repositories.category_repository import CategoryRepository
from src.repositories.medicine_repository import MedicineRepository
from src.repositories.supplier_repository import SupplierRepository
from src.schemas.catalog import MedicineCreate, MedicineUpdate

# shortcut: a high but finite cap on a single export, not true pagination -
# a student-project exam app, not a production system; a documented cap is
# enough here, matching the one OrderService.export_csv uses.
EXPORT_ROW_CAP = 1_000_000


class MedicineService:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session
        self._repo = MedicineRepository(session)
        self._categories = CategoryRepository(session)
        self._suppliers = SupplierRepository(session)

    async def _require_references_exist(
        self, category_id: int, supplier_id: int
    ) -> None:
        if await self._categories.get_by_id(category_id) is None:
            raise CategoryNotFoundError(category_id)
        if await self._suppliers.get_by_id(supplier_id) is None:
            raise SupplierNotFoundError(supplier_id)
        # MEDICINES.category_id must always point at a leaf category - a medicine
        # filed under a branch/root would be invisible to searches scoped more
        # narrowly than that branch, and ambiguous about where it actually sits
        # in the tree.
        if await self._categories.has_children(category_id):
            raise CategoryNotLeafError(category_id)

    async def create(self, data: MedicineCreate) -> Medicine:
        await self._require_references_exist(data.category_id, data.supplier_id)
        medicine = Medicine(**data.model_dump())
        self._repo.add(medicine)
        await self._session.commit()
        return medicine

    async def get(self, medicine_id: int) -> Medicine:
        medicine = await self._repo.get_by_id(medicine_id)
        if medicine is None:
            raise MedicineNotFoundError(medicine_id)
        return medicine

    async def search(
        self,
        *,
        q: str | None,
        category_id: int | None,
        requires_prescription: bool | None,
        in_stock: bool = False,
        min_price: Decimal | None = None,
        max_price: Decimal | None = None,
        limit: int,
        offset: int,
        after: tuple[str, int] | None = None,
        sort: str = "name",
    ) -> tuple[list[Medicine], int, bool]:
        """-> (items, total, has_more)."""
        category_ids = None
        if category_id is not None:
            if await self._categories.get_by_id(category_id) is None:
                raise CategoryNotFoundError(category_id)
            category_ids = await self._categories.get_descendant_ids(category_id)

        filters = {
            "q": q,
            "category_ids": category_ids,
            "requires_prescription": requires_prescription,
            "in_stock": in_stock,
            "min_price": min_price,
            "max_price": max_price,
        }
        rows = await self._repo.search(
            **filters, limit=limit + 1, offset=offset, after=after, sort=sort
        )  # one extra row tells us whether a next page exists
        total = await self._repo.count(**filters)
        return rows[:limit], total, len(rows) > limit

    async def export_csv(
        self,
        *,
        q: str | None,
        category_id: int | None,
        requires_prescription: bool | None,
        in_stock: bool = False,
        min_price: Decimal | None = None,
        max_price: Decimal | None = None,
    ) -> str:
        items, _total, _has_more = await self.search(
            q=q,
            category_id=category_id,
            requires_prescription=requires_prescription,
            in_stock=in_stock,
            min_price=min_price,
            max_price=max_price,
            limit=EXPORT_ROW_CAP,
            offset=0,
            sort="name",
        )
        rows = [
            [
                m.medicine_id,
                csv_safe(m.name),
                csv_safe(m.manufacturer or ""),
                m.price,
                m.requires_prescription,
                m.stock_quantity,
                m.category_id,
                m.supplier_id,
            ]
            for m in items
        ]
        return build_csv(
            [
                "medicine_id",
                "name",
                "manufacturer",
                "price",
                "requires_prescription",
                "stock_quantity",
                "category_id",
                "supplier_id",
            ],
            rows,
        )

    async def update(self, medicine_id: int, data: MedicineUpdate) -> Medicine:
        medicine = await self.get(medicine_id)
        fields = data.model_dump(exclude_unset=True)

        category_id = fields.get("category_id", medicine.category_id)
        supplier_id = fields.get("supplier_id", medicine.supplier_id)
        if "category_id" in fields or "supplier_id" in fields:
            await self._require_references_exist(category_id, supplier_id)

        for field, value in fields.items():
            setattr(medicine, field, value)

        await self._session.commit()
        return medicine

    async def delete(self, medicine_id: int) -> None:
        medicine = await self.get(medicine_id)
        await self._session.delete(medicine)
        await self._session.commit()

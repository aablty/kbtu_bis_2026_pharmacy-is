from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel

from src.models.enums import OrderStatus, PrescriptionStatus


class MedicineSearchResult(BaseModel):
    medicine_id: int
    name: str
    manufacturer: str | None
    price: Decimal

    model_config = {"from_attributes": True}


class OrderSearchResult(BaseModel):
    order_id: int
    status: OrderStatus
    total_amount: Decimal
    created_at: datetime

    model_config = {"from_attributes": True}


class PrescriptionSearchResult(BaseModel):
    prescription_id: int
    status: PrescriptionStatus
    created_at: datetime

    model_config = {"from_attributes": True}


class CombinedSearchResponse(BaseModel):
    medicines: list[MedicineSearchResult]
    orders: list[OrderSearchResult]
    prescriptions: list[PrescriptionSearchResult]

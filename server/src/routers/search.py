from typing import Annotated

from fastapi import APIRouter, Depends, Query

from src.models.enums import UserRole
from src.routers.deps import (
    CurrentUser,
    get_medicine_service,
    get_order_service,
    get_prescription_service,
)
from src.schemas.search import (
    CombinedSearchResponse,
    MedicineSearchResult,
    OrderSearchResult,
    PrescriptionSearchResult,
)
from src.services.medicine_service import MedicineService
from src.services.order_service import OrderService
from src.services.prescription_service import PrescriptionService

router = APIRouter(tags=["search"])

_STAFF_ROLES = (UserRole.ADMIN, UserRole.PHARMACIST, UserRole.CASHIER)
_GROUP_LIMIT = 10


@router.get("/search", response_model=CombinedSearchResponse)
async def combined_search(
    current_user: CurrentUser,
    medicine_service: Annotated[MedicineService, Depends(get_medicine_service)],
    order_service: Annotated[OrderService, Depends(get_order_service)],
    prescription_service: Annotated[
        PrescriptionService, Depends(get_prescription_service)
    ],
    q: Annotated[str, Query(min_length=1, max_length=120)],
) -> CombinedSearchResponse:
    """Live-as-you-type search across medicines (by name), orders and
    prescriptions (by id). Staff get results across every customer; a
    customer's order/prescription results are scoped to their own."""
    customer_id = None if current_user.role in _STAFF_ROLES else current_user.user_id

    medicines, _, _ = await medicine_service.search(
        q=q,
        category_id=None,
        requires_prescription=None,
        limit=_GROUP_LIMIT,
        offset=0,
    )
    orders = await order_service.search_by_id(q, _GROUP_LIMIT, customer_id)
    prescriptions = await prescription_service.search_by_id(
        q, _GROUP_LIMIT, customer_id
    )

    return CombinedSearchResponse(
        medicines=[MedicineSearchResult.model_validate(m) for m in medicines],
        orders=[OrderSearchResult.model_validate(o) for o in orders],
        prescriptions=[
            PrescriptionSearchResult.model_validate(p) for p in prescriptions
        ],
    )

from datetime import UTC, datetime

from sqlalchemy.ext.asyncio import AsyncSession

from src.core.exceptions import (
    FileTooLargeError,
    InvalidFileTypeError,
    PrescriptionAlreadyReviewedError,
    PrescriptionNotFoundError,
)
from src.core.file_storage import FileStorage
from src.models.enums import NotificationType, PrescriptionStatus
from src.models.prescription import Prescription
from src.models.user import User
from src.repositories.prescription_repository import PrescriptionRepository
from src.repositories.user_repository import UserRepository
from src.services.notification_service import NotificationService

_ALLOWED_CONTENT_TYPES = {"image/jpeg", "image/png", "application/pdf"}
# Public (no leading underscore) - the router reads at most this many bytes
# + 1 so an oversized upload is rejected without ever buffering it in full.
MAX_FILE_SIZE_BYTES = 10 * 1024 * 1024


class PrescriptionService:
    def __init__(
        self,
        session: AsyncSession,
        file_storage: FileStorage,
        notification_service: NotificationService,
    ) -> None:
        self._session = session
        self._repo = PrescriptionRepository(session)
        self._users = UserRepository(session)
        self._storage = file_storage
        self._notifications = notification_service

    async def get_customers(self, customer_ids: list[int]) -> dict[int, User]:
        """Batch lookup, keyed by user_id - see OrderService.get_customers
        for why this is batched rather than one lookup per prescription."""
        return {u.user_id: u for u in await self._users.get_by_ids(customer_ids)}

    async def upload(
        self, customer_id: int, filename: str, content_type: str, content: bytes
    ) -> Prescription:
        if content_type not in _ALLOWED_CONTENT_TYPES:
            raise InvalidFileTypeError(content_type)
        if len(content) > MAX_FILE_SIZE_BYTES:
            raise FileTooLargeError()

        file_url = await self._storage.upload(content, filename, content_type)
        prescription = Prescription(customer_id=customer_id, file_url=file_url)
        self._repo.add(prescription)
        await self._session.commit()
        return prescription

    async def get(self, prescription_id: int) -> Prescription:
        prescription = await self._repo.get_by_id(prescription_id)
        if prescription is None:
            raise PrescriptionNotFoundError(prescription_id)
        return prescription

    async def list_for_customer(self, customer_id: int) -> list[Prescription]:
        return await self._repo.list_for_customer(customer_id)

    async def list_all(self) -> list[Prescription]:
        return await self._repo.list_all()

    async def search_by_id(
        self, query: str, limit: int, customer_id: int | None = None
    ) -> list[Prescription]:
        return await self._repo.search_by_id(query, limit, customer_id)

    async def review(
        self, prescription_id: int, reviewer_id: int, approve: bool, reason: str | None
    ) -> Prescription:
        prescription = await self.get(prescription_id)
        if prescription.status != PrescriptionStatus.PENDING:
            raise PrescriptionAlreadyReviewedError(
                f"Prescription {prescription_id} was already reviewed"
            )

        prescription.status = (
            PrescriptionStatus.APPROVED if approve else PrescriptionStatus.REJECTED
        )
        prescription.reviewed_by = reviewer_id
        prescription.reviewed_at = datetime.now(UTC)
        prescription.rejection_reason = None if approve else reason

        message = f"Your prescription has been {prescription.status.value}."
        if not approve and reason:
            message += f" Reason: {reason}"
        self._notifications.notify_user(
            prescription.customer_id,
            NotificationType.PRESCRIPTION_STATUS,
            message,
            related_id=prescription.prescription_id,
            message_key=(
                "prescription_approved" if approve else "prescription_rejected"
            ),
            message_params={"reason": reason or ""} if not approve else None,
        )

        await self._session.commit()
        return prescription

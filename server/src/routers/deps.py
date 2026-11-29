from collections.abc import Callable
from typing import Annotated

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.database import get_db
from src.core.email import EmailSender, get_email_sender
from src.core.file_storage import FileStorage, get_file_storage
from src.core.security import TokenType, decode_token
from src.core.whatsapp import WhatsappSender, get_whatsapp_sender
from src.models.enums import UserRole
from src.models.user import User
from src.repositories.user_repository import UserRepository
from src.services.analytics_service import AnalyticsService
from src.services.auth_service import AuthService
from src.services.batch_service import BatchService
from src.services.category_service import CategoryService
from src.services.medicine_service import MedicineService
from src.services.notification_service import NotificationService
from src.services.order_service import OrderService
from src.services.otp_service import OtpService
from src.services.prescription_service import PrescriptionService
from src.services.sale_service import SaleService
from src.services.supplier_service import SupplierService

# HTTPBearer, not OAuth2PasswordBearer: this API takes JSON {email, password}
# at /auth/login, not OAuth2PasswordRequestForm's form-encoded
# username/password. OAuth2PasswordBearer's Swagger "Authorize" dialog always
# labels its fields "username"/"password" per the OAuth2 spec and POSTs them
# form-encoded - that doesn't match this login endpoint at all. HTTPBearer's
# dialog is just a single token field: call /auth/login's "Try it out" to get
# a token, paste it there.
_bearer_scheme = HTTPBearer(auto_error=False)

DbSession = Annotated[AsyncSession, Depends(get_db)]


def get_otp_service(
    session: DbSession,
    email_sender: Annotated[EmailSender, Depends(get_email_sender)],
    whatsapp_sender: Annotated[WhatsappSender, Depends(get_whatsapp_sender)],
) -> OtpService:
    return OtpService(session, email_sender, whatsapp_sender)


def get_auth_service(
    session: DbSession, otp_service: Annotated[OtpService, Depends(get_otp_service)]
) -> AuthService:
    return AuthService(session, otp_service)


def get_supplier_service(session: DbSession) -> SupplierService:
    return SupplierService(session)


def get_batch_service(session: DbSession) -> BatchService:
    return BatchService(session)


def get_analytics_service(session: DbSession) -> AnalyticsService:
    return AnalyticsService(session)


def get_category_service(session: DbSession) -> CategoryService:
    return CategoryService(session)


def get_medicine_service(session: DbSession) -> MedicineService:
    return MedicineService(session)


def get_notification_service(
    session: DbSession,
    whatsapp_sender: Annotated[WhatsappSender, Depends(get_whatsapp_sender)],
) -> NotificationService:
    return NotificationService(session, whatsapp_sender)


def get_order_service(
    session: DbSession,
    otp_service: Annotated[OtpService, Depends(get_otp_service)],
    notification_service: Annotated[
        NotificationService, Depends(get_notification_service)
    ],
) -> OrderService:
    return OrderService(session, otp_service, notification_service)


def get_sale_service(
    session: DbSession,
    notification_service: Annotated[
        NotificationService, Depends(get_notification_service)
    ],
) -> SaleService:
    return SaleService(session, notification_service)


def get_prescription_service(
    session: DbSession,
    file_storage: Annotated[FileStorage, Depends(get_file_storage)],
    notification_service: Annotated[
        NotificationService, Depends(get_notification_service)
    ],
) -> PrescriptionService:
    return PrescriptionService(session, file_storage, notification_service)


async def get_current_user(
    credentials: Annotated[
        HTTPAuthorizationCredentials | None, Depends(_bearer_scheme)
    ],
    session: DbSession,
) -> User:
    credentials_error = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )
    if credentials is None:
        raise credentials_error
    token = credentials.credentials

    try:
        payload = decode_token(token)
    except jwt.PyJWTError:
        raise credentials_error from None

    if payload.get("type") != TokenType.ACCESS.value:
        raise credentials_error

    user = await UserRepository(session).get_by_id(int(payload["sub"]))
    if user is None or not user.is_active:
        raise credentials_error
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]


def require_role(*roles: UserRole) -> Callable[[CurrentUser], User]:
    def checker(user: CurrentUser) -> User:
        if user.role not in roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="You do not have permission to perform this action",
            )
        return user

    return checker

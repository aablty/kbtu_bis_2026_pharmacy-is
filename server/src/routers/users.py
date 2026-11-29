from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status

from src.core.exceptions import (
    CannotModifyOwnAccountError,
    InvalidCurrentPasswordError,
    PasswordNotSetError,
    PhoneAlreadyRegisteredError,
    UserNotFoundError,
)
from src.models.enums import UserRole
from src.routers.deps import CurrentUser, get_auth_service, require_role
from src.schemas.auth import (
    AdminUserListResponse,
    AdminUserUpdate,
    AdminUserView,
    MessageResponse,
    NotificationPrefsUpdate,
    PasswordChangeRequest,
    UserProfile,
    UserSearchResult,
    UserUpdate,
)
from src.services.auth_service import AuthService

router = APIRouter(prefix="/users", tags=["users"])
admin_router = APIRouter(
    prefix="/admin/users",
    tags=["admin"],
    dependencies=[Depends(require_role(UserRole.ADMIN))],
)

AuthServiceDep = Annotated[AuthService, Depends(get_auth_service)]
_STAFF_ROLES = (UserRole.ADMIN, UserRole.PHARMACIST, UserRole.CASHIER)


@router.get(
    "/search",
    response_model=list[UserSearchResult],
    dependencies=[Depends(require_role(*_STAFF_ROLES))],
)
async def search_users(
    auth_service: AuthServiceDep,
    q: Annotated[str, Query(min_length=1, max_length=120)],
    limit: Annotated[int, Query(ge=1, le=50)] = 10,
) -> list[UserSearchResult]:
    users = await auth_service.search_users(q, limit)
    return [UserSearchResult.model_validate(user) for user in users]


@router.get("/me", response_model=UserProfile)
async def get_my_profile(current_user: CurrentUser) -> UserProfile:
    return UserProfile.model_validate(current_user)


@router.patch("/me", response_model=UserProfile)
async def update_my_profile(
    payload: UserUpdate, current_user: CurrentUser, auth_service: AuthServiceDep
) -> UserProfile:
    try:
        user = await auth_service.update_profile(
            current_user, payload.model_dump(exclude_unset=True)
        )
    except PhoneAlreadyRegisteredError:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "Phone number already registered"
        ) from None
    return UserProfile.model_validate(user)


@router.patch("/me/notification-prefs", response_model=UserProfile)
async def update_my_notification_prefs(
    payload: NotificationPrefsUpdate,
    current_user: CurrentUser,
    auth_service: AuthServiceDep,
) -> UserProfile:
    user = await auth_service.update_profile(
        current_user, payload.model_dump(exclude_unset=True)
    )
    return UserProfile.model_validate(user)


@router.post("/me/password", response_model=MessageResponse)
async def change_my_password(
    payload: PasswordChangeRequest,
    current_user: CurrentUser,
    auth_service: AuthServiceDep,
) -> MessageResponse:
    try:
        await auth_service.change_password(
            current_user, payload.current_password, payload.new_password
        )
    except InvalidCurrentPasswordError:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST, "Current password is incorrect"
        ) from None
    except PasswordNotSetError:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            "This account has no password yet - set one with forgot password",
        ) from None
    return MessageResponse(message="Password changed")


@admin_router.get("", response_model=AdminUserListResponse)
async def list_users_admin(
    auth_service: AuthServiceDep,
    q: Annotated[str | None, Query(max_length=120)] = None,
    role: UserRole | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> AdminUserListResponse:
    users, total = await auth_service.list_users_admin(q, role, limit, offset)
    return AdminUserListResponse(
        items=[AdminUserView.model_validate(u) for u in users], total=total
    )


@admin_router.get("/{user_id}", response_model=AdminUserView)
async def get_user_admin(user_id: int, auth_service: AuthServiceDep) -> AdminUserView:
    try:
        user = await auth_service.get_user_admin(user_id)
    except UserNotFoundError:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "User not found") from None
    return AdminUserView.model_validate(user)


@admin_router.patch("/{user_id}", response_model=AdminUserView)
async def update_user_admin(
    user_id: int,
    payload: AdminUserUpdate,
    current_user: CurrentUser,
    auth_service: AuthServiceDep,
) -> AdminUserView:
    try:
        user = await auth_service.update_user_admin(
            current_user, user_id, payload.role, payload.is_active
        )
    except CannotModifyOwnAccountError:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            "You cannot change your own role or deactivate your own account",
        ) from None
    except UserNotFoundError:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "User not found") from None
    return AdminUserView.model_validate(user)

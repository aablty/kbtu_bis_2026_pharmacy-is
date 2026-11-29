from typing import Annotated

import jwt
from fastapi import APIRouter, Depends, HTTPException, Request, status

from src.core.exceptions import (
    AccountDeactivatedError,
    EmailAlreadyRegisteredError,
    EmailNotVerifiedError,
    GoogleTokenInvalidError,
    InvalidCredentialsError,
    OtpCooldownError,
    OtpExpiredError,
    OtpInvalidError,
    OtpLockedError,
    PhoneAlreadyRegisteredError,
    UserNotFoundError,
)
from src.core.rate_limit import check_rate_limit, record_attempt
from src.core.security import TokenType, create_access_token, decode_token
from src.repositories.user_repository import UserRepository
from src.routers.deps import DbSession, get_auth_service
from src.schemas.auth import (
    ForgotPasswordRequest,
    GoogleLoginRequest,
    LoginRequest,
    MessageResponse,
    RefreshRequest,
    RegisterRequest,
    RegisterResponse,
    ResetPasswordRequest,
    TokenPair,
    VerifyEmailRequest,
)
from src.services.auth_service import AuthService

router = APIRouter(prefix="/auth", tags=["auth"])

AuthServiceDep = Annotated[AuthService, Depends(get_auth_service)]


def _check_login_rate_limit(request: Request, payload: LoginRequest) -> LoginRequest:
    check_rate_limit(request, payload.email, "login")
    return payload


def _check_verify_email_rate_limit(
    request: Request, payload: VerifyEmailRequest
) -> VerifyEmailRequest:
    check_rate_limit(request, payload.email, "verify-email")
    return payload


def _check_reset_password_rate_limit(
    request: Request, payload: ResetPasswordRequest
) -> ResetPasswordRequest:
    check_rate_limit(request, payload.email, "reset-password")
    return payload


def _check_resend_verification_rate_limit(
    request: Request, payload: ForgotPasswordRequest
) -> ForgotPasswordRequest:
    # resend-verification never exposes success vs. failure to the caller,
    # so every call counts as an attempt (otherwise nothing would ever
    # increment the counter). Its own purpose keeps it from sharing a bucket
    # with the unrelated forgot-password/login actions for the same email.
    check_rate_limit(request, payload.email, "resend-verification")
    record_attempt(request, payload.email, "resend-verification")
    return payload


def _check_forgot_password_rate_limit(
    request: Request, payload: ForgotPasswordRequest
) -> ForgotPasswordRequest:
    check_rate_limit(request, payload.email, "forgot-password")
    record_attempt(request, payload.email, "forgot-password")
    return payload


@router.post(
    "/register", response_model=RegisterResponse, status_code=status.HTTP_201_CREATED
)
async def register(
    payload: RegisterRequest, auth_service: AuthServiceDep
) -> RegisterResponse:
    try:
        user = await auth_service.register(
            payload.email, payload.password, payload.full_name, payload.phone
        )
    except EmailAlreadyRegisteredError:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "Email already registered"
        ) from None
    except PhoneAlreadyRegisteredError:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "Phone number already registered"
        ) from None
    return RegisterResponse(user_id=user.user_id, email=user.email)


@router.post("/resend-verification", response_model=MessageResponse)
async def resend_verification(
    payload: Annotated[
        ForgotPasswordRequest, Depends(_check_resend_verification_rate_limit)
    ],
    auth_service: AuthServiceDep,
) -> MessageResponse:
    await auth_service.resend_verification(payload.email)
    return MessageResponse(
        message="If that email is awaiting verification, a new code has been sent."
    )


@router.post("/verify-email", response_model=MessageResponse)
async def verify_email(
    request: Request,
    payload: Annotated[VerifyEmailRequest, Depends(_check_verify_email_rate_limit)],
    auth_service: AuthServiceDep,
) -> MessageResponse:
    try:
        await auth_service.verify_email(payload.email, payload.code)
    except UserNotFoundError:
        record_attempt(request, payload.email, "verify-email")
        raise HTTPException(status.HTTP_404_NOT_FOUND, "User not found") from None
    except OtpExpiredError:
        record_attempt(request, payload.email, "verify-email")
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Code has expired") from None
    except OtpLockedError:
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS, "Too many attempts"
        ) from None
    except OtpInvalidError:
        record_attempt(request, payload.email, "verify-email")
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Incorrect code") from None
    return MessageResponse(message="Email verified. You can now log in.")


@router.post("/login", response_model=TokenPair)
async def login(
    request: Request,
    payload: Annotated[LoginRequest, Depends(_check_login_rate_limit)],
    auth_service: AuthServiceDep,
) -> TokenPair:
    try:
        return await auth_service.login(payload.email, payload.password)
    except InvalidCredentialsError:
        record_attempt(request, payload.email, "login")
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED, "Invalid email or password"
        ) from None
    except EmailNotVerifiedError:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Email not verified") from None
    except AccountDeactivatedError:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN, "This account has been deactivated"
        ) from None


@router.post("/google", response_model=TokenPair)
async def login_with_google(
    payload: GoogleLoginRequest, auth_service: AuthServiceDep
) -> TokenPair:
    try:
        return await auth_service.login_with_google(payload.id_token)
    except GoogleTokenInvalidError:
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED, "Invalid Google token"
        ) from None


@router.post("/refresh", response_model=TokenPair)
async def refresh(payload: RefreshRequest, session: DbSession) -> TokenPair:
    try:
        decoded = decode_token(payload.refresh_token)
    except jwt.PyJWTError:
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED, "Invalid refresh token"
        ) from None
    if decoded.get("type") != TokenType.REFRESH.value:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid refresh token")

    # Re-check the user in the DB rather than trusting the token's stale claims -
    # a refresh token can live for weeks; deactivation/role changes in that window
    # must take effect immediately instead of only once the refresh token expires.
    user = await UserRepository(session).get_by_id(int(decoded["sub"]))
    if user is None or not user.is_active:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid refresh token")

    new_access = create_access_token(user.user_id, user.role.value)
    return TokenPair(access_token=new_access, refresh_token=payload.refresh_token)


@router.post("/forgot-password", response_model=MessageResponse)
async def forgot_password(
    payload: Annotated[
        ForgotPasswordRequest, Depends(_check_forgot_password_rate_limit)
    ],
    auth_service: AuthServiceDep,
) -> MessageResponse:
    try:
        await auth_service.request_password_reset(payload.email)
    except OtpCooldownError:
        # Same response whether the email exists, is on cooldown, or doesn't
        # exist at all - a distinct status code here would let an attacker
        # fingerprint which addresses are registered.
        pass
    return MessageResponse(message="If that email exists, a reset code has been sent.")


@router.post("/reset-password", response_model=MessageResponse)
async def reset_password(
    request: Request,
    payload: Annotated[ResetPasswordRequest, Depends(_check_reset_password_rate_limit)],
    auth_service: AuthServiceDep,
) -> MessageResponse:
    try:
        await auth_service.reset_password(
            payload.email, payload.code, payload.new_password
        )
    except UserNotFoundError:
        record_attempt(request, payload.email, "reset-password")
        raise HTTPException(status.HTTP_404_NOT_FOUND, "User not found") from None
    except OtpExpiredError:
        record_attempt(request, payload.email, "reset-password")
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Code has expired") from None
    except OtpLockedError:
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS, "Too many attempts"
        ) from None
    except OtpInvalidError:
        record_attempt(request, payload.email, "reset-password")
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Incorrect code") from None
    return MessageResponse(message="Password reset. You can now log in.")

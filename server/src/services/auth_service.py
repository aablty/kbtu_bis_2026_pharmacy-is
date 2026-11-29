import asyncio
from datetime import UTC, datetime

from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.exceptions import (
    AccountDeactivatedError,
    CannotModifyOwnAccountError,
    EmailAlreadyRegisteredError,
    EmailNotVerifiedError,
    InvalidCredentialsError,
    InvalidCurrentPasswordError,
    OtpCooldownError,
    PasswordNotSetError,
    PhoneAlreadyRegisteredError,
    UserNotFoundError,
)
from src.core.google_oauth import verify_google_id_token
from src.core.security import (
    DUMMY_PASSWORD_HASH,
    create_access_token,
    create_refresh_token,
    hash_password,
    verify_password,
)
from src.models.enums import OtpPurpose, UserRole
from src.models.user import User
from src.repositories.user_repository import UserRepository
from src.schemas.auth import TokenPair
from src.services.otp_service import OtpService


class AuthService:
    def __init__(self, session: AsyncSession, otp_service: OtpService) -> None:
        self._session = session
        self._users = UserRepository(session)
        self._otp = otp_service

    async def register(
        self, email: str, password: str, full_name: str, phone: str | None = None
    ) -> User:
        if await self._users.get_by_email(email) is not None:
            raise EmailAlreadyRegisteredError(email)
        if phone is not None and await self._users.get_by_phone(phone) is not None:
            raise PhoneAlreadyRegisteredError(phone)

        user = User(
            email=email,
            password_hash=hash_password(password),
            full_name=full_name,
            phone=phone,
            role=UserRole.CUSTOMER,
        )
        self._users.add(user)
        try:
            await self._session.flush()
        except IntegrityError:
            # Two concurrent registrations can both pass the checks above
            # before either flushes - the unique index on email or phone
            # catches the loser here. Same TOCTOU recovery shape as the
            # Google-login race below.
            await self._session.rollback()
            if await self._users.get_by_email(email) is not None:
                raise EmailAlreadyRegisteredError(email) from None
            raise PhoneAlreadyRegisteredError(phone) from None

        await self._otp.issue(
            OtpPurpose.EMAIL_VERIFICATION, email, user_id=user.user_id, phone=phone
        )
        await self._session.commit()
        return user

    async def resend_verification(self, email: str) -> None:
        user = await self._users.get_by_email(email)
        if user is None or user.email_verified_at is not None:
            return
        try:
            await self._otp.issue(
                OtpPurpose.EMAIL_VERIFICATION,
                email,
                user_id=user.user_id,
                phone=user.phone,
            )
        except OtpCooldownError:
            return
        await self._session.commit()

    async def verify_email(self, email: str, code: str) -> User:
        user = await self._users.get_by_email(email)
        if user is None:
            raise UserNotFoundError(email)

        await self._otp.verify(OtpPurpose.EMAIL_VERIFICATION, email, code)
        user.email_verified_at = datetime.now(UTC)
        await self._session.commit()
        return user

    async def login(self, email: str, password: str) -> TokenPair:
        user = await self._users.get_by_email(email)
        # Always run bcrypt, even for an unregistered email or a Google-only
        # account with no password of its own, against a fixed dummy hash -
        # keeps response timing the same for "no such user", "wrong
        # password", and "this account has no password" so none of the
        # three is distinguishable from the outside.
        password_hash = (
            user.password_hash
            if user is not None and user.password_hash is not None
            else DUMMY_PASSWORD_HASH
        )
        password_ok = verify_password(password, password_hash)
        if user is None or not password_ok:
            raise InvalidCredentialsError(email)
        if user.email_verified_at is None:
            raise EmailNotVerifiedError(email)
        if not user.is_active:
            raise AccountDeactivatedError(email)

        return self._issue_tokens(user)

    async def login_with_google(self, id_token: str) -> TokenPair:
        identity = await asyncio.to_thread(verify_google_id_token, id_token)
        # Same normalization every other email entry point uses - Google's
        # claim is usually already lowercase, but isn't guaranteed to be,
        # and the DB's unique index on email is case-sensitive.
        email = identity.email.strip().lower()

        user = await self._users.get_by_google_id(identity.sub)
        if user is None:
            # Not seen this Google account before - link it to an existing
            # email/password account instead of creating a duplicate, if
            # one already uses the same (Google-verified) email.
            user = await self._users.get_by_email(email)
            if user is None:
                user = User(
                    email=email,
                    password_hash=None,
                    full_name=identity.name,
                    google_id=identity.sub,
                    role=UserRole.CUSTOMER,
                    email_verified_at=datetime.now(UTC),
                )
                self._users.add(user)
            else:
                user.google_id = identity.sub
                if user.email_verified_at is None:
                    user.email_verified_at = datetime.now(UTC)
            try:
                await self._session.commit()
            except IntegrityError:
                # Two concurrent Google logins for the same account (double
                # click, retry-on-timeout) can both pass the check above
                # before either commits - google_id's unique constraint
                # catches the loser here. Same recovery shape as
                # OrderService's idempotency-key race: roll back and return
                # the winner's tokens instead of a 500.
                await self._session.rollback()
                winner = await self._users.get_by_google_id(identity.sub)
                if winner is not None:
                    return self._issue_tokens(winner)
                raise

        return self._issue_tokens(user)

    def _issue_tokens(self, user: User) -> TokenPair:
        return TokenPair(
            access_token=create_access_token(user.user_id, user.role.value),
            refresh_token=create_refresh_token(user.user_id, user.role.value),
        )

    async def update_profile(self, user: User, fields: dict) -> User:
        """Only the fields listed here can be changed through the profile
        endpoint (and the notification-prefs endpoint, which reuses this with
        its own, narrower field dict)."""
        for key in ("full_name", "phone", "notify_email", "notify_whatsapp"):
            if key in fields:
                value = fields[key]
                if key in ("full_name", "phone") and value is not None:
                    value = value.strip() or None
                setattr(user, key, value)

        if user.phone is not None:
            existing = await self._users.get_by_phone(user.phone)
            if existing is not None and existing.user_id != user.user_id:
                raise PhoneAlreadyRegisteredError(user.phone)

        try:
            await self._session.commit()
        except IntegrityError:
            # Same TOCTOU shape as register() - another request can claim
            # this phone number between the check above and this commit.
            await self._session.rollback()
            raise PhoneAlreadyRegisteredError(user.phone) from None
        return user

    async def search_users(self, query: str, limit: int) -> list[User]:
        return await self._users.search_by_name_or_email(query, limit)

    async def list_users_admin(
        self,
        q: str | None,
        role: UserRole | None,
        limit: int,
        offset: int,
    ) -> tuple[list[User], int]:
        return await self._users.list_admin(q, role, limit, offset)

    async def get_user_admin(self, user_id: int) -> User:
        user = await self._users.get_by_id(user_id)
        if user is None:
            raise UserNotFoundError(str(user_id))
        return user

    async def update_user_admin(
        self,
        actor: User,
        user_id: int,
        role: UserRole | None,
        is_active: bool | None,
    ) -> User:
        """Admin-only: change a user's role and/or active flag. An admin can't
        demote or deactivate their own account - that would let an admin lock
        themselves out with no one else able to undo it."""
        if user_id == actor.user_id and (
            (role is not None and role != actor.role)
            or (is_active is not None and not is_active)
        ):
            raise CannotModifyOwnAccountError()

        user = await self.get_user_admin(user_id)
        if role is not None:
            user.role = role
        if is_active is not None:
            user.is_active = is_active
        await self._session.commit()
        return user

    async def change_password(
        self, user: User, current_password: str, new_password: str
    ) -> None:
        if user.password_hash is None:
            raise PasswordNotSetError()
        if not verify_password(current_password, user.password_hash):
            raise InvalidCurrentPasswordError()
        user.password_hash = hash_password(new_password)
        await self._session.commit()

    async def request_password_reset(self, email: str) -> None:
        user = await self._users.get_by_email(email)
        if user is None:
            # Don't reveal whether the email exists - still returns 202-style success upstream.
            return
        await self._otp.issue(
            OtpPurpose.PASSWORD_RESET, email, user_id=user.user_id, phone=user.phone
        )
        await self._session.commit()

    async def reset_password(self, email: str, code: str, new_password: str) -> None:
        user = await self._users.get_by_email(email)
        if user is None:
            raise UserNotFoundError(email)

        await self._otp.verify(OtpPurpose.PASSWORD_RESET, email, code)
        user.password_hash = hash_password(new_password)
        await self._session.commit()

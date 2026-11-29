import logging
from datetime import UTC, datetime, timedelta

from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import get_settings
from src.core.email import EmailSender
from src.core.exceptions import (
    OtpCooldownError,
    OtpExpiredError,
    OtpInvalidError,
    OtpLockedError,
)
from src.core.security import generate_otp_code, hash_otp_code, verify_otp_code
from src.core.whatsapp import WhatsappSender
from src.models.enums import OtpPurpose
from src.models.otp import OtpCode
from src.repositories.otp_repository import OtpRepository

settings = get_settings()
logger = logging.getLogger("pharmacy.otp")

_SUBJECTS = {
    OtpPurpose.EMAIL_VERIFICATION: "Verify your email",
    OtpPurpose.PASSWORD_RESET: "Reset your password",
    OtpPurpose.ORDER_PICKUP: "Your order pickup code",
}


class OtpService:
    """Issues and verifies one-time codes. One mechanism, reused by every purpose
    (email verification, password reset, and - once ORDERS exists - order pickup)."""

    def __init__(
        self,
        session: AsyncSession,
        email_sender: EmailSender,
        whatsapp_sender: WhatsappSender,
    ) -> None:
        self._session = session
        self._repo = OtpRepository(session)
        self._email_sender = email_sender
        self._whatsapp_sender = whatsapp_sender

    async def issue(
        self,
        purpose: OtpPurpose,
        destination: str,
        *,
        user_id: int | None = None,
        order_id: int | None = None,
        phone: str | None = None,
    ) -> OtpCode:
        existing = await self._repo.get_latest_active(
            purpose, destination, order_id=order_id
        )
        now = datetime.now(UTC)
        if existing is not None:
            cooldown_until = existing.created_at + timedelta(
                seconds=settings.otp_resend_cooldown_seconds
            )
            if cooldown_until > now:
                raise OtpCooldownError(int((cooldown_until - now).total_seconds()))

        code = generate_otp_code()
        otp = OtpCode(
            purpose=purpose,
            user_id=user_id,
            order_id=order_id,
            destination=destination,
            code_hash=hash_otp_code(code),
            expires_at=now + timedelta(minutes=settings.otp_ttl_minutes),
            max_attempts=settings.otp_max_attempts,
        )
        self._repo.add(otp)
        await self._session.flush()

        try:
            await self._email_sender.send(
                to=destination,
                subject=_SUBJECTS[purpose],
                body=f"Your verification code is {code}. It expires in {settings.otp_ttl_minutes} minutes.",
            )
        except Exception:
            # The code row is still committed by the caller; a failed send must
            # not roll back registration or password reset. The user can request
            # a new code once the cooldown passes.
            logger.exception("OTP email delivery failed (purpose=%s)", purpose.value)

        if phone:
            try:
                await self._whatsapp_sender.send(
                    phone,
                    f"Your verification code is {code}. It expires in "
                    f"{settings.otp_ttl_minutes} minutes.",
                )
            except Exception:
                # Same posture as the email send above - a WhatsApp outage
                # must never break registration/login.
                logger.exception(
                    "OTP WhatsApp delivery failed (purpose=%s)", purpose.value
                )
        return otp

    async def verify(
        self,
        purpose: OtpPurpose,
        destination: str,
        code: str,
        *,
        order_id: int | None = None,
    ) -> OtpCode:
        otp = await self._repo.get_latest_active(
            purpose, destination, order_id=order_id
        )
        if otp is None:
            raise OtpInvalidError("No active code for this destination")

        now = datetime.now(UTC)
        if otp.expires_at < now:
            raise OtpExpiredError("Code has expired")
        if otp.attempt_count >= otp.max_attempts:
            raise OtpLockedError("Too many failed attempts, request a new code")

        if not verify_otp_code(code, otp.code_hash):
            otp.attempt_count += 1
            # Commit (not just flush) here: this method raises right after, and
            # nothing downstream gets a chance to commit on that path - without
            # this, the attempt is lost on rollback and the lockout never engages.
            await self._session.commit()
            raise OtpInvalidError("Incorrect code")

        otp.consumed_at = now
        await self._session.flush()
        return otp

    async def cleanup_expired(self) -> int:
        deleted = await self._repo.delete_expired_or_consumed()
        await self._session.commit()
        return deleted

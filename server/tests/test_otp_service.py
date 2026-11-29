from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from src.core.database import engine
from src.core.exceptions import OtpInvalidError
from src.core.security import hash_password
from src.core.whatsapp import NoopWhatsappSender
from src.core.windows_event_loop import use_selector_event_loop_on_windows
from src.models.enums import OtpPurpose, UserRole
from src.models.user import User
from src.repositories.otp_repository import OtpRepository
from src.repositories.user_repository import UserRepository
from src.services.otp_service import OtpService
from tests.conftest import RecordingEmailSender, RecordingWhatsappSender

use_selector_event_loop_on_windows()


async def test_issue_sends_whatsapp_when_phone_given(
    db_session: AsyncSession,
) -> None:
    """A phone passed to issue() must reach the WhatsApp sender, carrying the
    same code the email got - no separate code/table for WhatsApp."""
    user = User(
        email="otp-whatsapp@example.com",
        password_hash=hash_password("irrelevant-password-1"),
        role=UserRole.CUSTOMER,
        phone="+77001234567",
    )
    UserRepository(db_session).add(user)
    await db_session.flush()

    email_sender = RecordingEmailSender()
    whatsapp_sender = RecordingWhatsappSender()
    service = OtpService(db_session, email_sender, whatsapp_sender)

    await service.issue(
        OtpPurpose.EMAIL_VERIFICATION,
        user.email,
        user_id=user.user_id,
        phone=user.phone,
    )

    assert len(whatsapp_sender.sent) == 1
    sent_to, sent_text = whatsapp_sender.sent[0]
    assert sent_to == user.phone
    email_code = email_sender.last_code_for(user.email)
    assert email_code in sent_text


async def test_issue_skips_whatsapp_when_no_phone(db_session: AsyncSession) -> None:
    user = User(
        email="otp-no-phone@example.com",
        password_hash=hash_password("irrelevant-password-1"),
        role=UserRole.CUSTOMER,
    )
    UserRepository(db_session).add(user)
    await db_session.flush()

    whatsapp_sender = RecordingWhatsappSender()
    service = OtpService(db_session, RecordingEmailSender(), whatsapp_sender)

    await service.issue(
        OtpPurpose.EMAIL_VERIFICATION, user.email, user_id=user.user_id, phone=None
    )

    assert whatsapp_sender.sent == []


async def test_failed_attempt_survives_the_issuing_session_closing() -> None:
    """Regression test: OtpService.verify() must commit the attempt-count
    increment itself, because the caller never gets a chance to - it raises
    right after. A plain flush() would be silently rolled back once the
    request-scoped session that made the call closes, resetting the lockout
    counter on every request and defeating the max-attempts limit entirely."""
    async with engine.connect() as connection:
        await connection.begin()
        session_factory = async_sessionmaker(
            bind=connection,
            expire_on_commit=False,
            autoflush=False,
            join_transaction_mode="create_savepoint",
        )
        try:
            destination = "otp-regression@example.com"

            # "Request 1": issue a code, then fail to verify it with a wrong guess.
            async with session_factory() as session_one:
                user = User(
                    email=destination,
                    password_hash=hash_password("irrelevant-password-1"),
                    role=UserRole.CUSTOMER,
                )
                UserRepository(session_one).add(user)
                await session_one.flush()

                service_one = OtpService(
                    session_one, RecordingEmailSender(), NoopWhatsappSender()
                )
                await service_one.issue(
                    OtpPurpose.EMAIL_VERIFICATION, destination, user_id=user.user_id
                )
                try:
                    await service_one.verify(
                        OtpPurpose.EMAIL_VERIFICATION, destination, "000000"
                    )
                    raise AssertionError("expected OtpInvalidError")
                except OtpInvalidError:
                    pass
            # Session closes here, exactly as FastAPI's get_db() does at the end
            # of a request - any uncommitted work would be rolled back now.

            # "Request 2": a fresh session must still see the failed attempt.
            async with session_factory() as session_two:
                otp = await OtpRepository(session_two).get_latest_active(
                    OtpPurpose.EMAIL_VERIFICATION, destination
                )
                assert otp is not None
                assert otp.attempt_count == 1
        finally:
            await connection.rollback()

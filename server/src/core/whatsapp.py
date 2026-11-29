import logging
from abc import ABC, abstractmethod

import httpx

from src.core.config import get_settings

logger = logging.getLogger("pharmacy.whatsapp")


class WhatsappSender(ABC):
    @abstractmethod
    async def send(self, to: str, text: str) -> None: ...


class NoopWhatsappSender(WhatsappSender):
    """Dev/default sender: logs instead of delivering, same posture as
    ConsoleEmailSender - used whenever WAHA_URL isn't configured, so callers
    never need to branch on "is WhatsApp configured" themselves."""

    async def send(self, to: str, text: str) -> None:
        logger.info("WhatsApp disabled (WAHA_URL not set); skipping send to=%s", to)


class WahaWhatsappSender(WhatsappSender):
    """Delivery via a WAHA (WhatsApp HTTP API) instance's sendText endpoint."""

    def __init__(self, base_url: str, api_key: str | None, session: str) -> None:
        self._base_url = base_url.rstrip("/")
        self._api_key = api_key
        self._session = session

    async def send(self, to: str, text: str) -> None:
        headers = {"X-Api-Key": self._api_key} if self._api_key else {}
        async with httpx.AsyncClient(timeout=10) as client:
            response = await client.post(
                f"{self._base_url}/api/sendText",
                headers=headers,
                json={
                    "session": self._session,
                    "chatId": f"{to}@c.us",
                    "text": text,
                },
            )
        response.raise_for_status()


def get_whatsapp_sender() -> WhatsappSender:
    settings = get_settings()
    if settings.waha_url:
        return WahaWhatsappSender(
            settings.waha_url, settings.waha_api_key, settings.waha_session
        )
    return NoopWhatsappSender()

from abc import ABC, abstractmethod

import httpx

from app.core.config import get_settings
from app.notifications.email import alert_headline, format_brl
from app.schemas.events import PriceAlertEvent


class PushProvider(ABC):
    @abstractmethod
    async def send_price_alert(self, event: PriceAlertEvent) -> None:
        """Send a push notification for a price alert event."""


class NtfyPushProvider(PushProvider):
    def __init__(
        self,
        *,
        base_url: str | None = None,
        topic: str | None = None,
        token: str | None = None,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        settings = get_settings()
        self._base_url = (base_url or settings.ntfy_base_url).rstrip("/")
        self._topic = (topic or settings.ntfy_topic).strip("/")
        self._token = token if token is not None else settings.ntfy_token
        self._external_client = client

    async def send_price_alert(self, event: PriceAlertEvent) -> None:
        endpoint = f"{self._base_url}/{self._topic}"
        price_brl = format_brl(event.price_cash_cents) or ""
        priority = "high" if event.event_type == "price.all_time_low" else "default"
        tags = "moneybag,sparkles" if event.event_type == "price.all_time_low" else "bell"

        # Keep HTTP headers ASCII-safe for ntfy compatibility; put accents in UTF-8 body.
        title_ascii = (
            f"Scent Scrapper: {event.brand_name} {event.perfume_name} {event.volume_ml}ml"
            .encode("ascii", errors="ignore")
            .decode("ascii")
        )
        headers = {
            "Title": title_ascii,
            "Priority": priority,
            "Tags": tags,
            "Click": event.url,
        }
        if self._token:
            headers["Authorization"] = f"Bearer {self._token}"

        body = (
            f"{alert_headline(event)}\n"
            f"{event.brand_name} {event.perfume_name} ({event.volume_ml}ml)\n"
            f"Por {price_brl} em {event.store_name}"
        )

        if self._external_client is not None:
            response = await self._external_client.post(
                endpoint,
                content=body.encode("utf-8"),
                headers=headers,
                timeout=10,
            )
            response.raise_for_status()
            return

        async with httpx.AsyncClient() as owned_client:
            response = await owned_client.post(
                endpoint,
                content=body.encode("utf-8"),
                headers=headers,
                timeout=10,
            )
            response.raise_for_status()

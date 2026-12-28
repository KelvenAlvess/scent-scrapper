from email.message import EmailMessage
from pathlib import Path

import aiosmtplib
from jinja2 import Environment, FileSystemLoader, select_autoescape

from app.core.config import get_settings
from app.schemas.events import PriceAlertEvent

TEMPLATES_DIR = Path(__file__).resolve().parent / "templates"

_jinja_env = Environment(
    loader=FileSystemLoader(str(TEMPLATES_DIR)),
    autoescape=select_autoescape(["html", "xml"]),
)


def format_brl(cents: int | None) -> str | None:
    if cents is None:
        return None
    reais = cents / 100
    formatted = f"{reais:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return f"R$ {formatted}"


def alert_headline(event: PriceAlertEvent) -> str:
    if event.event_type == "price.all_time_low":
        return "Nova mínima histórica registrada!"
    if event.event_type == "price.target_reached":
        return "Preço-alvo atingido!"
    return "Alerta de teste do Scent Scrapper"


def render_price_alert_html(event: PriceAlertEvent) -> str:
    template = _jinja_env.get_template("price_alert.html")
    return template.render(
        headline=alert_headline(event),
        event=event,
        price_brl=format_brl(event.price_cash_cents),
        target_brl=format_brl(event.target_price_cents),
        atl_brl=format_brl(event.all_time_low_cents),
        avg_brl=format_brl(event.avg_90d_cents),
    )


class EmailNotifier:
    async def send_price_alert(self, event: PriceAlertEvent) -> None:
        settings = get_settings()
        headline = alert_headline(event)
        price_brl = format_brl(event.price_cash_cents) or ""

        message = EmailMessage()
        message["From"] = settings.smtp_from
        message["To"] = settings.alert_email_to
        message["Subject"] = (
            f"[Scent Scrapper] {headline} — "
            f"{event.brand_name} {event.perfume_name} ({event.volume_ml}ml) por {price_brl}"
        )

        plain_text = (
            f"{headline}\n"
            f"{event.brand_name} - {event.perfume_name} ({event.volume_ml}ml)\n"
            f"Loja: {event.store_name}\n"
            f"Preço atual: {price_brl}\n"
            f"Link: {event.url}\n"
        )
        message.set_content(plain_text)
        message.add_alternative(render_price_alert_html(event), subtype="html")

        await aiosmtplib.send(
            message,
            hostname=settings.smtp_host,
            port=settings.smtp_port,
            username=settings.smtp_username or None,
            password=settings.smtp_password or None,
            start_tls=settings.smtp_use_tls,
            timeout=15,
        )

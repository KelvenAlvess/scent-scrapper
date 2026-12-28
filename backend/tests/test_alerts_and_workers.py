import json
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import AsyncMock, patch

import httpx
import respx
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.routes.notifications import get_alert_publisher
from app.main import create_app
from app.models.catalog import Perfume, PerfumeVariant
from app.models.pricing import PriceSnapshot, Store, StoreListing
from app.models.user import NotificationLog, WatchlistItem
from app.notifications.email import EmailNotifier, render_price_alert_html
from app.notifications.push import NtfyPushProvider
from app.scheduler import enqueue_active_watchlist_jobs
from app.schemas.events import PriceAlertEvent, ScrapeListingJob
from app.seeds.br_catalog import seed_br_catalog
from app.seeds.stores import seed_stores
from app.services.alerts import evaluate_alert_events, process_scrape_listing_job

FIXTURES = Path(__file__).parent / "fixtures"


async def test_alert_evaluation_and_cooldown(db_session: AsyncSession) -> None:
    await seed_stores(db_session)
    await seed_br_catalog(db_session)

    sauvage = await db_session.scalar(select(Perfume).where(Perfume.slug == "dior-sauvage-edp"))
    assert sauvage is not None
    variant = await db_session.scalar(
        select(PerfumeVariant).where(
            PerfumeVariant.perfume_id == sauvage.id,
            PerfumeVariant.volume_ml == 100,
        )
    )
    store = await db_session.scalar(select(Store).where(Store.slug == "mercadolivre"))
    assert variant is not None and store is not None

    listing = StoreListing(
        variant_id=variant.id,
        store_id=store.id,
        url="https://produto.mercadolivre.com.br/MLB-7777777777-cooldown-test-_JM",
        raw_title="Dior Sauvage EDP 100ml",
    )
    wl = WatchlistItem(
        variant_id=variant.id,
        target_price_cents=60000,
        notify_all_time_low=True,
        is_active=True,
    )
    db_session.add_all([listing, wl])
    await db_session.flush()

    now = datetime.now(UTC)
    events = await evaluate_alert_events(
        db_session,
        watchlist_item=wl,
        store_listing_id=listing.id,
        new_price_cents=55000,
        in_stock=True,
        previous_all_time_low_cents=58000,
        cooldown_hours=24,
        now=now,
    )
    assert set(events) == {"price.target_reached", "price.all_time_low"}

    # Simulate sent logs -> same price should be suppressed by cooldown
    db_session.add_all(
        [
            NotificationLog(
                watchlist_item_id=wl.id,
                store_listing_id=listing.id,
                channel="email",
                event_type="price.target_reached",
                price_cents=55000,
                status="sent",
                sent_at=now,
            ),
            NotificationLog(
                watchlist_item_id=wl.id,
                store_listing_id=listing.id,
                channel="push",
                event_type="price.all_time_low",
                price_cents=55000,
                status="sent",
                sent_at=now,
            ),
        ]
    )
    await db_session.flush()

    suppressed = await evaluate_alert_events(
        db_session,
        watchlist_item=wl,
        store_listing_id=listing.id,
        new_price_cents=55000,
        in_stock=True,
        previous_all_time_low_cents=58000,
        cooldown_hours=24,
        now=now,
    )
    assert suppressed == []

    # Even lower price breaks cooldown and notifies again
    lower = await evaluate_alert_events(
        db_session,
        watchlist_item=wl,
        store_listing_id=listing.id,
        new_price_cents=52000,
        in_stock=True,
        previous_all_time_low_cents=55000,
        cooldown_hours=24,
        now=now,
    )
    assert set(lower) == {"price.target_reached", "price.all_time_low"}


@respx.mock
async def test_scheduler_and_scrape_job_emit_price_alert(db_session: AsyncSession) -> None:
    await seed_stores(db_session)
    await seed_br_catalog(db_session)

    sauvage = await db_session.scalar(select(Perfume).where(Perfume.slug == "dior-sauvage-edp"))
    assert sauvage is not None
    variant = await db_session.scalar(
        select(PerfumeVariant).where(
            PerfumeVariant.perfume_id == sauvage.id,
            PerfumeVariant.volume_ml == 100,
        )
    )
    store = await db_session.scalar(select(Store).where(Store.slug == "mercadolivre"))
    assert variant is not None and store is not None

    listing = StoreListing(
        variant_id=variant.id,
        store_id=store.id,
        url="https://produto.mercadolivre.com.br/MLB-1234567890-dior-sauvage-edp-100ml-_JM",
        raw_title="Dior Sauvage EDP 100ml",
    )
    wl = WatchlistItem(
        variant_id=variant.id,
        target_price_cents=62500,
        notify_all_time_low=True,
        is_active=True,
    )
    db_session.add_all([listing, wl])
    await db_session.flush()

    db_session.add(
        PriceSnapshot(
            store_listing_id=listing.id,
            price_cash_cents=68000,
            in_stock=True,
        )
    )
    await db_session.flush()

    published_jobs: list[ScrapeListingJob] = []

    async def _capture_job(job: ScrapeListingJob) -> None:
        published_jobs.append(job)

    count = await enqueue_active_watchlist_jobs(db_session, _capture_job)
    assert count == 1
    assert len(published_jobs) == 1

    ml_item = json.loads((FIXTURES / "mercadolivre_item.json").read_text(encoding="utf-8"))
    respx.get("https://api.mercadolibre.com/items/MLB1234567890").mock(
        return_value=httpx.Response(200, json=ml_item)
    )

    emitted_alerts: list[PriceAlertEvent] = []

    async def _capture_alert(event: PriceAlertEvent) -> None:
        emitted_alerts.append(event)

    events = await process_scrape_listing_job(
        db_session,
        published_jobs[0],
        alert_publisher=_capture_alert,
        cooldown_hours=24,
    )
    assert len(events) == 2
    assert {e.event_type for e in emitted_alerts} == {"price.target_reached", "price.all_time_low"}
    assert all(e.price_cash_cents == 61990 for e in emitted_alerts)


@respx.mock
async def test_email_notifier_and_ntfy_push_provider() -> None:
    event = PriceAlertEvent(
        event_type="price.all_time_low",
        perfume_name="Sauvage",
        brand_name="Dior",
        volume_ml=100,
        store_name="Mercado Livre",
        url="https://produto.mercadolivre.com.br/MLB-1234567890",
        price_cash_cents=49990,
        target_price_cents=52000,
        all_time_low_cents=54000,
        avg_90d_cents=61000,
    )

    html = render_price_alert_html(event)
    assert "Dior" in html
    assert "Sauvage" in html
    assert "R$ 499,90" in html
    assert "https://produto.mercadolivre.com.br/MLB-1234567890" in html

    with patch("app.notifications.email.aiosmtplib.send", new_callable=AsyncMock) as mock_send:
        notifier = EmailNotifier()
        await notifier.send_price_alert(event)
        mock_send.assert_awaited_once()

    ntfy_route = respx.post("https://ntfy.example/perfumes-topic").mock(
        return_value=httpx.Response(200, json={"id": "msg-1"})
    )
    provider = NtfyPushProvider(
        base_url="https://ntfy.example",
        topic="perfumes-topic",
        token="secret-token",
    )
    await provider.send_price_alert(event)
    assert ntfy_route.called
    req = ntfy_route.calls[0].request
    assert req.headers["Authorization"] == "Bearer secret-token"
    assert req.headers["Priority"] == "high"
    assert req.headers["Click"] == event.url
    assert "R$ 499,90" in req.content.decode("utf-8")


async def test_notifications_endpoints(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    db_session.add(
        NotificationLog(
            channel="email",
            event_type="price.test",
            price_cents=49990,
            status="sent",
        )
    )
    await db_session.flush()

    list_resp = await client.get("/api/notifications")
    assert list_resp.status_code == 200
    assert len(list_resp.json()) >= 1

    captured: list[PriceAlertEvent] = []

    async def _fake_publisher(event: PriceAlertEvent) -> None:
        captured.append(event)

    from httpx import ASGITransport

    from app.core.database import get_db_session

    app = create_app()
    app.dependency_overrides[get_alert_publisher] = lambda: _fake_publisher

    async def _override_db():
        yield db_session

    app.dependency_overrides[get_db_session] = _override_db
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        test_resp = await c.post("/api/notifications/test", json={"perfume_name": "Malbec"})
    app.dependency_overrides.clear()

    assert test_resp.status_code == 200
    assert test_resp.json()["published"] is True
    assert len(captured) == 1
    assert captured[0].event_type == "price.test"
    assert captured[0].perfume_name == "Malbec"

import asyncio

from faststream import FastStream

from app.core.broker import broker, ensure_dlq_topology
from app.core.config import get_settings
from app.core.database import dispose_engine
from app.core.logging import configure_logging
from app.workers import email_worker, push_worker, scraper_worker  # noqa: F401

faststream_app = FastStream(broker)


@faststream_app.after_startup
async def on_startup() -> None:
    settings = get_settings()
    configure_logging(
        log_level=settings.log_level,
        json_logs=settings.app_env == "production",
    )
    await ensure_dlq_topology(broker)


@faststream_app.on_shutdown
async def on_shutdown() -> None:
    await dispose_engine()


if __name__ == "__main__":
    asyncio.run(faststream_app.run())

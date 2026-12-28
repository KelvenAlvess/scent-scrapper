from faststream.rabbit import ExchangeType, RabbitBroker, RabbitExchange, RabbitQueue

from app.core.config import get_settings
from app.schemas.events import PriceAlertEvent, ScrapeListingJob

broker = RabbitBroker(get_settings().rabbitmq_url)

scent_exchange = RabbitExchange(
    "scent.events",
    type=ExchangeType.TOPIC,
    durable=True,
)

dlx_exchange = RabbitExchange(
    "scent.dlx",
    type=ExchangeType.DIRECT,
    durable=True,
)

scraping_dlq = RabbitQueue(
    "scraping.watchlist.dlq",
    durable=True,
    routing_key="scraping.watchlist.dlq",
)

scraping_queue = RabbitQueue(
    "scraping.watchlist",
    durable=True,
    routing_key="scraping.watchlist",
    arguments={
        "x-dead-letter-exchange": "scent.dlx",
        "x-dead-letter-routing-key": "scraping.watchlist.dlq",
    },
)

email_queue = RabbitQueue(
    "notifications.email",
    durable=True,
    routing_key="price.*",
)

push_queue = RabbitQueue(
    "notifications.push",
    durable=True,
    routing_key="price.*",
)


async def ensure_dlq_topology(active_broker: RabbitBroker | None = None) -> None:
    target = active_broker or broker
    await target.declare_exchange(scent_exchange)
    declared_dlx = await target.declare_exchange(dlx_exchange)
    declared_dlq = await target.declare_queue(scraping_dlq)
    await declared_dlq.bind(declared_dlx, routing_key=scraping_dlq.routing_key)


async def publish_scrape_job(
    job: ScrapeListingJob,
    active_broker: RabbitBroker | None = None,
) -> None:
    if active_broker is not None:
        await active_broker.publish(
            job.model_dump(mode="json"),
            queue=scraping_queue,
            exchange=scent_exchange,
            routing_key="scraping.watchlist",
        )
        return

    async with RabbitBroker(get_settings().rabbitmq_url) as temp_broker:
        await ensure_dlq_topology(temp_broker)
        await temp_broker.publish(
            job.model_dump(mode="json"),
            queue=scraping_queue,
            exchange=scent_exchange,
            routing_key="scraping.watchlist",
        )


async def publish_price_alert(
    event: PriceAlertEvent,
    active_broker: RabbitBroker | None = None,
) -> None:
    if active_broker is not None:
        await active_broker.publish(
            event.model_dump(mode="json"),
            exchange=scent_exchange,
            routing_key=event.event_type,
        )
        return

    async with RabbitBroker(get_settings().rabbitmq_url) as temp_broker:
        await ensure_dlq_topology(temp_broker)
        await temp_broker.publish(
            event.model_dump(mode="json"),
            exchange=scent_exchange,
            routing_key=event.event_type,
        )

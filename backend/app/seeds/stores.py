from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.pricing import Store

PRIORITY_STORES: list[dict[str, str | bool]] = [
    {
        "name": "Mercado Livre",
        "slug": "mercadolivre",
        "base_url": "https://www.mercadolivre.com.br",
        "connector_type": "mercadolivre_api",
        "is_active": True,
    },
    {
        "name": "Amazon Brasil",
        "slug": "amazon-br",
        "base_url": "https://www.amazon.com.br",
        "connector_type": "amazon_br",
        "is_active": True,
    },
    {
        "name": "Natura",
        "slug": "natura",
        "base_url": "https://www.natura.com.br",
        "connector_type": "natura",
        "is_active": True,
    },
    {
        "name": "O Boticário",
        "slug": "oboticario",
        "base_url": "https://www.boticario.com.br",
        "connector_type": "oboticario",
        "is_active": True,
    },
    {
        "name": "Granado",
        "slug": "granado",
        "base_url": "https://www.granado.com.br",
        "connector_type": "granado",
        "is_active": True,
    },
    {
        "name": "Nuancielo",
        "slug": "nuancielo",
        "base_url": "https://www.nuancielo.com.br",
        "connector_type": "nuancielo",
        "is_active": True,
    },
    {
        "name": "In The Box",
        "slug": "inthebox",
        "base_url": "https://www.intheboxperfumes.com.br",
        "connector_type": "inthebox",
        "is_active": True,
    },
]


async def seed_stores(session: AsyncSession) -> int:
    stmt = insert(Store).values(PRIORITY_STORES)
    stmt = stmt.on_conflict_do_update(
        index_elements=["slug"],
        set_={
            "name": stmt.excluded.name,
            "base_url": stmt.excluded.base_url,
            "connector_type": stmt.excluded.connector_type,
            "is_active": stmt.excluded.is_active,
        },
    )
    await session.execute(stmt)
    await session.flush()
    return len(PRIORITY_STORES)

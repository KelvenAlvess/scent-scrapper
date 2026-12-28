import asyncio
import uuid

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.config import get_settings
from app.core.text import normalize_search_text
from app.models.catalog import Perfume, PerfumeVariant
from app.models.pricing import Store
from app.schemas.offers import LiveOfferRead, LiveSearchResponse, StoreSearchErrorRead
from app.scrapers.cache import TTLCache
from app.scrapers.normalizer import score_offer_match
from app.scrapers.registry import ConnectorRegistry, build_default_registry
from app.scrapers.types import RawOffer, ScraperError

SINGLE_BRAND_STORES: dict[str, frozenset[str]] = {
    "natura": frozenset({"natura"}),
    "oboticario": frozenset({"o-boticario", "oboticario", "boticario"}),
    "granado": frozenset({"granado", "phebo"}),
    "nuancielo": frozenset({"nuancielo"}),
    "inthebox": frozenset({"in-the-box", "inthebox", "in-the-box-perfumes"}),
}

live_search_cache: TTLCache[list[RawOffer]] = TTLCache(
    default_ttl_seconds=float(get_settings().scraper_live_cache_ttl_seconds)
)


class LiveSearchService:
    def __init__(
        self,
        registry: ConnectorRegistry | None = None,
        cache: TTLCache[list[RawOffer]] | None = None,
    ) -> None:
        self.registry = registry or build_default_registry()
        self.cache = cache if cache is not None else live_search_cache

    async def _search_single_store(
        self,
        store: Store,
        query: str,
        *,
        limit_per_store: int,
        timeout_seconds: float,
        bypass_cache: bool,
    ) -> tuple[Store, list[RawOffer], bool]:
        cache_key = f"{store.slug}:{normalize_search_text(query)}:{limit_per_store}"
        if not bypass_cache:
            cached = self.cache.get(cache_key)
            if cached is not None:
                return store, cached, True

        connector = self.registry.create(store.slug)
        raw_offers = await asyncio.wait_for(
            connector.search(query, limit=limit_per_store),
            timeout=timeout_seconds,
        )
        self.cache.set(cache_key, raw_offers)
        return store, raw_offers, False

    async def search_live_offers(
        self,
        session: AsyncSession,
        *,
        perfume_id: uuid.UUID,
        variant_id: uuid.UUID | None = None,
        store_slugs: list[str] | None = None,
        limit_per_store: int = 5,
        bypass_cache: bool = False,
        min_confidence: float = 0.55,
    ) -> LiveSearchResponse:
        perfume = await session.scalar(
            select(Perfume)
            .where(Perfume.id == perfume_id)
            .options(selectinload(Perfume.brand), selectinload(Perfume.variants))
        )
        if perfume is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Perfume não encontrado.",
            )

        selected_variant: PerfumeVariant | None = None
        if variant_id is not None:
            selected_variant = next((v for v in perfume.variants if v.id == variant_id), None)
            if selected_variant is None:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="Variante não encontrada para este perfume.",
                )

        norm_brand_name = normalize_search_text(perfume.brand.name)
        norm_perfume_name = normalize_search_text(perfume.name)
        if norm_brand_name and norm_perfume_name.startswith(norm_brand_name):
            query_parts = [perfume.name]
        else:
            query_parts = [perfume.brand.name, perfume.name]
        if perfume.concentration:
            query_parts.append(perfume.concentration)
        if selected_variant is not None:
            query_parts.append(f"{selected_variant.volume_ml}ml")
        query = " ".join(query_parts)

        stores_stmt = select(Store).where(Store.is_active.is_(True))
        if store_slugs:
            normalized_slugs = [s.strip().lower() for s in store_slugs if s.strip()]
            stores_stmt = stores_stmt.where(Store.slug.in_(normalized_slugs))
        active_stores = [
            s
            for s in (await session.scalars(stores_stmt)).all()
            if self.registry.get(s.slug) is not None
        ]
        if not store_slugs:
            brand_slug = (perfume.brand.slug or "").strip().lower()
            active_stores = [
                s
                for s in active_stores
                if s.slug not in SINGLE_BRAND_STORES
                or brand_slug in SINGLE_BRAND_STORES[s.slug]
            ]

        timeout_seconds = float(get_settings().scraper_default_timeout_seconds)
        tasks = [
            self._search_single_store(
                store,
                query,
                limit_per_store=limit_per_store,
                timeout_seconds=timeout_seconds,
                bypass_cache=bypass_cache,
            )
            for store in active_stores
        ]
        results = await asyncio.gather(*tasks, return_exceptions=True)

        offers: list[LiveOfferRead] = []
        store_errors: list[StoreSearchErrorRead] = []

        for store, result in zip(active_stores, results, strict=True):
            if isinstance(result, BaseException):
                error_type = type(result).__name__
                message = (
                    str(result)
                    if isinstance(result, ScraperError)
                    else ("Tempo limite excedido ao consultar a loja."
                          if isinstance(result, TimeoutError)
                          else f"Falha inesperada: {result}")
                )
                store_errors.append(
                    StoreSearchErrorRead(
                        store_slug=store.slug,
                        store_name=store.name,
                        error_type=error_type,
                        message=message,
                    )
                )
                continue

            _, raw_offers, from_cache = result
            for offer in raw_offers:
                confidence = score_offer_match(
                    offer.raw_title,
                    brand_name=perfume.brand.name,
                    perfume_name=perfume.name,
                    concentration=perfume.concentration,
                    volume_ml=selected_variant.volume_ml if selected_variant else None,
                    packaging_type=(
                        selected_variant.packaging_type if selected_variant else "regular"  # type: ignore[arg-type]
                    ),
                    offer_store_slug=store.slug,
                )
                if confidence < min_confidence:
                    continue
                offers.append(
                    LiveOfferRead(
                        store_slug=store.slug,
                        store_name=store.name,
                        url=offer.url,
                        raw_title=offer.raw_title,
                        price_cash_cents=offer.price_cash_cents,
                        price_installment_cents=offer.price_installment_cents,
                        max_installments=offer.max_installments,
                        in_stock=offer.in_stock,
                        external_sku=offer.external_sku,
                        image_url=offer.image_url,
                        detected_concentration=offer.attributes.concentration,
                        detected_volume_ml=offer.attributes.volume_ml,
                        detected_packaging_type=offer.attributes.packaging_type,
                        match_confidence=confidence,
                        from_cache=from_cache,
                    )
                )

        offers.sort(
            key=lambda o: (
                o.match_confidence < 0.5,
                not o.in_stock,
                -o.match_confidence,
                o.price_cash_cents if o.price_cash_cents is not None else 10**12,
            )
        )

        return LiveSearchResponse(
            perfume_id=perfume.id,
            variant_id=selected_variant.id if selected_variant else None,
            query=query,
            offers=offers,
            store_errors=store_errors,
        )

import uuid

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.catalog import PerfumeVariant
from app.models.pricing import PriceSnapshot, Store, StoreListing
from app.schemas.offers import StoreListingCreate, StoreListingRead
from app.scrapers.registry import ConnectorRegistry, build_default_registry
from app.scrapers.types import ScraperError


async def create_or_update_listing(
    session: AsyncSession,
    payload: StoreListingCreate,
    registry: ConnectorRegistry | None = None,
) -> StoreListingRead:
    active_registry = registry or build_default_registry()

    variant = await session.scalar(
        select(PerfumeVariant).where(PerfumeVariant.id == payload.variant_id)
    )
    if variant is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Variante não encontrada.",
        )

    store_slug = (
        payload.store_slug.strip().lower()
        if payload.store_slug
        else active_registry.resolve_slug_for_url(payload.url)
    )
    if not store_slug:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                "Loja não identificada para a URL informada. "
                "Informe store_slug ou use uma loja suportada."
            ),
        )

    store = await session.scalar(select(Store).where(Store.slug == store_slug))
    if store is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Loja '{store_slug}' não está cadastrada.",
        )

    existing = await session.scalar(select(StoreListing).where(StoreListing.url == payload.url))
    if existing is not None and existing.variant_id != payload.variant_id:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Esta URL já está vinculada a outra variante.",
        )

    raw_title = payload.raw_title
    price_cash_cents = payload.price_cash_cents
    price_installment_cents = payload.price_installment_cents
    max_installments = payload.max_installments
    in_stock = payload.in_stock
    external_sku = payload.external_sku

    if raw_title is None or price_cash_cents is None:
        if active_registry.get(store_slug) is None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Conector não disponível para buscar dados de '{store_slug}'.",
            )
        connector = active_registry.create(store_slug)
        try:
            quote = await connector.fetch_listing(payload.url)
        except ScraperError as exc:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=f"Falha ao consultar anúncio na loja: {exc}",
            ) from exc
        raw_title = raw_title or quote.raw_title
        price_cash_cents = price_cash_cents or quote.price_cash_cents
        price_installment_cents = (
            price_installment_cents
            if price_installment_cents is not None
            else quote.price_installment_cents
        )
        max_installments = (
            max_installments if max_installments is not None else quote.max_installments
        )
        in_stock = quote.in_stock
        external_sku = external_sku or quote.external_sku

    if existing is None:
        listing = StoreListing(
            variant_id=payload.variant_id,
            store_id=store.id,
            url=payload.url,
            external_sku=external_sku,
            raw_title=raw_title,
            match_confidence=payload.match_confidence,
            is_verified=payload.is_verified,
            is_active=True,
        )
        session.add(listing)
        await session.flush()
    else:
        listing = existing
        listing.raw_title = raw_title
        listing.external_sku = external_sku or listing.external_sku
        listing.match_confidence = payload.match_confidence
        listing.is_verified = payload.is_verified
        listing.is_active = True
        await session.flush()

    snapshot: PriceSnapshot | None = None
    if price_cash_cents is not None:
        snapshot = PriceSnapshot(
            store_listing_id=listing.id,
            price_cash_cents=price_cash_cents,
            price_installment_cents=price_installment_cents,
            max_installments=max_installments,
            in_stock=in_stock,
        )
        session.add(snapshot)
        await session.flush()

    await session.commit()
    await session.refresh(listing)
    if snapshot is not None:
        await session.refresh(snapshot)

    return StoreListingRead(
        id=listing.id,
        variant_id=listing.variant_id,
        store_slug=store.slug,
        store_name=store.name,
        url=listing.url,
        external_sku=listing.external_sku,
        raw_title=listing.raw_title,
        match_confidence=listing.match_confidence,
        is_verified=listing.is_verified,
        is_active=listing.is_active,
        latest_price_cash_cents=snapshot.price_cash_cents if snapshot else None,
        latest_price_installment_cents=snapshot.price_installment_cents if snapshot else None,
        max_installments=snapshot.max_installments if snapshot else None,
        in_stock=snapshot.in_stock if snapshot else None,
        captured_at=snapshot.captured_at if snapshot else None,
    )


async def delete_listing(session: AsyncSession, listing_id: uuid.UUID) -> None:
    listing = await session.scalar(select(StoreListing).where(StoreListing.id == listing_id))
    if listing is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Anúncio não encontrado.",
        )
    await session.delete(listing)
    await session.commit()

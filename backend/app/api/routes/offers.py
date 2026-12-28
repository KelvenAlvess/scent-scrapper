import uuid

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db_session
from app.schemas.offers import LiveSearchResponse, StoreListingCreate, StoreListingRead
from app.services.listings import create_or_update_listing, delete_listing
from app.services.live_search import LiveSearchService

router = APIRouter(tags=["offers"])


def get_live_search_service() -> LiveSearchService:
    return LiveSearchService()


@router.get(
    "/perfumes/{perfume_id}/live-offers",
    response_model=LiveSearchResponse,
    summary="Busca sob demanda de ofertas nas lojas suportadas",
)
async def get_live_offers_endpoint(
    perfume_id: uuid.UUID,
    variant_id: uuid.UUID | None = Query(default=None),  # noqa: B008
    stores: str | None = Query(
        default=None,
        description="Lista separada por vírgula de slugs de loja (ex: mercadolivre,natura)",
    ),
    limit_per_store: int = Query(default=5, ge=1, le=20),
    bypass_cache: bool = Query(default=False),
    min_confidence: float = Query(default=0.55, ge=0.0, le=1.0),
    session: AsyncSession = Depends(get_db_session),  # noqa: B008
    service: LiveSearchService = Depends(get_live_search_service),  # noqa: B008
) -> LiveSearchResponse:
    store_slugs = [s.strip() for s in stores.split(",") if s.strip()] if stores else None
    return await service.search_live_offers(
        session,
        perfume_id=perfume_id,
        variant_id=variant_id,
        store_slugs=store_slugs,
        limit_per_store=limit_per_store,
        bypass_cache=bypass_cache,
        min_confidence=min_confidence,
    )


@router.post(
    "/listings",
    response_model=StoreListingRead,
    status_code=status.HTTP_201_CREATED,
    summary="Vincula um anúncio ou URL manual a uma variante e registra o primeiro snapshot",
)
async def create_listing_endpoint(
    payload: StoreListingCreate,
    session: AsyncSession = Depends(get_db_session),  # noqa: B008
) -> StoreListingRead:
    return await create_or_update_listing(session, payload)


@router.delete(
    "/listings/{listing_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Remove um anúncio vinculado",
)
async def delete_listing_endpoint(
    listing_id: uuid.UUID,
    session: AsyncSession = Depends(get_db_session),  # noqa: B008
) -> Response:
    await delete_listing(session, listing_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)

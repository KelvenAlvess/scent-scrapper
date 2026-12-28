import uuid

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db_session
from app.schemas.watchlist import (
    HistoryRange,
    VariantPriceHistoryRead,
    WatchlistCreate,
    WatchlistItemRead,
    WatchlistRefreshResponse,
    WatchlistUpdate,
)
from app.services import history as history_service
from app.services import watchlist as watchlist_service

router = APIRouter(tags=["watchlist"])


@router.get(
    "/watchlist",
    response_model=list[WatchlistItemRead],
    summary="Lista variantes monitoradas na watchlist",
)
async def list_watchlist_endpoint(
    active_only: bool = Query(default=False),
    session: AsyncSession = Depends(get_db_session),  # noqa: B008
) -> list[WatchlistItemRead]:
    return await watchlist_service.list_watchlist(session, active_only=active_only)


@router.post(
    "/watchlist",
    response_model=WatchlistItemRead,
    status_code=status.HTTP_201_CREATED,
    summary="Adiciona uma variante à watchlist",
)
async def create_watchlist_endpoint(
    payload: WatchlistCreate,
    session: AsyncSession = Depends(get_db_session),  # noqa: B008
) -> WatchlistItemRead:
    return await watchlist_service.create_watchlist_item(session, payload)


@router.patch(
    "/watchlist/{item_id}",
    response_model=WatchlistItemRead,
    summary="Atualiza preço-alvo ou status de monitoramento",
)
async def update_watchlist_endpoint(
    item_id: uuid.UUID,
    payload: WatchlistUpdate,
    session: AsyncSession = Depends(get_db_session),  # noqa: B008
) -> WatchlistItemRead:
    return await watchlist_service.update_watchlist_item(session, item_id, payload)


@router.delete(
    "/watchlist/{item_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Remove uma variante da watchlist",
)
async def delete_watchlist_endpoint(
    item_id: uuid.UUID,
    session: AsyncSession = Depends(get_db_session),  # noqa: B008
) -> Response:
    await watchlist_service.delete_watchlist_item(session, item_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/watchlist/{item_id}/refresh",
    response_model=WatchlistRefreshResponse,
    summary="Executa coleta manual imediata dos anúncios vinculados a um item da watchlist",
)
async def refresh_watchlist_endpoint(
    item_id: uuid.UUID,
    session: AsyncSession = Depends(get_db_session),  # noqa: B008
) -> WatchlistRefreshResponse:
    return await watchlist_service.refresh_watchlist_item(session, item_id)


@router.get(
    "/variants/{variant_id}/price-history",
    response_model=VariantPriceHistoryRead,
    summary="Retorna série histórica de preços por loja e estatísticas agregadas da variante",
)
async def get_variant_price_history_endpoint(
    variant_id: uuid.UUID,
    range_key: HistoryRange = Query(default="90d", alias="range"),  # noqa: B008
    session: AsyncSession = Depends(get_db_session),  # noqa: B008
) -> VariantPriceHistoryRead:
    return await history_service.get_variant_price_history(
        session,
        variant_id,
        range_key=range_key,
    )

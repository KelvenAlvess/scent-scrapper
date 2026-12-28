import uuid

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db_session
from app.schemas.catalog import (
    BrandRead,
    PerfumeCreate,
    PerfumeDetailRead,
    PerfumeSearchResponse,
    PerfumeVariantCreate,
    PerfumeVariantRead,
    StoreRead,
)
from app.services import catalog as catalog_service

router = APIRouter(tags=["catalog"])


@router.get(
    "/perfumes/search",
    response_model=PerfumeSearchResponse,
    summary="Busca fuzzy no catálogo de perfumes",
)
async def search_perfumes_endpoint(
    q: str | None = Query(default=None, description="Termo de busca (marca, nome ou concentração)"),
    brand: str | None = Query(default=None, description="Slug da marca"),
    gender: str | None = Query(default=None, description="Gênero (masculine, feminine, unisex)"),
    concentration: str | None = Query(default=None, description="Concentração (EDT, EDP, Parfum)"),
    note: str | None = Query(default=None, description="Nota olfativa (ex: baunilha, oud)"),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    session: AsyncSession = Depends(get_db_session),  # noqa: B008
) -> PerfumeSearchResponse:
    return await catalog_service.search_perfumes(
        session,
        q=q,
        brand_slug=brand,
        gender=gender,
        concentration=concentration,
        note=note,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/perfumes/{perfume_id}",
    response_model=PerfumeDetailRead,
    summary="Detalhes de um perfume, variantes, contratipos e ofertas vinculadas",
)
async def get_perfume_endpoint(
    perfume_id: uuid.UUID,
    session: AsyncSession = Depends(get_db_session),  # noqa: B008
) -> PerfumeDetailRead:
    return await catalog_service.get_perfume_detail(session, perfume_id)


@router.post(
    "/perfumes",
    response_model=PerfumeDetailRead,
    status_code=status.HTTP_201_CREATED,
    summary="Cadastra manualmente um novo perfume no catálogo",
)
async def create_perfume_endpoint(
    payload: PerfumeCreate,
    session: AsyncSession = Depends(get_db_session),  # noqa: B008
) -> PerfumeDetailRead:
    return await catalog_service.create_perfume(session, payload)


@router.post(
    "/perfumes/{perfume_id}/variants",
    response_model=PerfumeVariantRead,
    status_code=status.HTTP_201_CREATED,
    summary="Adiciona uma nova variante (volume/apresentação) a um perfume",
)
async def create_variant_endpoint(
    perfume_id: uuid.UUID,
    payload: PerfumeVariantCreate,
    session: AsyncSession = Depends(get_db_session),  # noqa: B008
) -> PerfumeVariantRead:
    return await catalog_service.create_variant(session, perfume_id, payload)


@router.get(
    "/brands",
    response_model=list[BrandRead],
    summary="Lista marcas cadastradas no catálogo",
)
async def list_brands_endpoint(
    session: AsyncSession = Depends(get_db_session),  # noqa: B008
) -> list[BrandRead]:
    return await catalog_service.list_brands(session)


@router.get(
    "/stores",
    response_model=list[StoreRead],
    summary="Lista lojas suportadas para busca e histórico",
)
async def list_stores_endpoint(
    active_only: bool = Query(default=True),
    session: AsyncSession = Depends(get_db_session),  # noqa: B008
) -> list[StoreRead]:
    return await catalog_service.list_stores(session, active_only=active_only)

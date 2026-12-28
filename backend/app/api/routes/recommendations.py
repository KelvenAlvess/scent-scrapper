import uuid

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db_session
from app.recommendations.encoder import EmbeddingProvider, get_default_embedder
from app.schemas.recommendations import (
    ForYouRecommendationsResponse,
    SemanticSearchResponse,
    SimilarPerfumesResponse,
    UserNotePreferenceRead,
    UserNotePreferenceUpsert,
    UserPerfumeRead,
    UserPerfumeUpsert,
)
from app.services import collection as collection_service
from app.services import recommendations as rec_service

router = APIRouter(tags=["recommendations"])


def get_embedding_provider() -> EmbeddingProvider:
    return get_default_embedder()


@router.get(
    "/perfumes/{perfume_id}/similar",
    response_model=SimilarPerfumesResponse,
    summary="Busca perfumes olfativamente similares via pgvector (inclui contratipos)",
)
async def get_similar_perfumes_endpoint(
    perfume_id: uuid.UUID,
    limit: int = Query(default=10, ge=1, le=50),
    max_price_cents: int | None = Query(default=None, gt=0),
    session: AsyncSession = Depends(get_db_session),  # noqa: B008
    embedder: EmbeddingProvider = Depends(get_embedding_provider),  # noqa: B008
) -> SimilarPerfumesResponse:
    return await rec_service.get_similar_perfumes(
        session,
        perfume_id,
        embedder=embedder,
        limit=limit,
        max_price_cents=max_price_cents,
    )


@router.get(
    "/recommendations/semantic",
    response_model=SemanticSearchResponse,
    summary="Busca semântica em linguagem natural com filtro opcional de preço",
)
async def semantic_search_endpoint(
    q: str = Query(min_length=2, max_length=300),
    limit: int = Query(default=10, ge=1, le=50),
    max_price_cents: int | None = Query(default=None, gt=0),
    in_stock_only: bool = Query(default=False),
    session: AsyncSession = Depends(get_db_session),  # noqa: B008
    embedder: EmbeddingProvider = Depends(get_embedding_provider),  # noqa: B008
) -> SemanticSearchResponse:
    return await rec_service.semantic_search_perfumes(
        session,
        query=q,
        embedder=embedder,
        limit=limit,
        max_price_cents=max_price_cents,
        in_stock_only=in_stock_only,
    )


@router.get(
    "/recommendations/for-you",
    response_model=ForYouRecommendationsResponse,
    summary="Recomendações personalizadas com re-ranking por oportunidade de preço",
)
async def for_you_endpoint(
    limit: int = Query(default=10, ge=1, le=50),
    max_price_cents: int | None = Query(default=None, gt=0),
    exclude_avoided: bool = Query(default=False),
    session: AsyncSession = Depends(get_db_session),  # noqa: B008
) -> ForYouRecommendationsResponse:
    return await rec_service.get_for_you_recommendations(
        session,
        limit=limit,
        max_price_cents=max_price_cents,
        exclude_avoided=exclude_avoided,
    )


@router.get(
    "/collection",
    response_model=list[UserPerfumeRead],
    summary="Lista a coleção e avaliações pessoais de perfumes",
)
async def list_collection_endpoint(
    session: AsyncSession = Depends(get_db_session),  # noqa: B008
) -> list[UserPerfumeRead]:
    return await collection_service.list_user_perfumes(session)


@router.put(
    "/collection",
    response_model=UserPerfumeRead,
    summary="Adiciona ou atualiza um perfume na sua coleção/avaliação",
)
async def upsert_collection_endpoint(
    payload: UserPerfumeUpsert,
    session: AsyncSession = Depends(get_db_session),  # noqa: B008
) -> UserPerfumeRead:
    return await collection_service.upsert_user_perfume(session, payload)


@router.delete(
    "/collection/{perfume_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Remove um perfume da sua coleção",
)
async def delete_collection_endpoint(
    perfume_id: uuid.UUID,
    session: AsyncSession = Depends(get_db_session),  # noqa: B008
) -> Response:
    await collection_service.delete_user_perfume(session, perfume_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get(
    "/preferences/notes",
    response_model=list[UserNotePreferenceRead],
    summary="Lista notas preferidas e evitadas",
)
async def list_note_preferences_endpoint(
    session: AsyncSession = Depends(get_db_session),  # noqa: B008
) -> list[UserNotePreferenceRead]:
    return await collection_service.list_note_preferences(session)


@router.put(
    "/preferences/notes",
    response_model=UserNotePreferenceRead,
    summary="Cadastra ou atualiza preferência de uma nota olfativa",
)
async def upsert_note_preference_endpoint(
    payload: UserNotePreferenceUpsert,
    session: AsyncSession = Depends(get_db_session),  # noqa: B008
) -> UserNotePreferenceRead:
    return await collection_service.upsert_note_preference(session, payload)


@router.delete(
    "/preferences/notes/{preference_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Remove uma preferência de nota",
)
async def delete_note_preference_endpoint(
    preference_id: uuid.UUID,
    session: AsyncSession = Depends(get_db_session),  # noqa: B008
) -> Response:
    await collection_service.delete_note_preference(session, preference_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)

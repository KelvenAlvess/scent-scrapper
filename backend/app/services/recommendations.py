import uuid

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.text import normalize_search_text
from app.models.catalog import Perfume, PerfumeRelation, PerfumeVariant
from app.models.pricing import PriceSnapshot, StoreListing
from app.models.user import UserNotePreference, UserPerfume
from app.recommendations.encoder import EmbeddingProvider, build_olfactory_document
from app.recommendations.profile import (
    build_recommendation_reasons,
    compute_composite_score,
    compute_price_opportunity_score,
    compute_user_profile_vector,
    extract_perfume_note_tokens,
)
from app.schemas.catalog import NotesSchema
from app.schemas.recommendations import (
    ForYouRecommendationsResponse,
    RecommendedPerfumeRead,
    SemanticSearchResponse,
    SimilarPerfumesResponse,
)
from app.schemas.watchlist import PriceHistoryStatsRead
from app.services.history import compute_variant_price_stats


async def _get_perfumes_price_stats(
    session: AsyncSession,
    perfume_ids: list[uuid.UUID],
) -> dict[uuid.UUID, PriceHistoryStatsRead]:
    if not perfume_ids:
        return {}

    listing_rows = (
        await session.execute(
            select(PerfumeVariant.perfume_id, StoreListing.id)
            .join(StoreListing, StoreListing.variant_id == PerfumeVariant.id)
            .where(
                PerfumeVariant.perfume_id.in_(perfume_ids),
                StoreListing.is_active.is_(True),
            )
        )
    ).all()
    if not listing_rows:
        return {}

    perfume_by_listing = {lid: pid for pid, lid in listing_rows}
    snaps = (
        await session.scalars(
            select(PriceSnapshot).where(
                PriceSnapshot.store_listing_id.in_(list(perfume_by_listing.keys()))
            )
        )
    ).all()

    grouped: dict[uuid.UUID, list[PriceSnapshot]] = {}
    for snap in snaps:
        pid = perfume_by_listing[snap.store_listing_id]
        grouped.setdefault(pid, []).append(snap)

    return {pid: compute_variant_price_stats(items) for pid, items in grouped.items()}


def _to_similarity(distance: float) -> float:
    return round(max(0.0, min(1.0, 1.0 - float(distance))), 4)


def _notes_schema(perfume: Perfume) -> NotesSchema:
    raw = perfume.notes or {}
    return NotesSchema(
        top=list(raw.get("top", [])),
        heart=list(raw.get("heart", [])),
        base=list(raw.get("base", [])),
    )


async def get_similar_perfumes(
    session: AsyncSession,
    perfume_id: uuid.UUID,
    *,
    embedder: EmbeddingProvider,
    limit: int = 10,
    max_price_cents: int | None = None,
) -> SimilarPerfumesResponse:
    source = await session.scalar(
        select(Perfume).where(Perfume.id == perfume_id).options(selectinload(Perfume.brand))
    )
    if source is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Perfume não encontrado.",
        )

    if source.olfactory_embedding is None:
        doc = build_olfactory_document(source, brand_name=source.brand.name)
        source.olfactory_embedding = embedder.embed_passages([doc])[0]
        await session.commit()

    source_vec = list(source.olfactory_embedding)
    distance_expr = Perfume.olfactory_embedding.cosine_distance(source_vec).label("distance")

    stmt = (
        select(Perfume, distance_expr)
        .where(
            Perfume.id != source.id,
            Perfume.olfactory_embedding.is_not(None),
        )
        .options(selectinload(Perfume.brand))
        .order_by(distance_expr)
        .limit(max(limit * 4, 40))
    )
    rows = (await session.execute(stmt)).all()

    clone_ids = set(
        (
            await session.scalars(
                select(PerfumeRelation.source_perfume_id).where(
                    PerfumeRelation.target_perfume_id == source.id,
                    PerfumeRelation.relation_type == "inspired_by",
                )
            )
        ).all()
    )

    candidate_ids = [row[0].id for row in rows]
    stats_map = await _get_perfumes_price_stats(session, candidate_ids)
    source_notes = extract_perfume_note_tokens(source)

    items: list[RecommendedPerfumeRead] = []
    for perfume, distance in rows:
        stats = stats_map.get(perfume.id, PriceHistoryStatsRead())
        if max_price_cents is not None and (
            stats.current_best_price_cents is None
            or stats.current_best_price_cents > max_price_cents
        ):
            continue

        sim = _to_similarity(distance)
        is_clone = perfume.id in clone_ids
        cand_notes = extract_perfume_note_tokens(perfume)
        shared_keys = [k for k in cand_notes if k in source_notes]
        shared_labels = [cand_notes[k] for k in shared_keys]
        final_score = round(min(1.0, sim + (0.08 if is_clone else 0.0)), 4)

        items.append(
            RecommendedPerfumeRead(
                perfume_id=perfume.id,
                name=perfume.name,
                slug=perfume.slug,
                brand_name=perfume.brand.name,
                brand_slug=perfume.brand.slug,
                concentration=perfume.concentration,
                gender=perfume.gender,
                accords=list(perfume.accords or []),
                notes=_notes_schema(perfume),
                image_url=perfume.image_url,
                similarity_score=sim,
                final_score=final_score,
                best_price_cash_cents=stats.current_best_price_cents,
                avg_90d_cents=stats.avg_90d_cents,
                delta_vs_avg_90d_pct=stats.delta_vs_avg_90d_pct,
                is_all_time_low=stats.is_all_time_low,
                is_clone_alternative=is_clone,
                reasons=build_recommendation_reasons(
                    similarity_score=sim,
                    shared_notes=shared_labels,
                    is_all_time_low=stats.is_all_time_low,
                    delta_vs_avg_90d_pct=stats.delta_vs_avg_90d_pct,
                    is_clone_alternative=is_clone,
                ),
            )
        )

    items.sort(key=lambda item: (not item.is_clone_alternative, -item.final_score))
    return SimilarPerfumesResponse(
        source_perfume_id=source.id,
        source_perfume_name=f"{source.brand.name} {source.name}",
        items=items[:limit],
    )


async def semantic_search_perfumes(
    session: AsyncSession,
    *,
    query: str,
    embedder: EmbeddingProvider,
    limit: int = 10,
    max_price_cents: int | None = None,
    in_stock_only: bool = False,
) -> SemanticSearchResponse:
    query_vec = embedder.embed_query(query)
    distance_expr = Perfume.olfactory_embedding.cosine_distance(query_vec).label("distance")

    stmt = (
        select(Perfume, distance_expr)
        .where(Perfume.olfactory_embedding.is_not(None))
        .options(selectinload(Perfume.brand))
        .order_by(distance_expr)
        .limit(max(limit * 4, 40))
    )
    rows = (await session.execute(stmt)).all()
    stats_map = await _get_perfumes_price_stats(session, [row[0].id for row in rows])
    query_tokens = set(normalize_search_text(query).split())

    items: list[RecommendedPerfumeRead] = []
    for perfume, distance in rows:
        stats = stats_map.get(perfume.id, PriceHistoryStatsRead())
        if in_stock_only and stats.current_best_price_cents is None:
            continue
        if max_price_cents is not None and (
            stats.current_best_price_cents is None
            or stats.current_best_price_cents > max_price_cents
        ):
            continue

        sim = _to_similarity(distance)
        cand_notes = extract_perfume_note_tokens(perfume)
        shared_labels = [
            display for norm, display in cand_notes.items() if any(t in norm for t in query_tokens)
        ]

        items.append(
            RecommendedPerfumeRead(
                perfume_id=perfume.id,
                name=perfume.name,
                slug=perfume.slug,
                brand_name=perfume.brand.name,
                brand_slug=perfume.brand.slug,
                concentration=perfume.concentration,
                gender=perfume.gender,
                accords=list(perfume.accords or []),
                notes=_notes_schema(perfume),
                image_url=perfume.image_url,
                similarity_score=sim,
                final_score=sim,
                best_price_cash_cents=stats.current_best_price_cents,
                avg_90d_cents=stats.avg_90d_cents,
                delta_vs_avg_90d_pct=stats.delta_vs_avg_90d_pct,
                is_all_time_low=stats.is_all_time_low,
                is_clone_alternative=False,
                reasons=build_recommendation_reasons(
                    similarity_score=sim,
                    shared_notes=shared_labels,
                    is_all_time_low=stats.is_all_time_low,
                    delta_vs_avg_90d_pct=stats.delta_vs_avg_90d_pct,
                ),
            )
        )

    return SemanticSearchResponse(
        query=query,
        max_price_cents=max_price_cents,
        items=items[:limit],
    )


async def get_for_you_recommendations(
    session: AsyncSession,
    *,
    limit: int = 10,
    max_price_cents: int | None = None,
    exclude_avoided: bool = False,
) -> ForYouRecommendationsResponse:
    user_entries = list(
        (
            await session.scalars(
                select(UserPerfume).options(selectinload(UserPerfume.perfume))
            )
        ).all()
    )
    note_prefs = list((await session.scalars(select(UserNotePreference))).all())

    preferred_prefs = {p.note_name: p.weight for p in note_prefs if p.preference == "preferred"}
    avoided_prefs = {p.note_name: p.weight for p in note_prefs if p.preference == "avoided"}

    vector_entries: list[tuple[list[float], str, int | None]] = [
        (list(entry.perfume.olfactory_embedding), entry.status, entry.rating)
        for entry in user_entries
        if entry.perfume.olfactory_embedding is not None
    ]
    profile_vec = compute_user_profile_vector(vector_entries)

    excluded_ids = {
        entry.perfume_id for entry in user_entries if entry.status in ("owned", "disliked")
    }

    if profile_vec is None:
        return ForYouRecommendationsResponse(
            profile_perfumes_count=len(vector_entries),
            avoided_notes=sorted(avoided_prefs.keys()),
            preferred_notes=sorted(preferred_prefs.keys()),
            items=[],
        )

    distance_expr = Perfume.olfactory_embedding.cosine_distance(profile_vec).label("distance")
    stmt = (
        select(Perfume, distance_expr)
        .where(Perfume.olfactory_embedding.is_not(None))
        .options(selectinload(Perfume.brand))
        .order_by(distance_expr)
        .limit(max(limit * 6, 60))
    )
    if excluded_ids:
        stmt = stmt.where(Perfume.id.notin_(list(excluded_ids)))

    rows = (await session.execute(stmt)).all()
    stats_map = await _get_perfumes_price_stats(session, [row[0].id for row in rows])

    items: list[RecommendedPerfumeRead] = []
    for perfume, distance in rows:
        stats = stats_map.get(perfume.id, PriceHistoryStatsRead())
        if max_price_cents is not None and (
            stats.current_best_price_cents is None
            or stats.current_best_price_cents > max_price_cents
        ):
            continue

        cand_notes = extract_perfume_note_tokens(perfume)
        pref_matches = [
            disp for norm, disp in cand_notes.items() if any(p in norm for p in preferred_prefs)
        ]
        avoid_matches = [
            disp for norm, disp in cand_notes.items() if any(a in norm for a in avoided_prefs)
        ]
        if exclude_avoided and avoid_matches:
            continue

        sim = _to_similarity(distance)
        price_opp = compute_price_opportunity_score(
            current_price_cents=stats.current_best_price_cents,
            avg_90d_cents=stats.avg_90d_cents,
            is_all_time_low=stats.is_all_time_low,
        )
        avg_pref_w = (
            sum(preferred_prefs.values()) / len(preferred_prefs) if preferred_prefs else 1.0
        )
        avg_avoid_w = sum(avoided_prefs.values()) / len(avoided_prefs) if avoided_prefs else 1.0
        final_score = compute_composite_score(
            olfactory_similarity=sim,
            price_opportunity=price_opp,
            preferred_note_matches=len(pref_matches),
            avoided_note_matches=len(avoid_matches),
            preferred_weight=avg_pref_w,
            avoided_weight=avg_avoid_w,
        )

        items.append(
            RecommendedPerfumeRead(
                perfume_id=perfume.id,
                name=perfume.name,
                slug=perfume.slug,
                brand_name=perfume.brand.name,
                brand_slug=perfume.brand.slug,
                concentration=perfume.concentration,
                gender=perfume.gender,
                accords=list(perfume.accords or []),
                notes=_notes_schema(perfume),
                image_url=perfume.image_url,
                similarity_score=sim,
                final_score=final_score,
                best_price_cash_cents=stats.current_best_price_cents,
                avg_90d_cents=stats.avg_90d_cents,
                delta_vs_avg_90d_pct=stats.delta_vs_avg_90d_pct,
                is_all_time_low=stats.is_all_time_low,
                is_clone_alternative=False,
                reasons=build_recommendation_reasons(
                    similarity_score=sim,
                    shared_notes=pref_matches,
                    is_all_time_low=stats.is_all_time_low,
                    delta_vs_avg_90d_pct=stats.delta_vs_avg_90d_pct,
                    avoided_matches=avoid_matches or None,
                ),
            )
        )

    items.sort(key=lambda item: -item.final_score)
    return ForYouRecommendationsResponse(
        profile_perfumes_count=len(vector_entries),
        avoided_notes=sorted(avoided_prefs.keys()),
        preferred_notes=sorted(preferred_prefs.keys()),
        items=items[:limit],
    )

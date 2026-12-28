import uuid

from fastapi import HTTPException, status
from sqlalchemy import asc, desc, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.text import normalize_search_text
from app.models.catalog import Perfume
from app.models.user import UserNotePreference, UserPerfume
from app.schemas.recommendations import (
    UserNotePreferenceRead,
    UserNotePreferenceUpsert,
    UserPerfumeRead,
    UserPerfumeUpsert,
)


async def list_user_perfumes(session: AsyncSession) -> list[UserPerfumeRead]:
    rows = (
        await session.scalars(
            select(UserPerfume)
            .options(selectinload(UserPerfume.perfume).selectinload(Perfume.brand))
            .order_by(desc(UserPerfume.updated_at))
        )
    ).all()
    return [
        UserPerfumeRead(
            id=row.id,
            perfume_id=row.perfume_id,
            perfume_name=row.perfume.name,
            brand_name=row.perfume.brand.name,
            concentration=row.perfume.concentration,
            status=row.status,  # type: ignore[arg-type]
            rating=row.rating,
            personal_notes=row.personal_notes,
            updated_at=row.updated_at,
        )
        for row in rows
    ]


async def upsert_user_perfume(
    session: AsyncSession,
    payload: UserPerfumeUpsert,
) -> UserPerfumeRead:
    perfume_exists = await session.scalar(
        select(Perfume.id).where(Perfume.id == payload.perfume_id)
    )
    if perfume_exists is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Perfume não encontrado.",
        )

    stmt = insert(UserPerfume).values(
        perfume_id=payload.perfume_id,
        status=payload.status,
        rating=payload.rating,
        personal_notes=payload.personal_notes,
    )
    stmt = stmt.on_conflict_do_update(
        index_elements=["perfume_id"],
        set_={
            "status": stmt.excluded.status,
            "rating": stmt.excluded.rating,
            "personal_notes": stmt.excluded.personal_notes,
        },
    )
    await session.execute(stmt)
    await session.commit()

    row = await session.scalar(
        select(UserPerfume)
        .where(UserPerfume.perfume_id == payload.perfume_id)
        .options(selectinload(UserPerfume.perfume).selectinload(Perfume.brand))
    )
    assert row is not None
    return UserPerfumeRead(
        id=row.id,
        perfume_id=row.perfume_id,
        perfume_name=row.perfume.name,
        brand_name=row.perfume.brand.name,
        concentration=row.perfume.concentration,
        status=row.status,  # type: ignore[arg-type]
        rating=row.rating,
        personal_notes=row.personal_notes,
        updated_at=row.updated_at,
    )


async def delete_user_perfume(session: AsyncSession, perfume_id: uuid.UUID) -> None:
    row = await session.scalar(select(UserPerfume).where(UserPerfume.perfume_id == perfume_id))
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Perfume não encontrado na sua coleção.",
        )
    await session.delete(row)
    await session.commit()


async def list_note_preferences(session: AsyncSession) -> list[UserNotePreferenceRead]:
    rows = (
        await session.scalars(
            select(UserNotePreference).order_by(
                asc(UserNotePreference.preference),
                asc(UserNotePreference.note_name),
            )
        )
    ).all()
    return [UserNotePreferenceRead.model_validate(row) for row in rows]


async def upsert_note_preference(
    session: AsyncSession,
    payload: UserNotePreferenceUpsert,
) -> UserNotePreferenceRead:
    normalized_name = normalize_search_text(payload.note_name)
    if not normalized_name:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Nome da nota inválido.",
        )

    stmt = insert(UserNotePreference).values(
        note_name=normalized_name,
        preference=payload.preference,
        weight=payload.weight,
    )
    stmt = stmt.on_conflict_do_update(
        index_elements=["note_name"],
        set_={
            "preference": stmt.excluded.preference,
            "weight": stmt.excluded.weight,
        },
    )
    await session.execute(stmt)
    await session.commit()

    row = await session.scalar(
        select(UserNotePreference).where(UserNotePreference.note_name == normalized_name)
    )
    assert row is not None
    return UserNotePreferenceRead.model_validate(row)


async def delete_note_preference(session: AsyncSession, preference_id: uuid.UUID) -> None:
    row = await session.scalar(
        select(UserNotePreference).where(UserNotePreference.id == preference_id)
    )
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Preferência de nota não encontrada.",
        )
    await session.delete(row)
    await session.commit()

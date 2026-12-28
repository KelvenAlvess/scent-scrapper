import csv
import re
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.text import normalize_search_text, slugify
from app.models.catalog import Brand, Perfume, PerfumeVariant
from app.seeds.br_catalog import build_perfume_slug

_CONCENTRATION_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"\bextrait(?:\s+de\s+parfum)?\b", re.IGNORECASE), "Extrait"),
    (re.compile(r"\beau\s+de\s+parfum\b|\bedp\b", re.IGNORECASE), "EDP"),
    (re.compile(r"\beau\s+de\s+toilette\b|\bedt\b", re.IGNORECASE), "EDT"),
    (re.compile(r"\beau\s+de\s+cologne\b|\bedc\b", re.IGNORECASE), "EDC"),
    (re.compile(r"\bdeo\s+col[oô]nia\b", re.IGNORECASE), "Deo Colônia"),
    (re.compile(r"\bparfum\b", re.IGNORECASE), "Parfum"),
]

_GENDER_MAP = {
    "men": "masculine",
    "male": "masculine",
    "masculine": "masculine",
    "masculino": "masculine",
    "women": "feminine",
    "female": "feminine",
    "feminine": "feminine",
    "feminino": "feminine",
    "unisex": "unisex",
    "unissex": "unisex",
}


def _detect_delimiter(sample: str) -> str:
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=";,\t")
        return dialect.delimiter
    except csv.Error:
        return ";" if sample.count(";") >= sample.count(",") else ","


def _get_field(row: dict[str, str], *candidates: str) -> str:
    lowered = {k.strip().lower(): (v or "").strip() for k, v in row.items() if k}
    for name in candidates:
        val = lowered.get(name.lower())
        if val:
            return val
    return ""


def _split_list(value: str) -> list[str]:
    if not value:
        return []
    return [item.strip() for item in re.split(r"[,|]", value) if item.strip()]


def _extract_concentration(raw_name: str) -> str | None:
    for pattern, canonical in _CONCENTRATION_PATTERNS:
        if pattern.search(raw_name):
            return canonical
    return None


def _parse_year(value: str) -> int | None:
    if not value:
        return None
    match = re.search(r"\b(19|20)\d{2}\b", value)
    return int(match.group(0)) if match else None


def _parse_gender(value: str) -> str | None:
    if not value:
        return None
    return _GENDER_MAP.get(value.strip().lower(), value.strip().lower())


async def _flush_batch(
    session: AsyncSession,
    batch_rows: list[dict[str, Any]],
    *,
    create_default_variant: bool = True,
    default_volume_ml: int = 100,
) -> tuple[int, int, int]:
    brands_map: dict[str, dict[str, str | None]] = {}
    for row in batch_rows:
        brands_map[row["brand_slug"]] = {
            "name": row["brand_name"],
            "slug": row["brand_slug"],
            "country": row["country"] or None,
        }

    brand_stmt = insert(Brand).values(list(brands_map.values()))
    brand_stmt = brand_stmt.on_conflict_do_nothing(index_elements=["slug"])
    await session.execute(brand_stmt)
    await session.flush()

    brand_db_rows = (
        await session.execute(
            select(Brand.id, Brand.slug).where(Brand.slug.in_(list(brands_map.keys())))
        )
    ).all()
    brand_id_by_slug = {r.slug: r.id for r in brand_db_rows}

    perfumes_by_slug: dict[str, dict[str, Any]] = {}
    for row in batch_rows:
        perfumes_by_slug[row["slug"]] = {
            "brand_id": brand_id_by_slug[row["brand_slug"]],
            "name": row["name"],
            "slug": row["slug"],
            "search_text": row["search_text"],
            "concentration": row["concentration"],
            "release_year": row["release_year"],
            "gender": row["gender"],
            "notes": row["notes"],
            "accords": row["accords"],
            "source": "fragrantica_csv",
            "external_url": row["external_url"] or None,
        }

    perf_stmt = insert(Perfume).values(list(perfumes_by_slug.values()))
    perf_stmt = perf_stmt.on_conflict_do_update(
        index_elements=["slug"],
        set_={
            "name": perf_stmt.excluded.name,
            "search_text": perf_stmt.excluded.search_text,
            "concentration": perf_stmt.excluded.concentration,
            "release_year": perf_stmt.excluded.release_year,
            "gender": perf_stmt.excluded.gender,
            "notes": perf_stmt.excluded.notes,
            "accords": perf_stmt.excluded.accords,
            "external_url": perf_stmt.excluded.external_url,
        },
    )
    await session.execute(perf_stmt)
    await session.flush()

    variants_created = 0
    if create_default_variant and perfumes_by_slug:
        slugs = list(perfumes_by_slug.keys())
        perf_ids = list(
            (await session.scalars(select(Perfume.id).where(Perfume.slug.in_(slugs)))).all()
        )
        existing_var_pids = set(
            (
                await session.scalars(
                    select(PerfumeVariant.perfume_id)
                    .where(PerfumeVariant.perfume_id.in_(perf_ids))
                    .distinct()
                )
            ).all()
        )
        missing_variants = [
            {
                "perfume_id": pid,
                "volume_ml": default_volume_ml,
                "packaging_type": "regular",
            }
            for pid in perf_ids
            if pid not in existing_var_pids
        ]
        if missing_variants:
            var_stmt = insert(PerfumeVariant).values(missing_variants).on_conflict_do_nothing(
                index_elements=["perfume_id", "volume_ml", "packaging_type"]
            )
            await session.execute(var_stmt)
            await session.flush()
            variants_created = len(missing_variants)

    return len(brands_map), len(perfumes_by_slug), variants_created


async def import_fragrantica_csv(
    session: AsyncSession,
    csv_path: Path,
    batch_size: int = 500,
    limit: int | None = None,
    *,
    create_default_variant: bool = True,
    default_volume_ml: int = 100,
) -> dict[str, int]:
    total_brands = 0
    total_perfumes = 0
    total_variants = 0
    skipped = 0
    batch: list[dict[str, Any]] = []

    with csv_path.open("r", encoding="utf-8-sig", newline="") as handle:
        sample = handle.read(4096)
        handle.seek(0)
        delimiter = _detect_delimiter(sample)
        reader = csv.DictReader(handle, delimiter=delimiter)

        for idx, raw_row in enumerate(reader):
            if limit is not None and idx >= limit:
                break

            name = _get_field(raw_row, "Perfume", "Name", "title")
            brand_name = _get_field(raw_row, "Brand", "brand_name")
            if not name or not brand_name:
                skipped += 1
                continue

            brand_slug = slugify(brand_name)
            if not brand_slug or not slugify(name):
                skipped += 1
                continue

            concentration = _get_field(raw_row, "Concentration") or _extract_concentration(name)
            slug = build_perfume_slug(brand_slug, name, concentration)
            accords = [
                acc
                for acc in (
                    _get_field(raw_row, f"mainaccord{i}") for i in range(1, 6)
                )
                if acc
            ]
            if not accords:
                accords = _split_list(_get_field(raw_row, "accords", "main_accords"))

            batch.append(
                {
                    "brand_name": brand_name,
                    "brand_slug": brand_slug,
                    "country": _get_field(raw_row, "Country"),
                    "name": name,
                    "slug": slug,
                    "search_text": normalize_search_text(brand_name, name, concentration),
                    "concentration": concentration,
                    "release_year": _parse_year(_get_field(raw_row, "Year", "release_year")),
                    "gender": _parse_gender(_get_field(raw_row, "Gender")),
                    "notes": {
                        "top": _split_list(_get_field(raw_row, "Top", "top_notes")),
                        "heart": _split_list(
                            _get_field(raw_row, "Middle", "Heart", "heart_notes")
                        ),
                        "base": _split_list(_get_field(raw_row, "Base", "base_notes")),
                    },
                    "accords": accords,
                    "external_url": _get_field(raw_row, "url", "external_url"),
                }
            )

            if len(batch) >= batch_size:
                b_cnt, p_cnt, v_cnt = await _flush_batch(
                    session,
                    batch,
                    create_default_variant=create_default_variant,
                    default_volume_ml=default_volume_ml,
                )
                total_brands += b_cnt
                total_perfumes += p_cnt
                total_variants += v_cnt
                batch.clear()

    if batch:
        b_cnt, p_cnt, v_cnt = await _flush_batch(
            session,
            batch,
            create_default_variant=create_default_variant,
            default_volume_ml=default_volume_ml,
        )
        total_brands += b_cnt
        total_perfumes += p_cnt
        total_variants += v_cnt

    return {
        "brands_touched": total_brands,
        "perfumes_upserted": total_perfumes,
        "variants_created": total_variants,
        "skipped": skipped,
    }

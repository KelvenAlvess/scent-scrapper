from __future__ import annotations

import ast
import csv
import json
from pathlib import Path
from typing import Any

import httpx
from sqlalchemy import or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.text import normalize_search_text, slugify
from app.models.catalog import Brand, Perfume, PerfumeVariant
from app.seeds.br_catalog import build_perfume_slug
from app.seeds.fragrantica import (
    _extract_concentration,
    _parse_gender,
    _parse_year,
)

PARFUMO_JSONL_URL = (
    "https://huggingface.co/datasets/junyeong-nero/perfume-dataset/resolve/main/data.jsonl"
)
DOEVENT_CSV_URL = "https://huggingface.co/datasets/doevent/perfume/resolve/main/perfumes.csv"

DEFAULT_RAW_DIR = Path(__file__).resolve().parents[3] / "data" / "raw"


def download_dataset_file(url: str, dest: Path, *, force: bool = False) -> Path:
    """Download a public dataset file using streaming HTTP, caching it on disk."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists() and dest.stat().st_size > 0 and not force:
        return dest

    tmp_dest = dest.with_suffix(f"{dest.suffix}.part")
    with (
        httpx.Client(timeout=120.0, follow_redirects=True) as client,
        client.stream("GET", url) as response,
    ):
        response.raise_for_status()
        with tmp_dest.open("wb") as handle:
            for chunk in response.iter_bytes(chunk_size=1024 * 64):
                if chunk:
                    handle.write(chunk)
    tmp_dest.replace(dest)
    return dest


def _clean_str_list(raw: Any, *, max_items: int = 30) -> list[str]:
    if not isinstance(raw, list):
        return []
    out: list[str] = []
    seen: set[str] = set()
    for item in raw:
        text = str(item or "").strip()
        if not text:
            continue
        key = text.lower()
        if key in seen:
            continue
        seen.add(key)
        out.append(text)
        if len(out) >= max_items:
            break
    return out


def _parse_py_list(raw: str | None) -> list[str]:
    if not raw or not raw.strip():
        return []
    text = raw.strip()
    if text.startswith("[") and text.endswith("]"):
        try:
            parsed = ast.literal_eval(text)
            return _clean_str_list(parsed)
        except (SyntaxError, ValueError):
            pass
    return _clean_str_list([part.strip(" '\"") for part in text.split(",")])


async def _flush_public_batch(
    session: AsyncSession,
    batch_rows: list[dict[str, Any]],
    *,
    create_default_variant: bool = True,
    default_volume_ml: int = 100,
) -> tuple[int, int, int]:
    if not batch_rows:
        return 0, 0, 0

    brands_by_slug: dict[str, dict[str, str | None]] = {}
    for row in batch_rows:
        b_slug = row["brand_slug"][:180]
        b_name = row["brand_name"][:160]
        country = row["country"][:80] if row["country"] else None
        if b_slug not in brands_by_slug:
            brands_by_slug[b_slug] = {
                "name": b_name,
                "slug": b_slug,
                "country": country,
            }

    # No index_elements so conflicts on either `slug` or `name` are safely ignored.
    brand_stmt = insert(Brand).values(list(brands_by_slug.values())).on_conflict_do_nothing()
    await session.execute(brand_stmt)
    await session.flush()

    target_slugs = list(brands_by_slug.keys())
    target_names = [item["name"] for item in brands_by_slug.values() if item["name"]]
    brand_rows = (
        await session.execute(
            select(Brand.id, Brand.slug, Brand.name).where(
                or_(Brand.slug.in_(target_slugs), Brand.name.in_(target_names))
            )
        )
    ).all()
    brand_id_by_slug = {r.slug: r.id for r in brand_rows}
    brand_id_by_name = {r.name.lower(): r.id for r in brand_rows}

    perfumes_by_slug: dict[str, dict[str, Any]] = {}
    for row in batch_rows:
        b_slug = row["brand_slug"][:180]
        b_name = row["brand_name"][:160]
        brand_id = brand_id_by_slug.get(b_slug) or brand_id_by_name.get(b_name.lower())
        if brand_id is None:
            continue

        p_slug = row["slug"][:260]
        if p_slug in perfumes_by_slug:
            continue

        perfumes_by_slug[p_slug] = {
            "brand_id": brand_id,
            "name": row["name"][:220],
            "slug": p_slug,
            "search_text": row["search_text"][:500],
            "concentration": row["concentration"][:40] if row["concentration"] else None,
            "release_year": row["release_year"],
            "gender": row["gender"][:32] if row["gender"] else None,
            "notes": row["notes"],
            "accords": row["accords"],
            "source": row["source"][:64],
            "external_url": row["external_url"][:500] if row["external_url"] else None,
        }

    if not perfumes_by_slug:
        return len(brands_by_slug), 0, 0

    perf_stmt = (
        insert(Perfume)
        .values(list(perfumes_by_slug.values()))
        .on_conflict_do_nothing(index_elements=["slug"])
    )
    perf_result = await session.execute(perf_stmt)
    await session.flush()
    inserted_perfumes = int(perf_result.rowcount or 0)

    variants_created = 0
    if create_default_variant:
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
            var_stmt = (
                insert(PerfumeVariant)
                .values(missing_variants)
                .on_conflict_do_nothing(
                    index_elements=["perfume_id", "volume_ml", "packaging_type"]
                )
            )
            var_result = await session.execute(var_stmt)
            await session.flush()
            variants_created = int(var_result.rowcount or 0)

    return len(brands_by_slug), inserted_perfumes, variants_created


async def import_parfumo_jsonl(
    session: AsyncSession,
    jsonl_path: Path,
    *,
    batch_size: int = 1000,
    limit: int | None = None,
    create_default_variant: bool = True,
    default_volume_ml: int = 100,
) -> dict[str, int]:
    total_brands = 0
    total_inserted = 0
    total_variants = 0
    total_read = 0
    skipped = 0
    batch: list[dict[str, Any]] = []

    with jsonl_path.open("r", encoding="utf-8") as handle:
        for line in handle:
            if limit is not None and total_read >= limit:
                break
            line = line.strip()
            if not line:
                continue
            total_read += 1

            try:
                raw = json.loads(line)
            except json.JSONDecodeError:
                skipped += 1
                continue

            brand_name = str(raw.get("brand_name") or "").strip()
            name = str(raw.get("perfume_name") or "").strip()
            if not brand_name or not name:
                skipped += 1
                continue

            brand_slug = slugify(brand_name)
            if not brand_slug or not slugify(name):
                skipped += 1
                continue

            raw_conc = str(raw.get("concentration") or "").strip()
            concentration = raw_conc or _extract_concentration(name)
            p_slug = build_perfume_slug(brand_slug, name, concentration)
            release_year = _parse_year(str(raw.get("release_year") or ""))

            batch.append(
                {
                    "brand_name": brand_name,
                    "brand_slug": brand_slug,
                    "country": None,
                    "name": name,
                    "slug": p_slug,
                    "search_text": normalize_search_text(brand_name, name, concentration),
                    "concentration": concentration,
                    "release_year": release_year,
                    "gender": _parse_gender(str(raw.get("gender") or "")) or None,
                    "notes": {
                        "top": _clean_str_list(raw.get("top_notes")),
                        "heart": _clean_str_list(raw.get("middle_notes")),
                        "base": _clean_str_list(raw.get("base_notes")),
                    },
                    "accords": _clean_str_list(raw.get("main_accords"), max_items=10),
                    "source": "parfumo_jsonl",
                    "external_url": str(raw.get("source_url") or "").strip() or None,
                }
            )

            if len(batch) >= batch_size:
                b_cnt, p_cnt, v_cnt = await _flush_public_batch(
                    session,
                    batch,
                    create_default_variant=create_default_variant,
                    default_volume_ml=default_volume_ml,
                )
                total_brands += b_cnt
                total_inserted += p_cnt
                total_variants += v_cnt
                batch.clear()

    if batch:
        b_cnt, p_cnt, v_cnt = await _flush_public_batch(
            session,
            batch,
            create_default_variant=create_default_variant,
            default_volume_ml=default_volume_ml,
        )
        total_brands += b_cnt
        total_inserted += p_cnt
        total_variants += v_cnt

    return {
        "rows_read": total_read,
        "brands_touched": total_brands,
        "perfumes_inserted": total_inserted,
        "variants_created": total_variants,
        "skipped": skipped,
    }


async def import_doevent_csv(
    session: AsyncSession,
    csv_path: Path,
    *,
    batch_size: int = 1000,
    limit: int | None = None,
    create_default_variant: bool = True,
    default_volume_ml: int = 100,
) -> dict[str, int]:
    total_brands = 0
    total_inserted = 0
    total_variants = 0
    total_read = 0
    skipped = 0
    batch: list[dict[str, Any]] = []

    with csv_path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle, delimiter="|")
        for raw_row in reader:
            if limit is not None and total_read >= limit:
                break
            total_read += 1

            brand_name = (raw_row.get("brand") or "").strip()
            name = (raw_row.get("name_perfume") or "").strip()
            if not brand_name or not name:
                skipped += 1
                continue

            brand_slug = slugify(brand_name)
            if not brand_slug or not slugify(name):
                skipped += 1
                continue

            concentration = _extract_concentration(name)
            p_slug = build_perfume_slug(brand_slug, name, concentration)
            release_year = _parse_year(raw_row.get("years") or "")
            country = (raw_row.get("origin") or "").strip() or None
            gender = _parse_gender(raw_row.get("gender") or "")

            accords_raw = [
                part.strip().lower()
                for part in (raw_row.get("family"), raw_row.get("subfamily"))
                if part and part.strip()
            ]
            accords = _clean_str_list(accords_raw, max_items=10)
            ingredients = _parse_py_list(raw_row.get("ingredients"))

            batch.append(
                {
                    "brand_name": brand_name,
                    "brand_slug": brand_slug,
                    "country": country,
                    "name": name,
                    "slug": p_slug,
                    "search_text": normalize_search_text(brand_name, name, concentration),
                    "concentration": concentration,
                    "release_year": release_year,
                    "gender": gender or None,
                    "notes": {
                        "top": [],
                        "heart": ingredients,
                        "base": [],
                    },
                    "accords": accords,
                    "source": "doevent_csv",
                    "external_url": None,
                }
            )

            if len(batch) >= batch_size:
                b_cnt, p_cnt, v_cnt = await _flush_public_batch(
                    session,
                    batch,
                    create_default_variant=create_default_variant,
                    default_volume_ml=default_volume_ml,
                )
                total_brands += b_cnt
                total_inserted += p_cnt
                total_variants += v_cnt
                batch.clear()

    if batch:
        b_cnt, p_cnt, v_cnt = await _flush_public_batch(
            session,
            batch,
            create_default_variant=create_default_variant,
            default_volume_ml=default_volume_ml,
        )
        total_brands += b_cnt
        total_inserted += p_cnt
        total_variants += v_cnt

    return {
        "rows_read": total_read,
        "brands_touched": total_brands,
        "perfumes_inserted": total_inserted,
        "variants_created": total_variants,
        "skipped": skipped,
    }


async def import_public_datasets(
    session: AsyncSession,
    *,
    source: str = "all",
    raw_dir: Path | None = None,
    redownload: bool = False,
    batch_size: int = 1000,
    limit: int | None = None,
) -> dict[str, dict[str, int]]:
    target_dir = raw_dir or DEFAULT_RAW_DIR
    selected = source.strip().lower()
    if selected not in ("all", "parfumo", "doevent"):
        raise ValueError(
            f"Fonte '{source}' não suportada para import-public. Use: all, parfumo ou doevent."
        )

    results: dict[str, dict[str, int]] = {}
    if selected in ("all", "parfumo"):
        jsonl_path = download_dataset_file(
            PARFUMO_JSONL_URL,
            target_dir / "parfumo_data.jsonl",
            force=redownload,
        )
        results["parfumo"] = await import_parfumo_jsonl(
            session,
            jsonl_path,
            batch_size=batch_size,
            limit=limit,
        )
        await session.commit()

    if selected in ("all", "doevent"):
        csv_path = download_dataset_file(
            DOEVENT_CSV_URL,
            target_dir / "doevent_perfumes.csv",
            force=redownload,
        )
        results["doevent"] = await import_doevent_csv(
            session,
            csv_path,
            batch_size=batch_size,
            limit=limit,
        )
        await session.commit()

    return results

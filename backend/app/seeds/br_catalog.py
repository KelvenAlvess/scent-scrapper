import json
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.text import normalize_search_text, slugify
from app.models.catalog import Brand, Perfume, PerfumeRelation, PerfumeVariant

DEFAULT_BR_CATALOG_PATH = (
    Path(__file__).resolve().parents[3] / "data" / "seeds" / "br_catalog.json"
)


def build_perfume_slug(brand_slug: str, name: str, concentration: str | None) -> str:
    parts = [brand_slug, slugify(name)]
    if concentration:
        conc_slug = slugify(concentration)
        if conc_slug and not parts[-1].endswith(f"-{conc_slug}"):
            parts.append(conc_slug)
    return "-".join(p for p in parts if p)


async def seed_br_catalog(
    session: AsyncSession,
    json_path: Path | None = None,
) -> dict[str, int]:
    path = json_path or DEFAULT_BR_CATALOG_PATH
    entries: list[dict[str, Any]] = json.loads(path.read_text(encoding="utf-8"))

    brands_by_slug: dict[str, dict[str, str | None]] = {}
    for entry in entries:
        b_name = entry["brand"].strip()
        b_slug = slugify(b_name)
        brands_by_slug[b_slug] = {
            "name": b_name,
            "slug": b_slug,
            "country": entry.get("country"),
        }

    if brands_by_slug:
        brand_stmt = insert(Brand).values(list(brands_by_slug.values()))
        brand_stmt = brand_stmt.on_conflict_do_update(
            index_elements=["slug"],
            set_={
                "name": brand_stmt.excluded.name,
                "country": brand_stmt.excluded.country,
            },
        )
        await session.execute(brand_stmt)
        await session.flush()

    brand_rows = (
        await session.execute(
            select(Brand.id, Brand.slug).where(Brand.slug.in_(list(brands_by_slug.keys())))
        )
    ).all()
    brand_id_by_slug = {row.slug: row.id for row in brand_rows}

    perfume_payloads: list[dict[str, Any]] = []
    seen_slugs: set[str] = set()
    for entry in entries:
        b_name = entry["brand"].strip()
        b_slug = slugify(b_name)
        concentration = entry.get("concentration")
        name = entry["name"].strip()
        p_slug = build_perfume_slug(b_slug, name, concentration)
        if p_slug in seen_slugs:
            continue
        seen_slugs.add(p_slug)

        notes = entry.get("notes") or {"top": [], "heart": [], "base": []}
        perfume_payloads.append(
            {
                "brand_id": brand_id_by_slug[b_slug],
                "name": name,
                "slug": p_slug,
                "search_text": normalize_search_text(b_name, name, concentration),
                "concentration": concentration,
                "release_year": entry.get("release_year"),
                "gender": entry.get("gender"),
                "notes": {
                    "top": list(notes.get("top", [])),
                    "heart": list(notes.get("heart", [])),
                    "base": list(notes.get("base", [])),
                },
                "accords": list(entry.get("accords", [])),
                "source": "br_curated",
                "external_url": entry.get("external_url"),
                "image_url": entry.get("image_url"),
            }
        )

    if perfume_payloads:
        perf_stmt = insert(Perfume).values(perfume_payloads)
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
                "source": perf_stmt.excluded.source,
            },
        )
        await session.execute(perf_stmt)
        await session.flush()

    perf_rows = (
        await session.execute(
            select(Perfume.id, Perfume.slug).where(Perfume.slug.in_(list(seen_slugs)))
        )
    ).all()
    perfume_id_by_slug = {row.slug: row.id for row in perf_rows}

    variant_payloads: list[dict[str, Any]] = []
    for entry in entries:
        b_slug = slugify(entry["brand"].strip())
        p_slug = build_perfume_slug(b_slug, entry["name"].strip(), entry.get("concentration"))
        perfume_id = perfume_id_by_slug[p_slug]
        for volume_ml in entry.get("variants", []):
            variant_payloads.append(
                {
                    "perfume_id": perfume_id,
                    "volume_ml": int(volume_ml),
                    "packaging_type": "regular",
                }
            )

    if variant_payloads:
        var_stmt = insert(PerfumeVariant).values(variant_payloads)
        var_stmt = var_stmt.on_conflict_do_nothing(
            index_elements=["perfume_id", "volume_ml", "packaging_type"]
        )
        await session.execute(var_stmt)
        await session.flush()

    relation_payloads: list[dict[str, Any]] = []
    for entry in entries:
        b_slug = slugify(entry["brand"].strip())
        src_slug = build_perfume_slug(b_slug, entry["name"].strip(), entry.get("concentration"))
        src_id = perfume_id_by_slug.get(src_slug)
        if not src_id:
            continue
        for rel in entry.get("relations", []):
            tgt_brand_slug = slugify(rel["target_brand"].strip())
            tgt_slug = build_perfume_slug(
                tgt_brand_slug,
                rel["target_name"].strip(),
                rel.get("target_concentration"),
            )
            tgt_id = perfume_id_by_slug.get(tgt_slug)
            if not tgt_id or tgt_id == src_id:
                continue
            relation_payloads.append(
                {
                    "source_perfume_id": src_id,
                    "target_perfume_id": tgt_id,
                    "relation_type": rel["type"],
                    "notes": rel.get("notes"),
                }
            )

    if relation_payloads:
        rel_stmt = insert(PerfumeRelation).values(relation_payloads)
        rel_stmt = rel_stmt.on_conflict_do_nothing(
            index_elements=["source_perfume_id", "target_perfume_id", "relation_type"]
        )
        await session.execute(rel_stmt)
        await session.flush()

    return {
        "brands": len(brands_by_slug),
        "perfumes": len(perfume_payloads),
        "variants": len(variant_payloads),
        "relations": len(relation_payloads),
    }

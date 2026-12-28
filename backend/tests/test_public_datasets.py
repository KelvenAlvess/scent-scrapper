from pathlib import Path
from uuid import uuid4

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.catalog import Perfume, PerfumeVariant
from app.seeds.br_catalog import seed_br_catalog
from app.seeds.public_datasets import import_doevent_csv, import_parfumo_jsonl


def _make_scratch_dir() -> Path:
    path = Path(__file__).resolve().parent / f"_tmp_pub_{uuid4().hex[:8]}"
    path.mkdir(parents=True, exist_ok=True)
    return path


async def test_import_parfumo_jsonl_preserves_curated_and_is_idempotent(
    db_session: AsyncSession,
) -> None:
    await seed_br_catalog(db_session)

    scratch = _make_scratch_dir()
    jsonl_path = scratch / "parfumo.jsonl"
    try:
        jsonl_path.write_text(
            '{"brand_name":"Dior","perfume_name":"Sauvage","concentration":"EDP",'
            '"release_year":2018,"top_notes":["Bergamot"],"middle_notes":["Lavender"],'
            '"base_notes":["Ambroxan"],"main_accords":["Fresh Spicy"],'
            '"source_url":"https://www.parfumo.com/Perfumes/Dior/Sauvage_EDP"}\n'
            '{"brand_name":"Natura","perfume_name":"Kaiak Extremo","concentration":null,'
            '"release_year":2019,"top_notes":["Bergamot","Mandarin"],'
            '"middle_notes":["Lavender"],"base_notes":["Cedar"],'
            '"main_accords":["Citrus","Aromatic"],'
            '"source_url":"https://www.parfumo.com/Perfumes/Natura/Kaiak_Extremo"}\n'
            '{"brand_name":"' + ("X" * 200) + '","perfume_name":"' + ("Y" * 260) + '",'
            '"concentration":"Eau de Parfum","release_year":2021,'
            '"top_notes":["Oud"],"middle_notes":[],"base_notes":[],'
            '"main_accords":["Woody"],"source_url":"https://example.com/' + ("z" * 600) + '"}\n',
            encoding="utf-8",
        )

        first = await import_parfumo_jsonl(db_session, jsonl_path, batch_size=2)
        assert first["rows_read"] == 3
        assert first["perfumes_inserted"] == 2
        assert first["variants_created"] == 2

        # Curated Dior Sauvage EDP must keep PT-BR notes
        sauvage = await db_session.scalar(select(Perfume).where(Perfume.slug == "dior-sauvage-edp"))
        assert sauvage is not None
        assert sauvage.source == "br_curated"
        assert "Bergamota" in sauvage.notes["top"]

        kaiak = await db_session.scalar(
            select(Perfume).where(Perfume.name == "Kaiak Extremo")
        )
        assert kaiak is not None
        assert kaiak.source == "parfumo_jsonl"
        assert kaiak.notes["top"] == ["Bergamot", "Mandarin"]
        var = await db_session.scalar(
            select(PerfumeVariant).where(PerfumeVariant.perfume_id == kaiak.id)
        )
        assert var is not None
        assert var.volume_ml == 100

        second = await import_parfumo_jsonl(db_session, jsonl_path, batch_size=2)
        assert second["perfumes_inserted"] == 0
        assert second["variants_created"] == 0
    finally:
        if jsonl_path.exists():
            jsonl_path.unlink()
        scratch.rmdir()


async def test_import_doevent_csv_pipe_delimited_and_idempotent(
    db_session: AsyncSession,
) -> None:
    scratch = _make_scratch_dir()
    csv_path = scratch / "doevent.csv"
    try:
        csv_path.write_text(
            "brand|name_perfume|family|subfamily|fragrances|ingredients|"
            "origin|gender|years|description|image_name\n"
            "Eudora|Club 6 Exclusive|WOODY|AMBERY|Woody Amber|"
            "['Pepper', 'Vanilla', 'Cedar']|Brazil|Male|2021|Desc|img.jpg\n"
            "Natura|Humor Transforma|WOODY|WATERY|Woody Crisp|"
            "['Woody Notes', 'Fruity Notes']|Brazil|Unisex|2023|Desc|img2.jpg\n",
            encoding="utf-8",
        )

        first = await import_doevent_csv(db_session, csv_path, batch_size=10)
        assert first["rows_read"] == 2
        assert first["perfumes_inserted"] == 2
        assert first["variants_created"] == 2

        eudora = await db_session.scalar(
            select(Perfume).where(Perfume.name == "Club 6 Exclusive")
        )
        assert eudora is not None
        assert eudora.gender == "masculine"
        assert eudora.release_year == 2021
        assert eudora.notes["heart"] == ["Pepper", "Vanilla", "Cedar"]
        assert "woody" in eudora.accords

        second = await import_doevent_csv(db_session, csv_path, batch_size=10)
        assert second["perfumes_inserted"] == 0
        assert second["variants_created"] == 0
        assert await db_session.scalar(select(func.count(Perfume.id))) == 2
    finally:
        if csv_path.exists():
            csv_path.unlink()
        scratch.rmdir()

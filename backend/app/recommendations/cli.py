import argparse
import asyncio

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.database import async_session_factory, dispose_engine
from app.models.catalog import Brand, Perfume
from app.recommendations.encoder import (
    EmbeddingProvider,
    build_olfactory_document,
    get_default_embedder,
)


async def generate_perfume_embeddings(
    session: AsyncSession,
    embedder: EmbeddingProvider,
    *,
    batch_size: int = 64,
    force: bool = False,
    brand_slugs: list[str] | None = None,
    limit: int | None = None,
) -> dict[str, int]:
    stmt = select(Perfume).options(selectinload(Perfume.brand))
    if not force:
        stmt = stmt.where(Perfume.olfactory_embedding.is_(None))
    if brand_slugs:
        normalized = [slug.strip().lower() for slug in brand_slugs if slug.strip()]
        if normalized:
            stmt = stmt.join(Brand, Perfume.brand_id == Brand.id).where(Brand.slug.in_(normalized))
    if limit is not None and limit > 0:
        stmt = stmt.limit(limit)

    perfumes = list((await session.scalars(stmt)).all())
    if not perfumes:
        return {"processed": 0, "skipped": 0}

    processed = 0
    for start in range(0, len(perfumes), batch_size):
        chunk = perfumes[start : start + batch_size]
        documents = [
            build_olfactory_document(p, brand_name=p.brand.name) for p in chunk
        ]
        vectors = embedder.embed_passages(documents)
        for perfume, vector in zip(chunk, vectors, strict=True):
            perfume.olfactory_embedding = vector
        await session.flush()
        processed += len(chunk)

    await session.commit()
    return {"processed": processed, "skipped": 0}


async def _run(args: argparse.Namespace) -> None:
    embedder = get_default_embedder()
    brand_slugs = (
        [s.strip() for s in args.brands.split(",") if s.strip()]
        if args.brands
        else None
    )
    try:
        async with async_session_factory() as session:
            stats = await generate_perfume_embeddings(
                session,
                embedder,
                batch_size=args.batch_size,
                force=args.force,
                brand_slugs=brand_slugs,
                limit=args.limit,
            )
            print(f"[generate-embeddings] {stats}")
    finally:
        await dispose_engine()


def main() -> None:
    parser = argparse.ArgumentParser(description="CLI de embeddings olfativos (pgvector)")
    subparsers = parser.add_subparsers(dest="command", required=True)

    gen = subparsers.add_parser(
        "generate-embeddings",
        help="Gera embeddings olfativos para perfumes sem vetor (ou todos com --force)",
    )
    gen.add_argument("--batch-size", type=int, default=64)
    gen.add_argument("--force", action="store_true")
    gen.add_argument(
        "--brands",
        default=None,
        help="Lista separada por vírgula de slugs de marca (ex: natura,o-boticario,dior)",
    )
    gen.add_argument("--limit", type=int, default=None, help="Limite opcional de perfumes")

    args = parser.parse_args()
    asyncio.run(_run(args))


if __name__ == "__main__":
    main()

import argparse
import asyncio
import sys
from pathlib import Path

from app.core.database import async_session_factory, dispose_engine
from app.seeds.affiliate_feed import import_affiliate_feed
from app.seeds.br_catalog import seed_br_catalog
from app.seeds.fragrantica import import_fragrantica_csv
from app.seeds.public_datasets import import_public_datasets
from app.seeds.store_sync import sync_store_catalog
from app.seeds.stores import seed_stores


async def _run(args: argparse.Namespace) -> None:
    try:
        async with async_session_factory() as session:
            if args.command in ("stores", "all"):
                count = await seed_stores(session)
                print(f"[stores] upserted={count}")

            if args.command in ("br", "all"):
                json_path = Path(args.json) if getattr(args, "json", None) else None
                stats = await seed_br_catalog(session, json_path=json_path)
                print(f"[br_catalog] {stats}")

            if args.command == "fragrantica" or (args.command == "all" and args.csv):
                csv_path = Path(args.csv)
                if not csv_path.exists():
                    print(f"CSV file not found: {csv_path}", file=sys.stderr)
                    sys.exit(1)
                stats = await import_fragrantica_csv(
                    session,
                    csv_path=csv_path,
                    batch_size=args.batch_size,
                    limit=args.limit,
                    create_default_variant=not getattr(args, "no_default_variant", False),
                    default_volume_ml=getattr(args, "default_volume_ml", 100),
                )
                print(f"[fragrantica] {stats}")

            if args.command == "sync-store":
                results = await sync_store_catalog(
                    session,
                    store_slug=args.store,
                    max_pages=args.max_pages,
                )
                print(f"[sync-store] {results}")

            if args.command == "import-feed":
                feed_path = Path(args.file)
                if not feed_path.exists():
                    print(f"Feed file not found: {feed_path}", file=sys.stderr)
                    sys.exit(1)
                stats = await import_affiliate_feed(
                    session,
                    feed_path=feed_path,
                    store_slug=args.store,
                    store_name=args.store_name,
                    store_base_url=args.store_url,
                    min_confidence=args.min_confidence,
                    create_missing=args.create_missing,
                    limit=args.limit,
                )
                print(f"[import-feed] {stats}")

            if args.command == "import-public":
                raw_dir = Path(args.raw_dir) if args.raw_dir else None
                results = await import_public_datasets(
                    session,
                    source=args.source,
                    raw_dir=raw_dir,
                    redownload=args.redownload,
                    batch_size=args.batch_size,
                    limit=args.limit,
                )
                print(f"[import-public] {results}")

            await session.commit()
    finally:
        await dispose_engine()


def main() -> None:
    parser = argparse.ArgumentParser(description="CLI de seed do catálogo Scent Scrapper")
    subparsers = parser.add_subparsers(dest="command", required=True)

    subparsers.add_parser("stores", help="Seed das 7 lojas prioritárias")

    br_parser = subparsers.add_parser("br", help="Seed do catálogo curado BR e contratipos")
    br_parser.add_argument("--json", help="Caminho alternativo para br_catalog.json")

    frag_parser = subparsers.add_parser(
        "fragrantica", help="Importar dataset CSV do Fragrantica (Kaggle)"
    )
    frag_parser.add_argument("--csv", required=True, help="Caminho do arquivo CSV")
    frag_parser.add_argument("--batch-size", type=int, default=500, help="Tamanho do lote")
    frag_parser.add_argument("--limit", type=int, default=None, help="Limite opcional de linhas")
    frag_parser.add_argument(
        "--default-volume-ml",
        type=int,
        default=100,
        help="Volume padrão (ml) para variantes criadas automaticamente",
    )
    frag_parser.add_argument(
        "--no-default-variant",
        action="store_true",
        help="Não criar variante padrão ao importar perfumes",
    )

    sync_parser = subparsers.add_parser(
        "sync-store",
        help="Sincroniza catálogos abertos (In The Box e Nuancielo) com preços iniciais",
    )
    sync_parser.add_argument(
        "--store",
        choices=("all", "inthebox", "nuancielo"),
        default="all",
        help="Loja aberta a sincronizar",
    )
    sync_parser.add_argument(
        "--max-pages",
        type=int,
        default=10,
        help="Máximo de páginas por loja",
    )

    feed_parser = subparsers.add_parser(
        "import-feed",
        help="Importa feed de afiliados (CSV/XML) com matching por EAN/GTIN e fuzzy",
    )
    feed_parser.add_argument("--file", required=True, help="Caminho do arquivo CSV ou XML")
    feed_parser.add_argument("--store", default=None, help="Slug da loja (opcional)")
    feed_parser.add_argument(
        "--store-name",
        default=None,
        help="Nome amigável caso a loja ainda não exista",
    )
    feed_parser.add_argument(
        "--store-url",
        default=None,
        help="URL base caso a loja ainda não exista",
    )
    feed_parser.add_argument(
        "--min-confidence",
        type=float,
        default=0.72,
        help="Confiança mínima para match fuzzy (0.0 a 1.0)",
    )
    feed_parser.add_argument(
        "--create-missing",
        action="store_true",
        help="Cria perfumes novos quando não houver match no catálogo",
    )
    feed_parser.add_argument("--limit", type=int, default=None, help="Limite opcional de linhas")

    pub_parser = subparsers.add_parser(
        "import-public",
        help="Baixa e importa datasets públicos do Hugging Face (Parfumo 42k + doevent 26k)",
    )
    pub_parser.add_argument(
        "--source",
        choices=("all", "parfumo", "doevent"),
        default="all",
        help="Dataset público a importar",
    )
    pub_parser.add_argument("--raw-dir", default=None, help="Diretório para cache local")
    pub_parser.add_argument("--redownload", action="store_true", help="Força novo download")
    pub_parser.add_argument("--batch-size", type=int, default=1000, help="Tamanho do lote")
    pub_parser.add_argument("--limit", type=int, default=None, help="Limite opcional de linhas")

    all_parser = subparsers.add_parser("all", help="Executa seed de lojas + catálogo BR")
    all_parser.add_argument("--json", help="Caminho alternativo para br_catalog.json")
    all_parser.add_argument("--csv", default=None, help="CSV opcional do Fragrantica")
    all_parser.add_argument("--batch-size", type=int, default=500, help="Tamanho do lote")
    all_parser.add_argument("--limit", type=int, default=None, help="Limite opcional de linhas")

    args = parser.parse_args()
    asyncio.run(_run(args))


if __name__ == "__main__":
    main()

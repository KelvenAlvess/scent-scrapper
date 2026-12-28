import argparse
import asyncio
import sys
from pathlib import Path

from app.core.database import async_session_factory, dispose_engine
from app.seeds.br_catalog import seed_br_catalog
from app.seeds.fragrantica import import_fragrantica_csv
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
                )
                print(f"[fragrantica] {stats}")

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

    all_parser = subparsers.add_parser("all", help="Executa seed de lojas + catálogo BR")
    all_parser.add_argument("--json", help="Caminho alternativo para br_catalog.json")
    all_parser.add_argument("--csv", default=None, help="CSV opcional do Fragrantica")
    all_parser.add_argument("--batch-size", type=int, default=500, help="Tamanho do lote")
    all_parser.add_argument("--limit", type=int, default=None, help="Limite opcional de linhas")

    args = parser.parse_args()
    asyncio.run(_run(args))


if __name__ == "__main__":
    main()

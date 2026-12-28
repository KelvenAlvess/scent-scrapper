# Seeds do Catálogo — Scent Scrapper

Este diretório contém os arquivos e instruções para popular o catálogo inicial do banco PostgreSQL de forma idempotente.

## 1. Lojas prioritárias + Catálogo brasileiro/contratipos

Já versionado em `data/seeds/br_catalog.json` (importados referência, Natura, O Boticário, Granado, Nuancielo e In The Box com relações `inspired_by` e `flanker_of`).

```bash
cd backend
uv run python -X utf8 -m app.seeds.cli all
```

Comandos individuais:
- `uv run python -X utf8 -m app.seeds.cli stores`
- `uv run python -X utf8 -m app.seeds.cli br`

## 2. Dataset completo do Fragrantica (Kaggle)

1. Baixe um dataset CSV do Fragrantica no Kaggle (por exemplo, `fra_cleaned.csv` ou similar com colunas `Perfume`, `Brand`, `Country`, `Gender`, `Year`, `Top`, `Middle`, `Base`, `mainaccord1..5`).
2. Salve o arquivo em `data/raw/` (diretório ignorado pelo Git).
3. Execute o importador em lotes:

```bash
cd backend
uv run python -X utf8 -m app.seeds.cli fragrantica --csv ../data/raw/fra_cleaned.csv --batch-size 500
```

Para validar rapidamente com a amostra versionada do repositório:

```bash
cd backend
uv run python -X utf8 -m app.seeds.cli fragrantica --csv ../data/seeds/sample_fragrantica.csv
```

> Todos os comandos são **idempotentes** (usam `ON CONFLICT ... DO UPDATE`), podendo ser reexecutados com segurança sem duplicar registros.

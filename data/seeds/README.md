# Seeds do Catálogo — Scent Scrapper

Este diretório contém os arquivos e instruções para popular o catálogo do banco PostgreSQL de forma idempotente.

## 1. Lojas prioritárias + Catálogo brasileiro/contratipos

Já versionado em `data/seeds/br_catalog.json` (importados referência, Natura, O Boticário incluindo *The Blend Bourbon*, Granado, Nuancielo e In The Box com relações `inspired_by` e `flanker_of`).

```bash
cd backend
uv run python -X utf8 -m app.seeds.cli all
```

## 2. Sincronizador de Catálogos Abertos (perfumes + preços reais)

Sincroniza automaticamente catálogos públicos paginados da **In The Box** (Shopify `/products.json`) e **Nuancielo** (`/produtos?page=N`), cadastrando perfumes, variantes, anúncios vinculados e snapshots iniciais de preço:

```bash
cd backend
uv run python -X utf8 -m app.seeds.cli sync-store --store all
```

Via Docker:
```bash
docker compose exec app python -X utf8 -m app.seeds.cli sync-store --store all
docker compose exec app python -X utf8 -m app.recommendations.cli generate-embeddings
```

## 3. Importador de Feeds de Afiliados (CSV / XML com EAN/GTIN)

Suporta feeds no formato Awin, Lomadee, Rakuten e Google Shopping (`.csv`, `.tsv` e `.xml`), realizando matching em 3 níveis: (1) `ean_gtin` exato, (2) marca + similaridade fuzzy + volume/apresentação e (3) criação opcional com `--create-missing`:

```bash
cd backend
uv run python -X utf8 -m app.seeds.cli import-feed \
  --file ../data/seeds/sample_affiliate_feed.csv \
  --store epocacosmeticos \
  --store-name "Época Cosméticos" \
  --store-url "https://www.epocacosmeticos.com.br"
```

## 4. Datasets Públicos do Hugging Face (60.000+ perfumes, sem login)

Baixa e importa em lotes os catálogos públicos `parfumo` (42.095 perfumes com pirâmide completa e acordes) e `doevent` (26.467 perfumes, licença MIT, com ~924 Natura e ~101 Eudora), usando `ON CONFLICT DO NOTHING` para preservar os dados curados em PT-BR e criando variantes padrão de `100 ml`:

```bash
cd backend
uv run python -X utf8 -m app.seeds.cli import-public --source all --batch-size 1000
```

Para gerar embeddings prioritários (marcas BR + casas referência) rapidamente:
```bash
docker compose exec app python -X utf8 -m app.recommendations.cli generate-embeddings \
  --brands natura,o-boticario,granado,phebo,eudora,mahogany,nuancielo,in-the-box,dior,chanel,creed,yves-saint-laurent,giorgio-armani,jean-paul-gaultier,versace,lattafa,armaf,tom-ford,parfums-de-marly
```

## 5. Dataset completo do Fragrantica (Kaggle)

1. Baixe um dataset CSV do Fragrantica no Kaggle (por exemplo, `fra_cleaned.csv`, ~24k+ perfumes).
2. Salve o arquivo em `data/raw/` (diretório ignorado pelo Git).
3. Execute o importador em lotes (cria automaticamente uma variante padrão de `100 ml` para perfumes sem variante; use `--no-default-variant` ou `--default-volume-ml` para personalizar):

```bash
cd backend
uv run python -X utf8 -m app.seeds.cli fragrantica --csv ../data/raw/fra_cleaned.csv --batch-size 500
```

Para validar rapidamente com a amostra versionada do repositório:

```bash
cd backend
uv run python -X utf8 -m app.seeds.cli fragrantica --csv ../data/seeds/sample_fragrantica.csv
```

> Todos os comandos são **idempotentes** (snapshots duplicados dentro de 12h com mesmo preço e estoque não são inseridos novamente).

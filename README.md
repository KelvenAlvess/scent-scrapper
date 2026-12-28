# Scent Scrapper

Buscador de preços de perfumes com foco em **histórico de preços ao longo do tempo**, comparação entre lojas e alertas automáticos de queda de preço.

> **Status do projeto:** Etapas 1 a 5 concluídas (Docker fullstack, PostgreSQL+pgvector, seeds, 7 conectores de loja, busca sob demanda, watchlist/RabbitMQ com e-mail + `ntfy` e motor de recomendações com `fastembed` + re-ranking de preço).

## Como Rodar Localmente

### Opção 1 — Tudo via Docker Compose (Front + Back + Infra)

```bash
cp .env.example .env
docker compose up -d --build
```

Na inicialização, o container `app` aplica automaticamente as migrações Alembic, executa o seed idempotente (lojas + catálogo BR/contratipos) e serve a API e o frontend React compilado na mesma origem:
- Aplicação completa (Frontend + API): http://localhost:8000
- Swagger UI: http://localhost:8000/docs
- RabbitMQ Management UI: http://localhost:15672
- Mailpit Web UI (e-mails de teste): http://localhost:8025

### Opção 2 — Modo Desenvolvimento (Hot Reload)

1. **Subir apenas serviços de infraestrutura (PostgreSQL + pgvector, RabbitMQ e Mailpit):**
   ```bash
   cp .env.example .env
   docker compose up -d db rabbitmq mailpit
   ```

2. **Subir o backend (FastAPI), aplicar migrações, popular o catálogo e gerar embeddings:**
   ```bash
   cd backend
   uv sync
   uv run alembic upgrade head
   uv run python -X utf8 -m app.seeds.cli all
   uv run python -X utf8 -m app.seeds.cli fragrantica --csv ../data/seeds/sample_fragrantica.csv
   uv run python -X utf8 -m app.recommendations.cli generate-embeddings
   uv run uvicorn app.main:app --reload
   ```
   - Swagger UI: http://127.0.0.1:8000/docs

3. **Subir o frontend (React + Vite):**
   ```bash
   cd frontend
   npm install
   npm run dev
   ```
   - Aplicação web: http://localhost:5173
   - Regerar tipos OpenAPI após alterar rotas do backend: `npm run generate:api`

## Principais Funcionalidades Planejadas

- **Catálogo Rico (estilo Fragrantica + Rastro):** base inicial internacional alimentada por datasets públicos (notas, acordes, concentração, ano) combinada com extensão para marcas nacionais, perfumaria árabe e relações de contratipos.
- **Coleta Híbrida:**
  - **Busca sob demanda** nas lojas configuradas para consultar preços atuais e vincular anúncios.
  - **Rastreamento histórico periódico** dos perfumes/variantes favoritados (watchlist), separando rigorosamente concentração (`EDT`/`EDP`/`Parfum`), volume (`ml`), tipo (`regular`/`tester`/`decant`) e preço à vista vs. parcelado.
- **Gráficos de Histórico de Preços:** comparação temporal entre múltiplas lojas com destaque de mínima histórica e preço-alvo.
- **Recomendações Personalizadas (`pgvector` + Oportunidade de Preço):** busca vetorial por similaridade olfativa/semântica no próprio PostgreSQL, combinada com sua coleção/preferências de notas e re-ranking por desconto frente à média histórica.
- **Alertas via Mensageria:** eventos publicados no **RabbitMQ** para envio assíncrono de **e-mails** e **notificações push gratuitas** via **`ntfy`**.

## Lojas Prioritárias

- **Marketplaces:** Amazon Brasil, Mercado Livre
- **Lojas Nacionais / Casas de Perfumaria:** Natura, O Boticário, Granado, Nuancielo, In The Box

## Stack Tecnológica

- **Backend:** Python 3.12+, `uv`, FastAPI, SQLAlchemy 2.0 (async), Alembic, Pydantic v2
- **Scraping & Matching:** `httpx`, `selectolax`, `JSON-LD`, `rapidfuzz`, `Playwright` (fallback)
- **Banco de Dados & Recomendações:** PostgreSQL 16 (`pgvector/pgvector:pg16` com `vector`, `pg_trgm` e `unaccent`) + `fastembed` (ONNX CPU multilíngue) + re-ranking por oportunidade de preço
- **Mensageria & Notificações:** RabbitMQ + `FastStream`, `aiosmtplib` + Jinja2 (Mailpit em dev), `ntfy` (push gratuito via `httpx`)
- **Frontend:** React, Vite, TypeScript (npm), Tailwind CSS v4, shadcn/ui, Recharts, TanStack Query, `openapi-typescript`
- **Infraestrutura:** Monorepo monolítico modular preparado para desenvolvimento local e deploy 24/7 em VPS via Docker Compose

Para detalhes completos de arquitetura, topologia de filas, estratégia de conectores e modelagem do banco de dados, consulte [docs/architecture.md](docs/architecture.md).

## Roadmap Inicial

1. [x] Definição da stack, arquitetura e modelagem de dados (`docs/architecture.md`)
2. [x] Scaffold do monorepo (`backend/`, `frontend/`, `docker-compose.yml` com PostgreSQL + pgvector + RabbitMQ + Mailpit)
3. [x] Schema inicial (Alembic) + scripts de seed do catálogo (dataset Fragrantica + marcas BR/contratipos) + API de busca fuzzy
4. [x] Pipeline de normalização de variantes + conectores das 7 lojas com testes em fixtures + busca sob demanda (`live-offers` e `/api/listings`)
5. [x] Watchlist, histórico de preços e workers RabbitMQ (scheduler, coleta periódica com DLQ e alertas por e-mail/Mailpit + `ntfy`)
6. [x] Motor de recomendações (`pgvector` + embeddings `fastembed` + perfil olfativo + re-ranking de preço)
7. [ ] Interface React (busca, detalhe com gráfico Recharts de histórico, watchlist, recomendações e preferências de alertas)

## Licença

Distribuído sob a licença MIT. Veja [LICENSE](LICENSE) para mais informações.

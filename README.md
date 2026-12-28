# Scent Scrapper

Buscador de preços de perfumes com foco em **histórico de preços ao longo do tempo**, comparação entre lojas, recomendações personalizadas (`pgvector`) e alertas automáticos de queda de preço.

> **Status do projeto:** **MVP v1.0 concluído (Etapas 1 a 6)** — Docker fullstack, PostgreSQL+pgvector, seeds, 7 conectores de loja, busca sob demanda, watchlist/RabbitMQ com e-mail + `ntfy`, motor de recomendações com `fastembed` + re-ranking de preço, interface React completa e empacotamento 24/7 para VPS.

## Rotas da Interface

| Rota | Descrição |
| :--- | :--- |
| `/` | Busca fuzzy (`pg_trgm`) com autocomplete, filtros (marca, concentração, gênero, nota) e disparo rápido de busca nas lojas |
| `/perfumes/:id` | Pirâmide olfativa, acordes, contratipos/relações, seletor de variantes (`volume_ml` / apresentação), gráfico multi-loja em Recharts (`30d`, `90d`, `1a`, `Tudo`), tabela de ofertas ao vivo/vinculadas, vínculo manual de URL e perfumes similares (`pgvector`) |
| `/watchlist` | Variantes monitoradas, preço-alvo editável, badge de mínima histórica, refresh manual, histórico de `notification_logs` e teste de alerta (e-mail + `ntfy`) |
| `/recommendations` | Busca semântica em linguagem natural, feed **Para Você** com razões explicadas (afinidade + desconto histórico), CRUD da **Minha Coleção** (avaliações 1–5) e notas preferidas/evitadas |

## Como Rodar Localmente

### Opção 1 — Tudo via Docker Compose (Front + Back + Infra)

```bash
cp .env.example .env
docker compose up -d --build --wait
```

Na inicialização, o container `app` aplica automaticamente as migrações Alembic, executa o seed idempotente (lojas + catálogo BR/contratipos) e serve a API e o frontend React compilado na mesma origem:
- Aplicação completa (Frontend + API): http://localhost:8000
- Swagger UI: http://localhost:8000/docs
- RabbitMQ Management UI: http://localhost:15672
- Mailpit Web UI (e-mails de teste): http://localhost:8025

Para sincronizar catálogos abertos (In The Box e Nuancielo) com preços iniciais e gerar embeddings no Docker:
```bash
docker compose exec app python -X utf8 -m app.seeds.cli sync-store --store all
docker compose exec app python -X utf8 -m app.recommendations.cli generate-embeddings
```

Para expandir para **55k–60k+ perfumes** (Parfumo + doevent via Hugging Face, sem login) e gerar embeddings prioritários:
```bash
cd backend
uv run python -X utf8 -m app.seeds.cli import-public --source all --batch-size 1000
docker compose exec app python -X utf8 -m app.recommendations.cli generate-embeddings \
  --brands natura,o-boticario,granado,phebo,eudora,mahogany,nuancielo,in-the-box,dior,chanel,creed,lattafa,armaf
```

Para importar um feed de afiliados (CSV/XML com EAN/GTIN, estilo Awin/Lomadee/Google Shopping) ou o dataset do Kaggle Fragrantica, veja [data/seeds/README.md](data/seeds/README.md).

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
   - Verificação de qualidade: `npm run typecheck`, `npm run lint` e `npm run build`

## Deploy em Produção (VPS 24/7)

O arquivo [docker-compose.prod.yml](docker-compose.prod.yml) orquestra `db`, `rabbitmq`, `app`, `worker` e `scheduler` com rotação de logs, `restart: unless-stopped`, volume persistente `fastembed_cache` e sem expor portas de PostgreSQL/RabbitMQ para a internet (sem `mailpit`).

1. **Configurar variáveis de ambiente (troque todas as senhas padrão!):**
   ```bash
   cp .env.example .env
   ```
   Defina obrigatoriamente no `.env`:
   - `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_DB`
   - `RABBITMQ_USER`, `RABBITMQ_PASSWORD`
   - `SMTP_HOST`, `SMTP_PORT`, `SMTP_USERNAME`, `SMTP_PASSWORD`, `SMTP_USE_TLS`, `SMTP_FROM`, `ALERT_EMAIL_TO`
   - `NTFY_BASE_URL`, `NTFY_TOPIC` (e `NTFY_TOKEN` se o tópico for privado)
   - Opcional: `MERCADOLIVRE_ACCESS_TOKEN`, `APP_BIND_HOST` (padrão `127.0.0.1`), `APP_PORT` (padrão `8000`), `SCHEDULER_INTERVAL_MINUTES` (padrão `360`).

2. **Build e inicialização:**
   ```bash
   docker compose -f docker-compose.prod.yml build
   docker compose -f docker-compose.prod.yml up -d --wait
   ```

3. **Gerar embeddings olfativos (primeira execução ou após importar novo CSV):**
   ```bash
   docker compose -f docker-compose.prod.yml exec app python -X utf8 -m app.recommendations.cli generate-embeddings
   ```

4. **Proxy reverso HTTPS (exemplo com Caddy):**
   O container `app` escuta por padrão em `127.0.0.1:8000` (API + SPA na mesma origem):
   ```caddy
   perfumes.seu-dominio.com {
       reverse_proxy 127.0.0.1:8000
   }
   ```

## Lojas Suportadas

- **Marketplaces:** Amazon Brasil, Mercado Livre
- **Lojas Nacionais / Casas de Perfumaria:** Natura, O Boticário, Granado, Nuancielo, In The Box

## Stack Tecnológica

- **Backend:** Python 3.12+, `uv`, FastAPI, SQLAlchemy 2.0 (async), Alembic, Pydantic v2
- **Scraping & Matching:** `httpx`, `selectolax`, `JSON-LD`, `rapidfuzz`, `Playwright` (fallback)
- **Banco de Dados & Recomendações:** PostgreSQL 16 (`pgvector/pgvector:pg16` com `vector`, `pg_trgm` e `unaccent`) + `fastembed` (ONNX CPU multilíngue) + re-ranking por oportunidade de preço
- **Mensageria & Notificações:** RabbitMQ + `FastStream`, `aiosmtplib` + Jinja2 (Mailpit em dev / SMTP real em prod), `ntfy` (push gratuito via `httpx`)
- **Frontend:** React 19, Vite, TypeScript, Tailwind CSS v4, shadcn/ui + `<dialog>` nativo, Recharts v3, TanStack Query, `openapi-typescript`
- **Infraestrutura:** Monorepo monolítico modular com `Dockerfile` multi-stage (API + SPA na mesma origem) e Docker Compose para dev e produção 24/7

Para detalhes completos de arquitetura, topologia de filas, estratégia de conectores e modelagem do banco de dados, consulte [docs/architecture.md](docs/architecture.md).

## Roadmap

1. [x] Definição da stack, arquitetura e modelagem de dados (`docs/architecture.md`)
2. [x] Scaffold do monorepo (`backend/`, `frontend/`, `docker-compose.yml` com PostgreSQL + pgvector + RabbitMQ + Mailpit)
3. [x] Schema inicial (Alembic) + scripts de seed do catálogo (dataset Fragrantica + marcas BR/contratipos) + API de busca fuzzy
4. [x] Pipeline de normalização de variantes + conectores das 7 lojas com testes em fixtures + busca sob demanda (`live-offers` e `/api/listings`)
5. [x] Watchlist, histórico de preços e workers RabbitMQ (scheduler, coleta periódica com DLQ e alertas por e-mail/Mailpit + `ntfy`)
6. [x] Motor de recomendações (`pgvector` + embeddings `fastembed` + perfil olfativo + re-ranking de preço)
7. [x] Interface React completa (busca, detalhe com gráfico Recharts de histórico, watchlist, recomendações, coleção e preferências) + `docker-compose.prod.yml`

## Licença

Distribuído sob a licença MIT. Veja [LICENSE](LICENSE) para mais informações.

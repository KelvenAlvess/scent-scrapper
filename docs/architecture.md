# Arquitetura e Stack — Scent Scrapper

Este documento define a arquitetura técnica, as bibliotecas escolhidas, o modelo de dados, o pipeline de mensageria e a estratégia de coleta do **Scent Scrapper**, um buscador e rastreador de histórico de preços de perfumes desenvolvido como um **monorepo monolítico modular** para uso pessoal (rodando inicialmente local e preparado para deploy 24/7 em VPS via Docker).

---

## 1. Visão Geral da Stack

| Camada | Tecnologias | Papel no Projeto |
| :--- | :--- | :--- |
| **Backend** | Python 3.12+, `uv`, FastAPI, Uvicorn, Pydantic v2, `pydantic-settings` | API REST async, regras de negócio, documentação OpenAPI automática |
| **ORM & Migrações** | SQLAlchemy 2.0 (async + `asyncpg`), Alembic | Persistência tipada e versionamento do schema |
| **Banco de Dados** | PostgreSQL 16 (`pgvector/pgvector:pg16` com `vector`, `pg_trgm`, `unaccent`) | Catálogo canônico, busca fuzzy, busca vetorial HNSW e séries temporais de preços |
| **Recomendações** | `pgvector` + `fastembed` (ONNX CPU, multilíngue PT/EN) + Re-ranking de preço | Similaridade olfativa, busca em linguagem natural, perfil pessoal e score de oportunidade |
| **Mensageria** | RabbitMQ + `FastStream` (`aio-pika`) | Filas assíncronas de coleta (`scraping.watchlist`) e despacho de notificações (`notifications.email`, `notifications.push`) com DLQ e retentativas |
| **Notificações** | `aiosmtplib` + Jinja2 (e-mail), **`ntfy`** (push gratuito via `httpx`) | Alertas de preço-alvo e mínima histórica com e-mail + push nativo no celular/desktop |
| **Scraping & Matching** | `httpx`, `selectolax`, `JSON-LD`, `rapidfuzz`, `Playwright` (fallback) | Busca sob demanda, extração resiliente de ofertas e normalização de volume/concentração |
| **Frontend** | React, Vite, TypeScript (npm), Tailwind CSS v4, **shadcn/ui**, **Recharts** | Interface de busca, watchlist e gráficos interativos de histórico de preços |
| **Integração Front/Back** | `openapi-typescript`, `openapi-fetch`, TanStack Query, React Router | Tipos gerados automaticamente do FastAPI + cache de buscas sob demanda |
| **Qualidade & Dev** | Ruff, Pyright/Mypy, Pytest + `respx`, ESLint, Vitest, Docker Compose, Mailpit | Padronização, testes determinísticos e teste local de e-mails |

---

## 2. Arquitetura de Componentes e Fluxo Híbrido

A aplicação opera em **modo híbrido**:
1. **Busca sob demanda:** ao pesquisar um perfume na interface, o backend consulta o catálogo canônico no PostgreSQL (com busca aproximada `pg_trgm`) e aciona os conectores das lojas configuradas (com cache de curta duração) para exibir ofertas atuais.
2. **Acompanhamento histórico contínuo:** apenas os perfumes/variantes adicionados à **watchlist** entram na rotina agendada. Um agendador publica jobs no **RabbitMQ**, workers coletam os preços atuais, gravam `PriceSnapshot` e publicam eventos de alerta quando há queda relevante, preço-alvo atingido ou nova mínima histórica.

```mermaid
flowchart TD
    U["Usuario (React + Tailwind + shadcn/ui)"] -->|"1. Busca perfume"| API["FastAPI Backend"]
    API -->|"Busca fuzzy (pg_trgm)"| DB["PostgreSQL 16"]
    API -->|"2. Busca sob demanda (cache curto)"| SC["Store Connectors"]
    SC -->|"Extrai preco, volume, estoque"| NORM["Normalizador + Matcher (rapidfuzz)"]
    NORM -->|"Ofertas atuais"| U
    U -->|"3. Favorita variante / define preco-alvo"| DB

    SCHED["Scheduler (APScheduler / CLI)"] -->|"Publica jobs periodicos"| MQ["RabbitMQ"]
    MQ -->|"Fila: scraping.watchlist"| W_SCRAPE["Worker Scraper (FastStream)"]
    W_SCRAPE --> SC
    W_SCRAPE -->|"Salva PriceSnapshot"| DB
    W_SCRAPE -->|"Evento: price.alert"| MQ

    MQ -->|"Fila: notifications.email"| W_EMAIL["Worker Email (aiosmtplib + Jinja2)"]
    MQ -->|"Fila: notifications.push"| W_PUSH["Worker Push (ntfy)"]
    W_EMAIL -->|"SMTP / Mailpit (dev)"| EMAIL["Email"]
    W_PUSH -->|"POST HTTP (ntfy.sh ou self-hosted)"| PUSH["App ntfy (Mobile / Desktop)"]
```

---

## 3. Catálogo de Perfumes (Estilo Fragrantica + Rastro)

Nem o Fragrantica nem o Rastro oferecem APIs públicas abertas. Para construir um catálogo completo e sustentável:

1. **Seed Internacional (estilo Fragrantica):**
   * Scripts idempotentes em `data/seeds/` importam datasets públicos do Kaggle (CSV com marca, nome, gênero, ano, notas olfativas e acordes).
2. **Extensão Nacional, Árabes e Contratipos (estilo Rastro):**
   * Catálogo extensível para cadastrar/importar perfumes de marcas nacionais (**Natura**, **O Boticário**, **Granado**), perfumaria árabe e casas de contratipos (**Nuancielo**, **In The Box**).
   * A tabela `perfume_relations` modela relações como `inspired_by` (contratipo → inspiração) e `flanker_of`, permitindo comparar o histórico de preço de um importado com seus contratipos equivalentes.

---

## 4. Lojas Prioritárias e Estratégia de Conectores

Todos os conectores implementam a mesma interface abstrata `BaseStoreConnector`:
* `search(query: str) -> list[RawOffer]` — usado na busca sob demanda.
* `fetch_listing(url: str) -> RawPriceQuote` — usado na coleta periódica do histórico.

### Lojas mapeadas para a fase inicial

| Loja | Tipo | Estratégia de Coleta |
| :--- | :--- | :--- |
| **Mercado Livre** | Marketplace | Priorizar API oficial/pública (`api.mercadolibre.com`) para busca e consulta de anúncios |
| **Amazon Brasil** | Marketplace | Monitoramento conservador respeitando limites e proteções anti-bot (sem bypass de CAPTCHA); priorizar API oficial (PA-API/Creators) quando disponível ou acompanhamento curado de URLs |
| **Natura** | Nacional | Priorizar API JSON de catálogo / `JSON-LD` (`schema.org/Product`) via `httpx`; fallback `Playwright` se necessário |
| **O Boticário** | Nacional | Priorizar API JSON de catálogo / `JSON-LD` via `httpx`; fallback `Playwright` se necessário |
| **Granado** | Nacional | Extração via API de plataforma / `JSON-LD` + `selectolax` via `httpx` |
| **Nuancielo** | Nacional (Contratipos) | Extração via `JSON-LD` / `selectolax` via `httpx` |
| **In The Box** | Nacional (Contratipos) | Extração via `JSON-LD` / `selectolax` via `httpx` |

> A arquitetura de conectores permite plugar novas lojas (ex.: Phebo, Thera, Época Cosméticos, Beleza na Web, Sephora) adicionando um módulo isolado em `backend/app/scrapers/stores/` e registrando-o no catálogo de `stores`.

### Normalização de Variantes (Proteção da Qualidade do Histórico)
Antes de vincular qualquer oferta a um perfume do catálogo, o pipeline extrai e valida:
* **Concentração:** `EDT`, `EDP`, `Parfum`, `Extrait`, `EDC`, `Deo Colônia`, `Body Splash`
* **Volume:** `15ml`, `30ml`, `50ml`, `60ml`, `75ml`, `100ml`, `125ml`, `150ml`, `200ml`
* **Apresentação:** `regular`, `tester`, `decant`, `refill`, `coffret`
* **Condições de preço:** preço à vista (`price_cash_cents`), preço parcelado (`price_installment_cents`), parcelas máximas e disponibilidade (`in_stock`).

Todos os valores monetários são armazenados como inteiros em **centavos** (`R$ 349,90` → `34990`).

---

## 5. Mensageria (RabbitMQ) e Sistema de Notificações

### Topologia RabbitMQ
* **Exchange principal:** `scent.events` (tipo `topic`, durável)
* **Filas principais:**
  * `scraping.watchlist` — jobs de coleta de preços das variantes monitoradas (com *dead-letter queue* `scraping.watchlist.dlq` e limite de retentativas para lidar com instabilidades temporárias de lojas)
  * `notifications.email` — disparo assíncrono de e-mails HTML formatados via `aiosmtplib` + `Jinja2`
  * `notifications.push` — disparo de notificações push gratuitas
* **Controle de spam (Cooldown):** a tabela `notification_logs` registra o último alerta enviado por `(watchlist_item_id, store_listing_id, event_type)` para evitar notificações repetidas enquanto o preço permanecer igual.

### Estratégia de Push Gratuito e Leve (`ntfy`)
O worker de push implementa uma interface `PushProvider` desacoplada, adotando **`ntfy`** como provedor padrão:
* **Simplicidade extrema:** envio via `POST` HTTP assíncrono com `httpx` (título, corpo, prioridade, tags/emojis e botão de ação `Click` abrindo diretamente a oferta ou o gráfico do perfume).
* **Flexibilidade de hospedagem:** funciona de imediato com um tópico privado no servidor público `https://ntfy.sh` ou self-hosted em container Docker na futura VPS, com apps gratuitos para Android, iOS e navegador.
* **Extensibilidade:** se no futuro houver necessidade de outro canal (como Web Push ou Firebase FCM), basta adicionar um novo adaptador à interface `PushProvider` sem alterar o RabbitMQ nem as regras de alerta.

---

## 6. Motor de Recomendações (`pgvector` + Re-ranking de Preço)

Para oferecer recomendações personalizadas mesmo com um único usuário (sem Big Data), o motor combina **busca vetorial no próprio PostgreSQL** com **re-ranking por oportunidade de preço**:

1. **Embeddings Olfativos e Semânticos (`pgvector` + `fastembed`):**
   * Cada perfume do catálogo recebe um vetor `olfactory_embedding VECTOR(384)` gerado offline na ingestão a partir de sua ficha estruturada (marca, família, acordes principais, notas de fundo/coração/topo e concentração), usando um modelo ONNX leve multilíngue PT/EN via `fastembed` (`sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2`, rodando em CPU sem dependência de PyTorch ou GPU).
   * Indexado com **HNSW** (distância de cosseno) no PostgreSQL (`pgvector/pgvector:pg16`), permitindo:
     * **"Perfumes parecidos com X"** (incluindo alternativas mais baratas e contratipos).
     * **Perfil Olfativo Pessoal:** cálculo de um vetor-perfil ponderado a partir de `user_perfumes` (peso positivo para perfumes amados/possuídos e peso negativo para os marcados como "não gostei").
     * **Busca em linguagem natural:** ex. *"doce amadeirado para inverno abaixo de R$ 300"*, convertida em embedding e filtrada diretamente em SQL.
2. **Re-ranking com Inteligência de Preço e Explicabilidade:**
   * Os candidatos retornados pelo `pgvector` são reordenados por um score composto transparente:
     $$\text{Score} = w_1 \cdot \text{Similaridade Olfativa} + w_2 \cdot \text{Oportunidade de Preço} - w_3 \cdot \text{Penalidade de Notas Evitadas}$$
   * **Oportunidade de Preço** pontua melhor perfumes próximos da mínima histórica ou abaixo da média dos últimos 90 dias.
   * **Notas Evitadas** (`user_note_preferences`) penalizam ou excluem perfumes com notas que o usuário não gosta.
   * A API retorna os motivos explícitos da recomendação (notas em comum, percentual de afinidade e desconto frente à média histórica) para exibição na UI.

---

## 7. Modelagem de Dados (PostgreSQL 16 + `pgvector`)

Extensões habilitadas via Alembic:
* `vector` (armazenamento de embeddings `VECTOR(384)` e índice HNSW para recomendações)
* `pg_trgm` (busca aproximada de perfumes e marcas com índice GIN)
* `unaccent` (busca tolerante a acentos)

```mermaid
erDiagram
    BRANDS ||--o{ PERFUMES : has
    PERFUMES ||--o{ PERFUME_VARIANTS : has
    PERFUMES ||--o{ PERFUME_RELATIONS : source_perfume
    PERFUMES ||--o{ PERFUME_RELATIONS : target_perfume
    PERFUMES ||--o| USER_PERFUMES : rated_in
    PERFUME_VARIANTS ||--o{ STORE_LISTINGS : listed_as
    STORES ||--o{ STORE_LISTINGS : sells
    STORE_LISTINGS ||--o{ PRICE_SNAPSHOTS : records
    PERFUME_VARIANTS ||--o| WATCHLIST_ITEMS : tracked_in
    WATCHLIST_ITEMS ||--o{ NOTIFICATION_LOGS : triggers

    BRANDS {
        uuid id PK
        string name
        string slug UK
        string country
    }

    PERFUMES {
        uuid id PK
        uuid brand_id FK
        string name
        string slug UK
        string concentration
        int release_year
        string gender
        jsonb notes
        jsonb accords
        vector olfactory_embedding
        string source
        string image_url
    }

    USER_PERFUMES {
        uuid id PK
        uuid perfume_id FK
        string status
        int rating
        text personal_notes
        timestamp updated_at
    }

    USER_NOTE_PREFERENCES {
        uuid id PK
        string note_name UK
        string preference
        float weight
    }

    PERFUME_RELATIONS {
        uuid id PK
        uuid source_perfume_id FK
        uuid target_perfume_id FK
        string relation_type
    }

    PERFUME_VARIANTS {
        uuid id PK
        uuid perfume_id FK
        int volume_ml
        string packaging_type
        string ean_gtin
    }

    STORES {
        uuid id PK
        string name
        string slug UK
        string base_url
        string connector_type
        boolean is_active
    }

    STORE_LISTINGS {
        uuid id PK
        uuid variant_id FK
        uuid store_id FK
        string url UK
        string external_sku
        string raw_title
        float match_confidence
        boolean is_verified
        boolean is_active
    }

    PRICE_SNAPSHOTS {
        bigint id PK
        uuid store_listing_id FK
        int price_cash_cents
        int price_installment_cents
        int max_installments
        boolean in_stock
        timestamp captured_at
    }

    WATCHLIST_ITEMS {
        uuid id PK
        uuid variant_id FK
        int target_price_cents
        boolean notify_all_time_low
        boolean is_active
        timestamp created_at
    }

    NOTIFICATION_LOGS {
        bigint id PK
        uuid watchlist_item_id FK
        uuid store_listing_id FK
        string channel
        string event_type
        int price_cents
        string status
        timestamp sent_at
    }
```

### Índices Críticos
* `perfumes`: índice GIN (`gin_trgm_ops`) em texto normalizado (`brand + name`) para autocomplete instantâneo e índice **HNSW (`vector_cosine_ops`)** em `olfactory_embedding` para recomendações e busca semântica.
* `price_snapshots`: índice B-Tree composto `(store_listing_id, captured_at DESC)` para consultas rápidas de série temporal e cálculo de mínima/média histórica.
* `store_listings`: índice único em `url` e índice em `(variant_id, is_active)`.

---

## 8. Estrutura do Monorepo

```text
scent-scrapper/
├── backend/
│   ├── alembic/                      # Migrações SQLAlchemy/PostgreSQL
│   ├── app/
│   │   ├── api/                      # Rotas FastAPI (perfumes, search, history, watchlist, recommendations)
│   │   ├── core/                     # Config (pydantic-settings), DB async, logging, RabbitMQ
│   │   ├── models/                   # Entidades SQLAlchemy (incl. pgvector)
│   │   ├── schemas/                  # Contratos Pydantic v2
│   │   ├── services/                 # Busca, estatísticas históricas, recomendações (re-ranking), alertas
│   │   ├── recommendations/          # Geração de embeddings (fastembed) + cálculo de perfil olfativo
│   │   ├── scrapers/
│   │   │   ├── base.py               # BaseStoreConnector + rate limiter
│   │   │   ├── normalizer.py         # Parser de volume/concentração + rapidfuzz
│   │   │   └── stores/               # amazon, mercadolivre, natura, boticario, granado, nuancielo, inthebox
│   │   ├── workers/                  # Consumers FastStream (scraping, email, push)
│   │   ├── notifications/            # Templates Jinja2 (email) + provider ntfy
│   │   ├── scheduler.py              # Publicador periódico de jobs da watchlist
│   │   └── main.py                   # Entrypoint FastAPI
│   ├── tests/
│   │   └── fixtures/                 # HTML/JSON reais salvos para testes determinísticos
│   └── pyproject.toml
├── frontend/
│   ├── src/
│   │   ├── api/                      # Cliente tipado (openapi-typescript + openapi-fetch)
│   │   ├── components/
│   │   │   ├── ui/                   # Componentes shadcn/ui
│   │   │   └── charts/               # Gráficos de histórico de preços (Recharts)
│   │   ├── pages/                    # Busca, Detalhe/Histórico, Watchlist, Configurações de Alerta
│   │   └── main.tsx
│   ├── package.json
│   └── vite.config.ts
├── data/
│   └── seeds/                        # Scripts de importação (Kaggle Fragrantica + catálogo BR/contratipos)
├── docs/
│   └── architecture.md               # Este documento
├── docker-compose.yml                # Dev local: PostgreSQL 16 + RabbitMQ + Mailpit
├── docker-compose.prod.yml           # VPS 24/7: DB + RabbitMQ + App (API+SPA) + Worker + Scheduler
└── README.md
```

---

## 9. Ambientes de Execução

### Desenvolvimento Local (`docker-compose.yml`)
Serviços em container:
* **PostgreSQL 16 + `pgvector`** (`pgvector/pgvector:pg16`, `:5432`)
* **RabbitMQ** com Management UI (`:5672` AMQP, `:15672` painel web)
* **Mailpit** (`:1025` SMTP local, `:8025` caixa de entrada web para testar e-mails de alerta sem envio real)

Backend (`uv run uvicorn ...`), workers (`uv run faststream run ...`) e frontend (`npm run dev`) rodam localmente com hot reload.

### Produção em VPS 24/7 (`docker-compose.prod.yml`)
* `db` (PostgreSQL 16 + `pgvector` com volume persistente)
* `rabbitmq` (RabbitMQ com persistência de filas)
* `app` (FastAPI servindo `/api` e os arquivos estáticos compilados do React)
* `worker` (FastStream consumindo filas de scraping, e-mail e push)
* `scheduler` (disparando jobs da watchlist em intervalos configuráveis)
* Reverse proxy (Caddy/Nginx) com HTTPS automático (e opcionalmente um container `ntfy` self-hosted caso prefira não usar `ntfy.sh`).

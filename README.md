<div align="center">

# Navika

**Indian Mutual Fund Portfolio Intelligence, Deterministic Ledger Analytics & Grounded Document RAG Platform**

[![FastAPI](https://img.shields.io/badge/Backend-FastAPI%20%2B%20Python%203.12-009688?style=flat-square)](apps/api)
[![Next.js](https://img.shields.io/badge/Frontend-Next.js%2015%20%2B%20TypeScript-000000?style=flat-square)](apps/web)
[![PostgreSQL](https://img.shields.io/badge/Database-PostgreSQL%2016%20%2B%20pgvector-336791?style=flat-square)](docker-compose.yml)
[![Celery](https://img.shields.io/badge/Workers-Celery%20%2B%20Redis%207-DC382D?style=flat-square)](apps/api/app/workers/tasks.py)
[![License](https://img.shields.io/badge/Phases-0--11%20%26%2014%20Built-4F46E5?style=flat-square)](docs/STATUS.md)

</div>

> **Disclaimer:** FolioPilot is designed strictly for informational and educational purposes. Calculations are derived deterministically from user-entered transactions and public AMFI/mfapi feeds; it does **not** provide financial, tax, or investment advice.

---

## Table of Contents

- [What Navika Does](#what-navika-does)
- [Scope & Project Status](#scope--project-status)
- [Planning and analysis updates](#planning-and-analysis-updates)
- [Architecture & Data Flows](#architecture--data-flows)
  - [1. System & Production Network Architecture](#1-system--production-network-architecture)
  - [2. AMFI NAV Ingestion & SIP Ledger Pipeline](#2-amfi-nav-ingestion--sip-ledger-pipeline)
  - [3. Grounded AI Assistant & Document RAG Loop](#3-grounded-ai-assistant--document-rag-loop)
- [Worked Examples](#worked-examples)
  - [Example 1: Average-Cost Ledger & Realized Gains](#example-1-average-cost-ledger--realized-gains)
  - [Example 2: Asset Class Rebalancing (`drift_score = 10.0000`)](#example-2-asset-class-rebalancing-drift_score--100000)
  - [Example 3: 4-Factor Portfolio Risk Score](#example-3-4-factor-portfolio-risk-score)
  - [Example 4: API + Assistant Grounded RAG & Offline PDF Inspection](#example-4-api--assistant-grounded-rag--offline-pdf-inspection)
- [Feature Breakdown](#feature-breakdown)
- [Routes, API Modules, AI Tools & Workers](#routes-api-modules-ai-tools--workers)
- [Quickstart (Local Development)](#quickstart-local-development)
- [Configuration & AI Provider Options](#configuration--ai-provider-options)
- [Production Deployment & Operations](#production-deployment--operations)
- [Testing, Contract Parity & Evaluations](#testing-contract-parity--evaluations)
- [Makefile Reference](#makefile-reference)
- [Repository Structure](#repository-structure)
- [Security Highlights](#security-highlights)
- [Topic Documentation Index](#topic-documentation-index)

---

## What Navika Does

Navika is a self-hostable workspace for tracking Indian mutual fund portfolios, SIPs, and financial goals. The repository and local service names use `FolioPilot`.

1. **Tracks AMFI Mutual Funds Automatically**: Syncs daily schemes and NAVs from AMFI `NAVAll.txt`, classifies schemes deterministically across `5` asset classes and `47` sub-categories, and backfills historical series via `mfapi.in`.
2. **Maintains an Audit-Grade Transaction Ledger**: Computes positions via chronological weighted average cost with row-level `FOR UPDATE` portfolio locks preventing negative-unit sells, supports `.xlsx` bulk imports with duplicate detection and batch undo, and automates monthly SIPs.
3. **Evaluates Performance, Drift & Risk Purely in Code**: Calculates exact XIRR (`> 30` days), historical value curves, asset-class drift rebalance suggestions, a 4-factor `0–100` risk score, `12%` goal projections, SIP adherence health, benchmark NAV replay, user-entered TER cost drag, and Monte Carlo goal probability.
4. **Answers Portfolio Questions with Verifiable Numbers & Citations**: Pairs a read-only `ToolRegistry` (`20` tools) and numeric grounding guard with hybrid `FTS + pgvector` PDF factsheet search and explicit refusal thresholds—running completely free locally (`LLM_PROVIDER=fake`) or against any OpenAI-compatible model endpoint.
5. **Monitors & Ships Production-Ready**: Evaluates drift/SIP/goal alerts via Celery Beat with hysteresis, cooldowns, daily-capped SMTP emails, and SSRF-hardened signed webhooks, packaged in non-root containers behind Caddy HTTPS.

---

## Scope & Project Status

| Status | Phases / Features | Details |
| :--- | :--- | :--- |
| **Implemented** | **Phases 0–11 & 14** | Full platform from Auth, AMFI Master, Ledger, SIPs, Excel Imports, Valuation/XIRR, Rebalancing/Risk/Goals, AI Assistant, Document RAG, Eval Harness, Insights, Alerts, and Production Packaging ([docs/STATUS.md](docs/STATUS.md)) |
| **Follow-up releases** | **Excel guide, fund overlap, and goal scenarios** | Separate sample workbook view, factsheet-based exposure, and editable goal what-ifs |
| **Deferred** | **Phases 12 and 13** | CAS PDF import, FIFO tax lots, and capital gains tax reporting |
| **Offline-Safe by Default** | **AI & Email** | Runs out of the box with `LLM_PROVIDER=fake`, `EMBEDDING_PROVIDER=none`/`fake`, and `EMAIL_PROVIDER=none`—no paid keys required locally |

---

## Planning and analysis updates

1. **Excel import guide.** Open **Portfolio → Import from Excel** to upload directly. **View Excel guide** opens the annotated example and filled `.xlsx` download separately. The preview shows the resolved scheme and row-level errors before commit.
2. **Fund overlap.** Open **Portfolio → Fund overlap**. Link one dated factsheet with a holdings table to each scheme from **Fund Documents & Factsheets**. Navika displays shared securities, pair overlap, reported sector exposure, source pages, and coverage for the holdings it can read. [Fund overlap method](docs/insights.md#5-fund-overlap)
3. **Goal scenarios.** Open **Goals → Scenarios** to compare the current plan with a recurring SIP increase, a lump sum today, or a different target date. Adjust annual return and inflation to compare projected balance, shortfall, and purchasing power. [Goal scenario method](docs/goals.md#4-scenario-comparison)

## Architecture & Data Flows

### 1. System & Production Network Architecture

In production ([docker-compose.prod.yml](docker-compose.prod.yml)), **Caddy** is the sole public entrypoint on ports `80`/`443` so the Next.js UI and FastAPI `/api/*` endpoints share a single origin—keeping `HttpOnly; Secure; SameSite=Lax` refresh cookies strictly first-party while isolating Postgres (`pgvector`) and Redis inside an internal network with no published host ports.

```mermaid
flowchart LR
    User(["Browser / Investor"]) -->|HTTPS :443 / HTTP :80| Caddy["Caddy Proxy<br/>Auto TLS + Security Headers<br/>11 MB Body Cap + Gzip"]

    subgraph Edge["Edge Network (Same Origin)"]
        Caddy -->|"/*"| Web["Next.js 15 Standalone<br/>apps/web (:3000, non-root)"]
        Caddy -->|"/api/*"| API["FastAPI Backend<br/>apps/api (:8000, non-root)"]
    end

    subgraph Internal["Internal Network (No Host Ports / No Egress)"]
        API -->|AsyncPG / SQLAlchemy 2.0| DB[("PostgreSQL 16<br/>+ pgvector + pg_trgm")]
        API -->|Rate Limits & Broker| Redis[("Redis 7<br/>AOF + requirepass")]
        Beat["Celery Beat<br/>Periodic Scheduler"] --> Redis
        Redis --> Worker["Celery Worker<br/>Background Tasks"]
        Worker --> DB
    end

    Worker -.->|Daily NAV Sync & Backfill| AMFI["AMFI / mfapi.in"]
    API -.->|Optional openai_compat| LLM["LLM & Embedding Provider"]
    Worker -.->|Alerts: Email / HMAC Webhook| Notif["SMTP / Webhook Endpoints"]
```

### 2. AMFI NAV Ingestion & SIP Ledger Pipeline

Background jobs acquire Redis distributed locks with Lua owner verification so overlapping schedules cannot duplicate trades or overwrite partial feeds. Every SIP execution creates a regular ledger `buy` stamped with `sip_installment_id` (unique constraint `uq_transactions_sip_installment_id`)—protecting managed entries from accidental manual edits (`HTTP 409 TRANSACTION_MANAGED_BY_SIP`) unless skipped cleanly through the SIP schedule.

```mermaid
flowchart TD
    Cron["Celery Beat Schedules<br/>(NAV Sync / SIP Execute / Alerts)"] --> Queue["Redis Task Queue"]
    Queue --> Lock{"Acquire Redis<br/>Distributed Lock"}
    Lock -->|Locked elsewhere| Skip["Skip cleanly"]
    Lock -->|Acquired| JobType{"Task Type"}

    JobType -->|sync_amfi_nav| FetchAMFI["Stream AMFI NAVAll.txt<br/>Check >= 5,000 & >= 70% schemes"]
    FetchAMFI --> Classify["Deterministic Classifier<br/>5 Asset Classes / 47 Sub-Categories"]
    Classify --> UpsertFunds["Batch Upsert funds<br/>(500/chunk)"]

    JobType -->|execute_due_sip_installments| FetchDue["Select Due SIP Installments<br/>for Active Schedules"]
    FetchDue --> TxnLock["Lock Installment + Portfolio Row<br/>(SELECT ... FOR UPDATE)"]
    TxnLock --> NavLookup["Resolve On-Date or Prior<br/>Trading-Day NAV (No Lookahead)"]
    NavLookup --> LedgerBuy["Insert Managed BUY Transaction<br/>(uq_transactions_sip_installment_id)"]
```

### 3. Grounded AI Assistant & Document RAG Loop

Uploaded mutual fund PDFs are parsed offline page-by-page (separating Markdown tables from prose and stripping repeated headers/footers), chunked, and indexed into both PostgreSQL `tsvector` and `pgvector` embeddings. When the assistant answers, it uses read-only tools, checks numeric values against tool outputs, enforces retrieval refusal cutoffs (`RETRIEVAL_MIN_COSINE`, keyword overlap), and emits `[n]` citations over Server-Sent Events (SSE).

On **Fund Documents & Factsheets**, Navika serves a pinned quantized MiniLM model and WebAssembly runtime from its web app. The browser processes passages while this page is open and saves the vectors to the signed-in document library. Later searches combine those vectors with keyword matches and keep the source page. Keyword search is available during setup and on browsers that cannot run the model. `EMBEDDING_PROVIDER=none` works for this feature without an API key or an inference server. The separate assistant retains its existing server settings.

Deploy the API migrations with `alembic upgrade head` and build the frontend with `npm run build`. The build copies the pinned browser runtime into `public/document-models`. Include `public` and `.next/static` when publishing a standalone build, as the web Dockerfile does. Serve production over HTTPS so the browser can cache the model. The repository's sample PDFs are synthetic fixtures for local testing.

```mermaid
sequenceDiagram
    actor U as User
    participant W as Next.js UI (/assistant)
    participant A as FastAPI (/assistant/.../messages)
    participant T as Read-Only ToolRegistry (20 Tools)
    participant RAG as Hybrid Retrieval (FTS + pgvector + RRF)
    participant M as LLMClient (fake / openai_compat)

    U->>W: "What is my equity drift and exit load?"
    W->>A: POST SSE Stream Request
    A->>M: Stream turn with read-only tool schemas
    M-->>A: ToolCall get_rebalance_suggestions + search_documents
    A->>T: Execute portfolio rebalance engine (ownership scoped)
    A->>RAG: Hybrid search_documents (simple FTS + pgvector RRF)
    RAG-->>A: Top ranked chunks or NO_RELEVANT_DOCUMENTS
    T-->>A: Exact Decimal values + "as of" metadata
    A->>M: Provide tool outputs
    M-->>A: Streamed response with [1] citations
    A->>A: Verify grounding & citation bounds
    A-->>W: SSE events: tool_call, text_delta, citations, message_end
```

---

## Worked Examples

### Example 1: Average-Cost Ledger & Realized Gains

Suppose you record three transactions on **Parag Parikh Flexi Cap Fund (`122639`)** inside a portfolio:

| Date | Action | Units | NAV (₹) | Amount (₹) | Running Units | Cost Basis (₹) | Avg Cost / Unit | Realized Gain (₹) |
| :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `2025-01-10` | `BUY` | `100.0000` | `50.0000` | `5,000.00` | `100.0000` | `5,000.00` | `₹50.0000` | `₹0.00` |
| `2025-02-10` | `BUY` | `50.0000` | `60.0000` | `3,000.00` | `150.0000` | `8,000.00` | `₹53.3333` | `₹0.00` |
| `2025-03-10` | `SELL` | `30.0000` | `70.0000` | `2,100.00` | **`120.0000`** | **`6,400.00`** | `₹53.3333` | **`+₹500.00`** |

- **How it works**: On sell, cost removed is `30 × (8,000 / 150) = ₹1,600.00`, leaving `₹8,000 - ₹1,600 = ₹6,400.00` cost basis and `₹2,100 - ₹1,600 = ₹500.00` booked realized profit. Attempting to sell `> 120` units chronologically raises `HTTP 409 INSUFFICIENT_UNITS`.

---

### Example 2: Asset Class Rebalancing (`drift_score = 10.0000`)

Target allocation: **Equity `60.00%`**, **Debt `30.00%`**, **Gold `10.00%`**.  
Actual holdings total **`₹1,00,000.00`**: Equity `₹70,000.00`, Debt `₹20,000.00`, Gold `₹10,000.00`.

| Asset Class | Current Value | Current % | Target % | Target Value | Drift % | Suggested Action | Amount (₹) |
| :--- | ---: | ---: | ---: | ---: | ---: | :--- | ---: |
| **Equity** | `₹70,000.00` | `70.00%` | `60.00%` | `₹60,000.00` | `+10.00%` | **SELL** | `₹10,000.00` |
| **Debt** | `₹20,000.00` | `20.00%` | `30.00%` | `₹30,000.00` | `-10.00%` | **BUY** | `₹10,000.00` |
| **Gold** | `₹10,000.00` | `10.00%` | `10.00%` | `₹10,000.00` | `0.00%` | Hold | `₹0.00` |

$$\text{drift\_score} = \frac{|+10.00| + |-10.00| + |0.00|}{2} = \mathbf{10.0000}$$

Differences below **`₹500.00`** (`REBALANCE_MIN_AMOUNT`) or **`1.00%`** (`REBALANCE_MIN_CLASS_DRIFT_PCT`) are automatically filtered out as noise. Rebalance snapshots can be saved (`POST /api/v1/portfolios/{id}/rebalance-runs`) for historical comparison.

---

### Example 3: 4-Factor Portfolio Risk Score

Each portfolio (`GET /api/v1/portfolios/{id}/risk`) and the aggregate investor book (`GET /api/v1/risk/summary`) are scored deterministically from `0` to `100` (**Conservative `0–33`**, **Moderate `34–66`**, **Aggressive `67–100`**):

| Factor | Weight | Formula Summary |
| :--- | :---: | :--- |
| **1. Equity Exposure** | `40` | $40 \times \frac{\sum (\text{value}_i \times f_{\text{equity}, i})}{\text{total\_value}}$ (Pure Equity `1.0`, Aggressive Hybrid `0.75`, Balanced Advantage/Hybrid `0.50`, Equity Savings `0.35`, Conservative Hybrid `0.20`, Arbitrage/Debt/Gold `0.0`) |
| **2. Small-Cap Allocation** | `25` | $25 \times \frac{\text{value}_{\text{small-cap}}}{\text{total\_value}}$ |
| **3. Single-Fund Concentration** | `20` | Largest scheme % share: `≥ 50%` → `20` pts, `≥ 35%` → `13` pts, `≥ 20%` → `7` pts, `< 20%` → `0` pts |
| **4. Category Volatility** | `15` | Value-weighted SEBI sub-category volatility (`2` pts Debt up to `15` pts Small-Cap, capped at factor max `15`) |

---

### Example 4: API + Assistant Grounded RAG & Offline PDF Inspection

#### 1. Ask the Grounded Assistant (`POST /api/v1/assistant/conversations/{id}/messages`)
```bash
curl -N -X POST http://localhost:8000/api/v1/assistant/conversations/<CONV_ID>/messages \
  -H "Authorization: Bearer <ACCESS_TOKEN>" \
  -H "Content-Type: application/json" \
  -d '{"content": "What is the expense ratio mentioned in my uploaded factsheet?"}'
```
Streamed SSE output includes verified tool calls and exact document citations:
```text
event: tool_call
data: {"id":"call_docs_1","name":"search_documents","args":{"query":"What is the expense ratio..."}}

event: text_delta
data: {"text":"According to the document: Direct Plan Total Expense Ratio is 0.45% per annum [1]"}

event: message_end
data: {"citations":[{"n":1,"document_title":"Synthetic Growth Factsheet","page_number":1}],"citation_issues":[]}
```

#### 2. Inspect a Local Factsheet PDF Offline (`make doc-inspect`)
Place any local factsheet under `apps/api/evals/local-docs/` (gitignored; nothing written to DB or uploaded):
```powershell
make doc-inspect FILE=tests/fixtures/docs/synthetic-growth-factsheet.pdf
```
Prints page counts, average characters/page, table detections, chunk min/median/max statistics, stripped repeated headers/footers, warnings (e.g., scanned PDF detection), and trimmed previews of the first `5` chunks plus every table chunk.

---

## Feature Breakdown

| Domain | Implemented Capabilities |
| :--- | :--- |
| **Auth & Security** | Registration/login/logout/logout-all, memory-only 15m JWT access tokens, rotating 7-day `HttpOnly` `fp_refresh` cookies (`Path=/api/v1/auth`, `SameSite=Lax`), `REFRESH_GRACE_SECONDS=10` multi-tab grace window, reuse family revocation (`REFRESH_TOKEN_REUSED`), Redis rate limits, Origin validation |
| **Fund Master & NAV** | Daily AMFI `NAVAll.txt` parsing (~14,500+ schemes), sanity guards (`>= 5,000` schemes & `>= 70%` active retention), `docs/classification.json` taxonomy (`5` asset classes, `47` sub-categories), full-text/substring/ISIN/code search, on-demand `mfapi.in` NAV backfill |
| **Portfolios & Ledger** | Portfolio CRUD, target allocation editor (`decimal.js` `100.00%` sum check), append-only buy/sell ledger with `FOR UPDATE` locks, weighted average cost positions, realized gains |
| **SIP Automation** | Monthly schedule preview (`day_of_month` `1..28`), annual step-up math, pause/same-day-resume cancellation & end controls, catch-up Celery execution, `sip_installment_id` unique ledger linking & skip workflow |
| **Excel Imports** | Direct upload, separate column guide and filled workbook, blank `.xlsx` template (`GET /api/v1/imports/template`), row preview, duplicate detection, skip-invalid commits, and batch undo |
| **Valuation & XIRR** | Portfolio & aggregate dashboard valuation with explicit `"as of"` dates, NAV fallback attribution, closed-form/Brent XIRR (`> 30` days; short-period flags), `1M`/`6M`/`1Y`/`3Y`/`5Y`/`MAX` portfolio value series |
| **Rebalance, Risk & Goals** | Drift calculation, saved rebalance runs, four-factor risk gauge, saved-goal projections, and scenario comparisons with editable inflation and return assumptions |
| **AI Assistant & RAG** | Streaming chat, strict read-only `ToolRegistry` (`20` tools), numeric grounding verifier, natural-language goal extraction (`/assistant/parse-goal`), PDF ingestion (`<= 10 MB`, `<= 60` pages) with `FTS + pgvector` RRF search & refusal thresholds, deterministic & live evaluation harness (`python -m app.evals`) |
| **Insights** | SIP adherence and what-ifs, cash-flow-matched benchmark replay, expense-ratio cost drag, Monte Carlo goal probability, and factsheet-based fund overlap |
| **Alerts & Notifications** | `DRIFT_ABOVE`, `SIP_DELAYED`, and `GOAL_OFF_TRACK` rules with hysteresis & cooldown deduplication, in-app notification center & unread counter, daily-capped SMTP email delivery (`5/day`), HMAC-SHA256 signed webhooks with DNS resolution & private-IP SSRF blocking |
| **Production Packaging** | Multi-stage non-root Dockerfiles (`api` & Next.js `standalone` `web`) with `HEALTHCHECK`, `python -m app.cli check-config`, Caddy TLS/security-header proxy, `backup.sh` / `restore.sh`, GitHub Actions CI + GHCR build + SSH deploy workflows |

---

## Routes, API Modules, AI Tools & Workers

<details>
<summary><strong>12 Next.js App Router Pages, 16 FastAPI Routers, 20 Read-Only AI Tools & 12 Celery Tasks</strong> (click to expand)</summary>

- **Frontend Pages (`apps/web/src/app`)**:
  - **Public / Auth**: `/` (`page.tsx`), `/login`, `/register`
  - **Authenticated**: `/dashboard`, `/portfolios`, `/portfolios/[id]`, `/funds`, `/funds/[schemeCode]`, `/risk`, `/goals`, `/documents`, `/assistant`, `/alerts`
- **FastAPI Routers (`apps/api/app/api/v1/`)**:
  `health`, `auth`, `users`, `funds`, `nav`, `portfolios`, `sips`, `imports`, `valuation`, `rebalance`, `risk`, `goals`, `assistant`, `documents`, `insights`, `alerts`
- **Read-Only AI Tools (`apps/api/app/ai/tools/`)**:
  `list_portfolios`, `get_holdings`, `list_transactions`, `list_sips`, `get_valuation`, `get_value_history`, `what_if_allocation`, `get_rebalance_suggestions`, `get_risk_score`, `list_goals`, `get_goal`, `project_goal`, `get_sip_health`, `compare_benchmark`, `get_cost_drag`, `get_goal_probability`, `search_funds`, `get_fund`, `list_documents`, `search_documents`
- **Alembic Schema Revisions (`14`)**: `0001_initial_extensions` through `0014_browser_document_passages`
- **Celery Worker Tasks (`12` tasks, `9` Beat entries in `apps/api/app/workers/beat_schedule.py`)**:
  - Periodic Beat tasks: `sync_amfi_nav` (morning & evening), `execute_due_sip_installments` (morning & evening), `evaluate_alerts` (morning & evening), `purge_expired_refresh_tokens`, `purge_expired_import_previews`, `purge_stale_document_uploads`
  - On-demand tasks: `ping`, `backfill_nav_history`, `execute_pending_for_fund`, `process_document`, `embed_document`, `deliver_notification_delivery`

</details>

---

## Quickstart (Local Development)

### Prerequisites
- Docker Engine / Docker Desktop with Compose v2
- Python 3.12 (`uv`) and Node.js 20+ (for host linting/tests/builds)
- **Windows Playwright cache rule**: set `PLAYWRIGHT_BROWSERS_PATH=D:\caches\playwright` before installing/running Chromium so large browser binaries stay off `C:`.

### Boot Stack & Verify Locally
```powershell
# 1. Copy environment templates (do not commit .env)
copy .env.example .env
copy apps\web\.env.example apps\web\.env.local

# 2. Start PostgreSQL (pgvector), Redis, API, Worker, Beat & Web
make up

# 3. Apply database migrations & check service health
make migrate
make smoke
```
- **Web App**: `http://localhost:3000`
- **API & Interactive OpenAPI Docs** (enabled in `development` mode): `http://localhost:8000` / `http://localhost:8000/docs`
- Register your first investor account through `/register` (dashboard populates once a portfolio and transactions or imports are added).

> **Docker Volume Safety Rule:** Never run `docker compose down -v`, `docker volume prune`, or `docker image prune -a` against your development stack. Tear down only with `make down` (`docker compose down` without `-v`).

---

## Configuration & AI Provider Options

All variables are documented with defaults in [.env.example](.env.example) and production placeholders in [.env.prod.example](.env.prod.example):

| Group | Key Variables | Default / Local Behavior |
| :--- | :--- | :--- |
| **Core & Security** | `ENVIRONMENT`, `DATABASE_URL`, `REDIS_URL`, `JWT_SECRET`, `CORS_ORIGINS`, `TRUST_PROXY_HEADERS` | `ENVIRONMENT=development`; outside dev `JWT_SECRET >= 32` chars and explicit `CORS_ORIGINS` are enforced at startup |
| **Frontend Build** | `NEXT_PUBLIC_API_URL` | Baked into `web` bundle at `next build` / `docker build` time (`http://localhost:8000` locally, `https://<DOMAIN>` behind Caddy) |
| **AMFI & Feeds** | `AMFI_NAV_URL`, `MFAPI_BASE_URL`, `FUND_SYNC_MIN_SCHEMES`, `FUND_INACTIVE_AFTER_DAYS` | Public feeds (`NAVAll.txt` and `mfapi.in`); no API key needed |
| **AI Assistant (Optional)** | `LLM_PROVIDER`, `LLM_BASE_URL`, `LLM_API_KEY`, `LLM_MODEL`, `ASSISTANT_LOG_CONTENT` | Defaults to `LLM_PROVIDER=fake` (deterministic, zero network). Set `openai_compat` + base URL/key/model for OpenAI-compatible local (Ollama/vLLM) or hosted APIs |
| **Server-Side Document RAG (Optional)** | `EMBEDDING_PROVIDER`, `EMBEDDING_BASE_URL`, `EMBEDDING_API_KEY`, `EMBEDDING_MODEL`, `EMBEDDING_DIMENSIONS`, `RETRIEVAL_MIN_COSINE` | Defaults to `none`. The Documents page can generate vectors in the browser regardless of these settings. `openai_compat` enables optional server-side embedding. |
| **Alerts & Webhooks (Optional)** | `WEBHOOK_SIGNING_KEY`, `EMAIL_PROVIDER`, `SMTP_HOST`, `SMTP_PORT`, `SMTP_USERNAME`, `SMTP_PASSWORD`, `EMAIL_FROM` | Defaults to `EMAIL_PROVIDER=none` (in-app notifications + signed webhooks still work) |

---

## Production Deployment & Operations

Full Linux VM setup (Docker, Caddy automatic Let's Encrypt HTTPS, firewall rules, migrations, log rotation, systemd/cron backups, rolling updates, rollback, and pre-launch checklist) is documented in **[docs/deploy.md](docs/deploy.md)**.

```powershell
# Validate production configuration rules (prints only variable names & issues, never secret values)
make prod-check

# Build hardened production images and run full local Caddy + non-root verification (-p foliopilot-prodtest)
make prod-test

# Verify pg_dump custom backup + clean-database pg_restore row parity (-p foliopilot-prodtest)
make backup-restore-test
```

---

## Testing, Contract Parity & Evaluations

- **Isolated Test Databases**: Backend integration tests enforce PostgreSQL databases ending in `_test` (`TEST_DATABASE_URL`, e.g., `foliopilot_test`) and Redis DB `1` (`TEST_REDIS_URL`). Deterministic evaluations run against an isolated `foliopilot_eval` database.
- **Zero Mock Drift**: `make contract` regenerates `110` API contract JSON fixtures directly from backend Pydantic schemas into `apps/web/src/test/fixtures/contract/`, validated at runtime in TypeScript via Zod schemas and Vitest.
- **Quality Gates**:
  ```powershell
  make lint        # Backend Ruff lint + Frontend ESLint (including SSR hydration rule)
  make typecheck   # Backend mypy --strict + Frontend tsc --noEmit
  make test-api    # Backend unit + integration pytest suite
  make test-web    # Frontend Vitest suite (UI + SSR hydration + Zod contract fixtures)
  make contract    # Regenerate & check OpenAPI contract parity
  make eval-ci     # Deterministic RAG retrieval, 38-case tool & 10-agent self-test gate
  make e2e         # Full-browser Playwright E2E suite (apps/web/e2e/*.spec.ts)
  ```

---

## Automatic NAV updates

Celery Beat queues the AMFI NAV sync daily at 9:30 p.m. and 6:00 a.m. India time. The worker fetches the official feed and updates the database while the browser is closed. When a worker starts after a gap of at least 18 hours since the last successful run, it checks for missed updates using the same sync task.

For a local setup, keep Docker running and start the services with `docker compose up -d db redis api worker beat`. If the computer sleeps or Docker stops, the services can resume syncing when they come back online. An always-on host is required for updates while the computer is off.

To reload the worker after an update and see the result, use `docker compose restart worker beat` and `docker compose logs -f worker beat`. For an immediate check on an already-running stack, use `docker compose exec api python -m app.cli sync-nav`. In Navika, the Manager shows the holdings' NAV date separately from the time of the last successful AMFI sync.

---

## Makefile Reference

| Target | Description |
| :--- | :--- |
| `make up` / `make down` / `make logs` | Start, stop (preserving volumes), or stream container logs |
| `make migrate` / `make makemigration m="..."` | Apply Alembic migrations or autogenerate a revision |
| `make test` / `make test-api` / `make test-web` | Run backend pytest and frontend Vitest suites |
| `make lint` / `make format` / `make typecheck` | Run Ruff + ESLint, formatters, and `mypy --strict` + `tsc --noEmit` |
| `make contract` / `make e2e` / `make smoke` | Verify backend-frontend Zod parity, run Playwright E2E, or run stack smoke checks |
| `make rebuild-web` / `make rebuild-python` | Rebuild images and refresh dependency volumes after lockfile updates |
| `make sync-nav` / `make backfill-nav CODE=...` / `make reclassify` | Manually trigger AMFI sync, scheme backfill, or fund classification |
| `make run-sips` / `make embed-pending` / `make reembed` | Execute due SIP catch-up or compute/recompute document vector embeddings |
| `make doc-inspect FILE=<path>` | Run offline Phase 8 PDF extraction and chunking inspection |
| `make eval-seed` / `eval-retrieval` / `eval-tools` / `eval-selftest` / `eval-calibrate` / `eval-ci` | Run deterministic evaluation harness suites against `foliopilot_eval` |
| `make eval-agent` / `eval-judge-calibration` / `eval-compare A=... B=...` | Run live LLM/judge evaluation suites (`openai_compat`) and scorecard diffs |
| `make prod-check` / `prod-test` / `backup-restore-test` | Run production config checks, isolated Caddy prod-test stack, and backup/restore tests |

---

## Repository Structure

```text
.
├── .github/workflows/          # CI gate + GHCR build + SSH deploy workflows
├── apps/
│   ├── api/                    # FastAPI backend, Celery workers & eval harness
│   │   ├── alembic/            # 12 PostgreSQL migrations (pgvector, pg_trgm, ledger, RAG, alerts)
│   │   ├── app/
│   │   │   ├── ai/             # Fake/OpenAI-compat clients, 20 read-only tools, SSE, grounding
│   │   │   ├── api/v1/         # 16 domain FastAPI routers
│   │   │   ├── core/           # Config, security, DB/Redis, errors, constants
│   │   │   ├── evals/          # Evaluation runner, datasets, metrics, baseline.json
│   │   │   ├── models/         # SQLAlchemy 2.0 ORM models
│   │   │   ├── repositories/   # Row-locked & batch Postgres repositories
│   │   │   ├── schemas/        # Pydantic v2 request/response envelopes
│   │   │   ├── services/       # Pure valuation/XIRR/rebalance/risk/goals/SIP/RAG engines
│   │   │   └── workers/        # Celery tasks & Beat schedules
│   │   ├── scripts/            # Fixture & classification generators
│   │   ├── tests/              # Unit & integration pytest suites + synthetic .xlsx/.pdf fixtures
│   │   └── Dockerfile          # Multi-stage non-root production API image
│   └── web/                    # Next.js 15 App Router frontend
│       ├── src/app/            # 12 routes (public auth + authenticated workspace)
│       ├── src/components/     # Recharts visualizations, dialogs, tables & UI components
│       ├── src/lib/            # API client, silent cookie refresh, Zod schemas, Decimal helpers
│       ├── src/test/           # Vitest unit, SSR hydration & contract fixture tests
│       ├── e2e/                # Playwright end-to-end browser specs & full route tour
│       └── Dockerfile          # Multi-stage standalone non-root web image
├── deploy/caddy/Caddyfile      # Single-origin reverse proxy with TLS & security headers
├── docs/                       # Architecture specs, ROADMAP.md, STATUS.md & deploy.md
├── scripts/                    # Operational backup/restore, smoke & prod-test scripts
├── docker-compose.yml          # Local development stack (6 services)
├── docker-compose.prod.yml     # Hardened production stack (+ docker-compose.prod-local.yml)
├── CONVENTIONS.md              # Engineering contract & error codes
└── Makefile                    # Unified developer & operations workflows
```

---

## Security Highlights

- **Credential & Cookie Hardening**: Short-lived access JWTs stay strictly in JS memory; `fp_refresh` is `HttpOnly`, `SameSite=Lax`, `Secure` (in production), and scoped to `Path=/api/v1/auth` with family reuse detection.
- **Anti-Enumeration**: Cross-user lookups on portfolios, transactions, SIPs, imports, rebalance runs, goals, documents, and alerts return `HTTP 404` rather than `403`.
- **SSRF & Webhook Safety**: Alert webhook destinations resolve DNS prior to dispatch, block loopback/private/link-local CIDRs, pin resolved IPs against DNS rebinding, and sign payloads with HMAC-SHA256 (`WEBHOOK_SIGNING_KEY`).
- **Container & Log Hygiene**: Non-root UIDs across production images, `read_only` filesystems with scoped `tmpfs`, sensitive token/cookie/password redaction in `structlog`, and zero host ports published for Postgres or Redis in production.

---

## Topic Documentation Index

| Guide | Covers |
| :--- | :--- |
| [CONVENTIONS.md](CONVENTIONS.md) | Architectural rules, error code catalog, decimal/precision standards |
| [docs/STATUS.md](docs/STATUS.md) & [docs/ROADMAP.md](docs/ROADMAP.md) | Phase-by-phase deliverables, route/task inventory & known gaps |
| [docs/deploy.md](docs/deploy.md) | Single-VM production deployment, Caddy TLS, systemd backups & rollback |
| [docs/classification.md](docs/classification.md) | AMFI classification precedence & [classification.json](docs/classification.json) |
| [docs/ledger.md](docs/ledger.md), [docs/sips.md](docs/sips.md) & [docs/imports.md](docs/imports.md) | Average-cost ledger locks, SIP schedule math & Excel `.xlsx` batch imports |
| [docs/valuation.md](docs/valuation.md), [docs/rebalancing.md](docs/rebalancing.md), [docs/risk.md](docs/risk.md) & [docs/goals.md](docs/goals.md) | XIRR solver, drift rebalancing, 4-factor risk scoring & 12% goal projections |
| [docs/assistant.md](docs/assistant.md), [docs/rag.md](docs/rag.md) & [docs/evals.md](docs/evals.md) | Tool-calling assistant, hybrid FTS/`pgvector` RAG, `doc-inspect` & eval suite |
| [docs/insights.md](docs/insights.md) & [docs/alerts.md](docs/alerts.md) | SIP health, benchmark NAV replay, TER cost drag, Monte Carlo & alerts engine |

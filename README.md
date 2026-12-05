# FolioPilot

**FolioPilot** is a full-stack Indian Mutual Fund Portfolio Intelligence, Analytics, Grounded Document RAG, and Production-Ready Web Platform built for investor clarity. It tracks holdings deterministically through an append-only ledger, automates AMFI NAV ingestion and SIP execution, runs portfolio rebalancing, 4-factor risk scoring, goals, SIP/benchmark/TER/Monte Carlo insights, drift/SIP/goal alerts, and provides an AI assistant grounded over uploaded fund documents.

> **Disclaimer:** FolioPilot is for informational and educational purposes only. It is not registered financial, tax, or investment advice.

---

## Scope & Build Status

- **Implemented Phases**: **Phases 0–11 & 14** ([docs/ROADMAP.md](docs/ROADMAP.md), [docs/STATUS.md](docs/STATUS.md))
- **Explicitly Excluded / Skipped by Decision**:
  - **Phase 12** — CAS PDF Import
  - **Phase 13** — Capital Gains & Tax Reporting
  - **Fund Overlap Analysis** — left out of Phase 10
- **Engineering Contract**: [CONVENTIONS.md](CONVENTIONS.md)

---

## Architecture Overview

```mermaid
flowchart TD
    Browser["Browser / User"] --> Proxy["Caddy Reverse Proxy (Prod: :80/:443 single origin)"]
    Proxy -- "/*" --> Web["Next.js 15 App Router (apps/web :3000)"]
    Proxy -- "/api/*" --> API["FastAPI Backend (apps/api :8000, /api/v1)"]
    API -- "AsyncPG / SQLAlchemy 2.0" --> DB[("PostgreSQL 16 + pgvector + pg_trgm")]
    API -- "Rate Limit & Task Queue" --> Redis[("Redis 7 Broker & Cache")]
    Beat["Celery Beat (7 schedules)"] --> Redis
    Redis --> Worker["Celery Worker (12 tasks)"]
    Worker --> DB
    Worker -- "AMFI NAVAll.txt / mfapi.in" --> MarketFeeds["External Mutual Fund Feeds"]
```

### Core Platform Capabilities

| Domain | Capabilities & Guarantees |
| :--- | :--- |
| **Auth & Security** | Memory-only 15m JWTs + `HttpOnly` rotating 7-day `fp_refresh` cookies (`Path=/api/v1/auth`, `SameSite=Lax`), `REFRESH_GRACE_SECONDS=10` multi-tab grace window, token family reuse revocation, Origin CSRF checks, structured log redaction |
| **Mutual Fund Master & NAV** | Daily AMFI `NAVAll.txt` ingestion & `mfapi.in` historical backfill under Redis distributed locks, sanity floor checks, canonical `5` asset classes (`equity`, `debt`, `hybrid`, `gold`, `other`) & `47` sub-categories ([docs/classification.json](docs/classification.json)) |
| **Portfolio Ledger & SIPs** | Append-only buy/sell ledger with weighted average cost, `FOR UPDATE` portfolio row locks preventing negative-unit overdrafts, monthly SIP schedules (`day_of_month` 1..28), step-up math, pauses/same-day pause cancel, managed-transaction ledger protection, and idempotent installment execution |
| **Excel Imports** | Template `.xlsx` download (`GET /api/v1/imports/template`), in-memory openpyxl validation (`<= 2 MB`, `<= 5,000` rows), duplicate detection, skip-invalid commits, and batch undo |
| **Valuation & XIRR** | Deterministic portfolio/fund valuation, unrealized & realized gains, closed-form/Brent XIRR (`> 30` days), historical value-series charts (`1M`/`6M`/`1Y`/`3Y`/`5Y`/`MAX`), and explicit `"as of"` timestamps |
| **Rebalancing, Risk & Goals** | Class drift scoring (`drift = sum(|drift|) / 2`), ₹500 / 1.00% trade filters, saved run history, 4-factor risk score (`Equity 40 + Small-Cap 25 + Concentration 20 + Volatility 15`), and 12% nominal annuity-due goal projections |
| **AI Assistant & Doc RAG** | Read-only `ToolRegistry` over deterministic engines, SSE streaming, numeric grounding check, structured natural-language goal parsing, PDF ingestion with table/prose chunking, FTS + `pgvector` hybrid retrieval, explicit refusal thresholds, offline `make doc-inspect` CLI, and `python -m app.evals ci` regression suite |
| **Insights & Alerts** | SIP health & adherence streaks, cashflow-matched benchmark NAV replay, user-entered TER compounding cost drag, Monte Carlo goal probability, drift/SIP/goal alert rules with hysteresis & cooldown, daily-capped email delivery, and HMAC-signed SSRF-guarded webhooks |
| **Production Readiness (Phase 14)** | Multi-stage non-root `api` and standalone `web` Docker images with `HEALTHCHECK`, Caddy reverse proxy (`deploy/caddy/Caddyfile`), `docker-compose.prod.yml` / `docker-compose.prod-local.yml`, `python -m app.cli check-config`, and `scripts/backup.sh` / `scripts/restore.sh` |

---

## Routes, API & Background Jobs

- **Frontend Pages (`12` App Router pages under `apps/web/src/app`)**:
  - `/` (`page.tsx`), `/login`, `/register`
  - Authenticated: `/dashboard`, `/portfolios`, `/portfolios/[id]`, `/funds`, `/funds/[schemeCode]`, `/risk`, `/goals`, `/documents`, `/assistant`, `/alerts`
- **Backend API (`16` domain router modules under `/api/v1`)**:
  `health`, `auth`, `users`, `funds`, `nav`, `portfolios`, `sips`, `imports`, `valuation`, `rebalance`, `risk`, `goals`, `assistant`, `documents`, `insights`, `alerts`
- **Database Schema (`12` Alembic migrations)**: `0001_initial_extensions` through `0012_alerts_tables`.
- **Celery Tasks (`12` tasks, `7` periodic Beat schedules)**:
  `ping`, `purge_expired_refresh_tokens`, `sync_amfi_nav`, `backfill_nav_history`, `execute_due_sip_installments`, `execute_pending_for_fund`, `purge_expired_import_previews`, `process_document`, `embed_document`, `purge_stale_document_uploads`, `evaluate_alerts`, `deliver_notification_delivery`.

---

## Getting Started (Local Development)

### 1. Prerequisites
- Docker Desktop / Docker Engine with Compose
- Python 3.12 (`uv`) and Node.js 20+ for host-side checks
- Windows Playwright cache configured on `D:\caches\playwright` (`PLAYWRIGHT_BROWSERS_PATH=D:\caches\playwright`) so `C:` is never filled by browser downloads

### 2. Environment Templates
Copy the checked-in templates without committing secret values:
- Root stack environment: `.env.example` (see `.env.prod.example` for production server configuration with Caddy and secrets generation commands)
- Frontend build-time API URL: `apps/web/.env.example` (`NEXT_PUBLIC_API_URL`)

### 3. Boot Dev Stack & Run Migrations
```powershell
make up
make migrate
make smoke
```
- Web UI: `http://localhost:3000`
- FastAPI & Swagger UI (`ENVIRONMENT=development`): `http://localhost:8000` / `http://localhost:8000/docs`

---

## Makefile Command Reference

| Command | Purpose |
|---|---|
| `make up` / `make down` / `make logs` | Start, stop (preserving volumes), or tail logs for dev containers |
| `make migrate` / `make makemigration m="name"` | Apply Alembic migrations or autogenerate a revision |
| `make test` / `make test-api` / `make test-web` | Run backend pytest and frontend Vitest suites |
| `make lint` / `make format` / `make typecheck` | Run Ruff + ESLint, formatting, and `mypy --strict` + `tsc --noEmit` |
| `make contract` | Regenerate OpenAPI contract fixtures & run frontend Zod contract tests |
| `make e2e` | Run Playwright browser tests against `http://localhost:3000` |
| `make smoke` | Run local stack readiness and health checks (`scripts/smoke.ps1`) |
| `make sync-nav` / `make backfill-nav CODE=<code>` / `make reclassify` | Manually trigger AMFI sync, scheme NAV backfill, or fund classification |
| `make rebuild-web` / `make rebuild-python` | Rebuild containers and refresh anonymous dependency volumes |
| `make run-sips` / `make import-fixtures` / `make doc-fixtures` / `make seed-demo-docs` | Trigger SIP catch-up or regenerate deterministic Excel/PDF fixtures |
| `make embed-pending` / `make reembed` | Embed chunks missing vectors or re-embed all ready documents |
| `make doc-inspect FILE=<path>` | Inspect local PDF extraction & chunking offline (`apps/api/evals/local-docs/`) |
| `make eval-seed` / `eval-retrieval` / `eval-tools` / `eval-selftest` / `eval-calibrate` / `eval-ci` | Deterministic RAG, tool, self-test, threshold calibration, and CI eval gates |
| `make eval-agent` / `eval-judge-calibration` / `eval-compare A=... B=...` | Live LLM evals (`openai_compat`), judge calibration, and scorecard comparison |
| `make prod-check` | Validate production settings rules via `python -m app.cli check-config` |
| `make prod-test` | Build & test throwaway local production Compose stack (`-p foliopilot-prodtest`) |
| `make backup-restore-test` | Verify PostgreSQL backup + clean-DB restore row parity in `foliopilot-prodtest` |
| `make final-check` | Run the full end-to-end verification suite (`scripts/final-check.ps1`) |

---

## Testing Isolation & Safety Rules

- **Database & Redis Isolation**: Integration tests refuse to run unless pointed to a PostgreSQL database ending in `_test` (`foliopilot_test`) and Redis DB index `1`. Evaluations use the isolated `foliopilot_eval` database.
- **Volume Protection**: Never run `docker compose down -v`, `docker volume prune`, or `docker image prune -a` against the dev project; `-v` teardown is restricted exclusively to the throwaway `foliopilot-prodtest` project.
- **Topic Documentation**:
  - [docs/classification.md](docs/classification.md) — AMFI classification rules & canonical taxonomy
  - [docs/sips.md](docs/sips.md) — SIP schedule, pause, step-up & installment math
  - [docs/imports.md](docs/imports.md) — Excel import pipeline & batch undo
  - [docs/valuation.md](docs/valuation.md) — Average cost, XIRR & time series
  - [docs/rebalancing.md](docs/rebalancing.md) — Asset class drift & suggestions
  - [docs/risk.md](docs/risk.md) — 4-factor portfolio risk model
  - [docs/goals.md](docs/goals.md) — 12% projection & linked valuation rules
  - [docs/assistant.md](docs/assistant.md) — AI assistant loop, read-only tools & grounding
  - [docs/rag.md](docs/rag.md) — Document ingestion, hybrid search, citations & `doc-inspect`
  - [docs/evals.md](docs/evals.md) — Deterministic & live evaluation harness
  - [docs/insights.md](docs/insights.md) — SIP health, benchmark replay, cost drag & Monte Carlo
  - [docs/alerts.md](docs/alerts.md) — Alert rules, hysteresis, email & SSRF-guarded webhooks
  - [docs/deploy.md](docs/deploy.md) — Production Compose, Caddy TLS proxy, secrets & backups

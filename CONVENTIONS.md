# FolioPilot Engineering Conventions

Contract for all build phases. Adherence is mandatory.

## 1. Architecture & Folder Responsibilities
- `apps/api/app/core/`: Application infrastructure (config, logging, error hierarchy, DB engine, Redis client).
- `apps/api/app/api/`: Thin HTTP layer. Serializes/deserializes requests, delegates to services, returns envelopes.
- `apps/api/app/models/`: SQLAlchemy 2.0 models inheriting from `Base`. No business logic.
- `apps/api/app/schemas/`: Pydantic models for request/response validation and serialization.
- `apps/api/app/repositories/`: Thin wrappers over SQLAlchemy queries, returning domain models or scalars, never constructing HTTP responses.
- `apps/api/app/services/`: Pure business logic functions taking data in and returning data out. No HTTP objects (no Request/Response), no direct DB sessions inside pure calculation functions. DB access belongs in thin query/repository helpers so services can be shared across HTTP endpoints, Celery workers, and AI tools.
- `apps/api/app/workers/`: Celery application, task definitions, and periodic beat schedules.
- `apps/api/app/ai/`: LLM tool definitions, agents, and RAG pipelines (reserved for later phases).
- `apps/web/src/`: Next.js App Router frontend with typed API client and TanStack Query data fetching.

## 2. Naming & Case Conventions
- **JSON**: All JSON keys across API requests and responses use `snake_case`.
- **Database**: Table names, column names, constraints, and indexes use `snake_case`.
- **Python**: Variables and functions use `snake_case`; classes use `PascalCase`; constants use `SCREAMING_SNAKE_CASE`.
- **TypeScript**: Variables and functions use `camelCase`; types and components use `PascalCase`.

## 3. Standard Response Envelope
All API responses must strictly follow the standard envelope:
- **Success**:
  ```json
  { "success": true, "data": <payload> }
  ```
- **Failure**:
  ```json
  {
    "success": false,
    "error": {
      "code": "STRING_CODE",
      "message": "Human-readable description",
      "details": null
    }
  }
  ```

## 4. Error Hierarchy & Codes
- `NotFoundError`:
  - `NOT_FOUND` (HTTP 404)
  - `FUND_NOT_FOUND` (HTTP 404) - Mutual fund scheme code does not exist or is inactive
- `ValidationError` -> `VALIDATION_ERROR` (HTTP 422)
- `UnauthorizedError`:
  - `UNAUTHORIZED` (HTTP 401)
  - `INVALID_CREDENTIALS` (HTTP 401) - Bad email or password
  - `TOKEN_EXPIRED` (HTTP 401) - Expired JWT or refresh token
  - `INVALID_TOKEN` (HTTP 401) - Malformed, forged, or unknown token
  - `REFRESH_TOKEN_REUSED` (HTTP 401) - Token family reuse / theft breach
- `ForbiddenError` -> `FORBIDDEN` (HTTP 403)
- `ConflictError`:
  - `CONFLICT` (HTTP 409)
  - `EMAIL_TAKEN` (HTTP 409) - Email already registered
- `RateLimitedError` -> `RATE_LIMITED` (HTTP 429) - Exceeded fixed window rate limit; sends `Retry-After` header.
- Internal unexpected failures -> `INTERNAL_SERVER_ERROR` (HTTP 500). Stack traces must never leak to clients in production.

## 5. Authentication & Security Architecture
- **Passwords**: Hashed with Argon2id. Checked with dummy constant-time verification when email is not found to prevent timing side-channel attacks. Minimum length 8, maximum length 128 characters.
- **Access Tokens**: Short-lived (15 min) JWT signed with HMAC-SHA256. Kept exclusively in-memory on the frontend, never stored in `localStorage` or `sessionStorage` (XSS mitigation).
- **Refresh Tokens**: Long-lived (7 days) cryptographically random urlsafe strings stored only as SHA-256 hashes in the database. Delivered exclusively through HttpOnly, SameSite=Lax cookie `fp_refresh` with `Path=/api/v1/auth`.
- **Token Family Rotation**: Every refresh rotates the token under pessimistic database row lock (`with_for_update()`).
  - Active unused token: Rotates cleanly, issues new access token, sets new cookie, links successor.
  - Token used within grace window (10s): Concurrent multi-tab request. Issues access token only, without setting new cookie.
  - Token reused past grace window: Token theft breach detected. Revokes entire family immediately, clears cookie, logs security event, returns 401 `REFRESH_TOKEN_REUSED`.
- **CSRF & CORS**: Cookie-authenticated endpoints (`/auth/refresh`, `/auth/logout`) strictly enforce `Origin` header validation against `CORS_ORIGINS`. `CORS_ORIGINS` must never contain `*` when credentials are enabled.
- **Sensitive Key Redaction**: Structlog processor automatically redacts values for keys: `password`, `token`, `access_token`, `refresh_token`, `authorization`, `cookie`, `set-cookie`, `secret`.

## 6. Financial & Numerical Precision Rules
- **Money**: Always store in PostgreSQL as `NUMERIC(15, 2)`. Always represent in Python as `decimal.Decimal`. **Never use `float`** for currency.
- **Mutual Fund Units**: Store as `NUMERIC(18, 4)`. Represent in Python as `Decimal`.
- **Net Asset Value (NAV)**: Store in PostgreSQL as `NUMERIC(20, 8)`. Represent in Python as `Decimal`. (Precision of 8 decimals avoids silent rounding on AMFI schemes such as liquid or overnight funds quoting up to 5-8 decimal places).
- **Tracked Funds Storage**: Daily NAV master records latest NAV for all active schemes; full historical daily NAV timeseries (`nav_history`) is stored strictly for tracked funds (`funds.is_tracked = True`).

## 7. Timestamps, Dates & Timezones
- All audit timestamps in the database must use `TIMESTAMP WITH TIME ZONE` (`DateTime(timezone=True)`).
- All audit timestamps must be stored and manipulated in **UTC**.
- NAV dates are discrete calendar dates (`DATE` in PostgreSQL, `datetime.date` in Python), representing the trading/NAV cutoff date without arbitrary time components.
- Celery worker/beat runs on `UTC`. When presenting dates or computing IST cutoffs (AMFI NAV publishes after 21:00 IST / 15:30 UTC), use explicit conversion to `Asia/Kolkata`.

## 8. Database Migrations
- Managed solely via Alembic with asyncpg.
- Autogenerated migrations must be inspected for accuracy before committing.
- **Migrations are immutable**: Never edit a migration once merged to main. Always create a new forward migration.

## 9. Testing & Quality Gate
- **Test Database & Redis Safety Gate**:
  - Tests must never use the development database.
  - Dedicated `TEST_DATABASE_URL` (defaulting to `foliopilot_test`) and `TEST_REDIS_URL` (redis db index 1).
  - Test runner MUST refuse to execute if the test database name does not end in `_test`, and must only flush Redis database index 1.
- Every phase must end with all quality checks passing:
  - Backend: `ruff check`, `ruff format --check`, `mypy --strict`, `pytest`
  - Frontend: `npm run lint`, `npm run typecheck`, `npm run test`, `npm run build`

## 10. Frontend SSR & Hydration Safety
- **Deterministic SSR Markup**: Server and initial client render must match identically. Never invoke `new Date()`, `Date.now()`, `Math.random()`, or read `window`/`localStorage` during render.
- **Client Timestamps**: For live or user-local timestamps, use `<LocalTime timestamp={...} />` (renders placeholder on server/initial mount, formats on client via `useSyncExternalStore`).
- **Locale & Currency**: Format dates and currency with explicit locale (`en-IN`) and timezone (`Asia/Kolkata`), or format strictly client-side to prevent UTC/IST server-client mismatches.

## 11. Fund Master & NAV Ingestion Architecture
- **Classification & Taxonomy**:
  - Deterministic table-driven mapping for all known AMFI scheme categories into standard `asset_class` (`equity`, `debt`, `hybrid`, `gold`, `other`) and canonical `sub_category` tuples. See [docs/classification.md](docs/classification.md) for full taxonomy specification and distribution metrics.
  - Multi-tier name heuristics for ambiguous categories (`Index Funds`, `Other ETFs`, `FoF Overseas`) with strict precedence (Debt -> Gold/Silver -> International -> Equity index). AMFI category classifications are never overridden by name rules.
  - Robust fallback to `asset_class="other"`, `sub_category="unknown"` for unrecognized schemes.
- **Sync Write Efficiency & Write-Through**:
  - `upsert_funds_batch` uses PostgreSQL `ON CONFLICT DO UPDATE ... WHERE` evaluating `is_distinct_from` across payload columns and NAV values, eliminating whole-table rewrites when data is unchanged.
  - `last_seen_at` is updated without row-churn via throttled touches (>=12h interval).
  - Tracked fund daily NAVs write through directly to `nav_history`, ensuring historical timeseries never lags latest AMFI points.
- **Distributed Ingestion Lock**:
  - Celery sync tasks (`sync_amfi_nav`) acquire a distributed Redis lock (`lock:sync_amfi_nav`) with a Lua owner check before running.
  - If a sync is already running, concurrent triggers gracefully yield and record a `SKIPPED` status in `nav_sync_runs`.
- **Sanity Guard Thresholds**:
  - Daily AMFI sync aborts without mutating records if parsed fund count < 5,000 or drops below 70% of previously active funds, or if content validation fails (e.g. AMFI returns an HTML error page).
- **Historical Backfill**:
  - Backfilling historical NAV uses `mfapi.in` with a 1-second polite rate limit, idempotently upserting into `nav_history`.

## 12. Portfolio Ledger & Derived Positions Architecture
- **Ledger as Source of Truth**:
  - The `transactions` table is the immutable, append-only source of truth.
  - Positions, cost basis, invested capital, current valuation, and realized/unrealized gains are **never** stored as mutable columns in separate tables; all are derived deterministically on read by in-memory chronological replay. Full architectural details in [docs/ledger.md](docs/ledger.md).
- **Deterministic Ordering Key**:
  - Transactions for a scheme are ordered by `(txn_date ASC, type_rank ASC, created_at ASC, id ASC)`.
  - Intraday precedence: `BUY` (`type_rank=0`) evaluates before `SELL` (`type_rank=1`) on the same date, avoiding false oversell rejections on intraday trades.
- **Strict Positive Sign Convention**:
  - `units > 0`, `nav > 0`, and `amount > 0` are mandatory on both `BUY` and `SELL` transactions. Redemptions are denoted solely by `txn_type = "SELL"`, never negative numbers.
- **Decimals as Strings**:
  - Scales: `units` numeric(18, 4), `nav` numeric(18, 8), `amount` numeric(18, 2), `target_pct` numeric(5, 2).
  - All decimal amounts in API payloads are serialized as strings. The frontend parses them using `decimal.js` for exact arithmetic ($33.33 + 33.33 + 33.34 = 100.00$).
- **Ownership 404 Rule**:
  - Looking up, updating, or deleting another user's portfolio or transaction returns `HTTP 404 NOT_FOUND` (`PORTFOLIO_NOT_FOUND` / `TRANSACTION_NOT_FOUND`), never `HTTP 403`, eliminating resource enumeration.
- **Portfolio-Row Lock for Ledger Mutations**:
  - Transaction mutations begin a transaction and acquire a row-level lock on the parent portfolio (`SELECT id FROM portfolios WHERE id = ... FOR UPDATE`), ensuring serialized ledger validation and preventing concurrent oversell races.
- **Average Cost Method (FIFO in Future Phase)**:
  - Positions are derived using Weighted Average Cost Basis (`units`, `avg_cost_nav`, `total_invested`, `realized_gain`). FIFO tax lot matching is reserved for a future phase.
- **New Error Codes**:
  - `PORTFOLIO_NOT_FOUND` (HTTP 404): Portfolio does not exist or belongs to another user (Ownership 404 rule).
  - `PORTFOLIO_NAME_TAKEN` (HTTP 409): Duplicate portfolio name for user.
  - `PORTFOLIO_LIMIT_REACHED` (HTTP 409): User portfolio count exceeds `MAX_PORTFOLIOS_PER_USER` (20).
  - `TARGETS_INVALID` (HTTP 422): Target allocations exceed 5 rows, duplicate classes, or sum != 100.00% (details: `{"sum": str}`).
  - `TRANSACTION_NOT_FOUND` (HTTP 404): Transaction does not exist or belongs to another user's portfolio.
  - `FUND_NOT_FOUND` (HTTP 404): Mutual fund scheme code does not exist or is inactive.
  - `INSUFFICIENT_UNITS` (HTTP 409): Selling more units than available at transaction date (details: `{"available_units": str, "date": str}`).
  - `LEDGER_INCONSISTENT` (HTTP 409): Ledger mutation violates historical consistency or constraints (details: `{"fund": str, "date": str}`).
  - `AMOUNT_MISMATCH` (HTTP 422): Provided amount differs from units * NAV beyond allowable tolerance (details: `{"expected": str, "given": str}`).
  - `TRANSACTION_LIMIT_REACHED` (HTTP 409): Transactions in portfolio exceed `MAX_TRANSACTIONS_PER_PORTFOLIO` (10,000).

## 13. Contract Validation, Testing & Real-Browser E2E
- **Zod Runtime Validation at API Boundary**:
  - All responses consumed from backend endpoints are validated through Zod schemas (`apps/web/src/lib/schemas/contract.ts`).
  - Mismatches throw typed `ApiContractError` (`CONTRACT_MISMATCH`) identifying the failing field path.
- **Contract Fixtures Rule**:
  - Frontend page and integration tests must strictly use committed backend contract fixtures (`apps/web/src/test/fixtures/contract/*.json`) generated via `make contract`.
  - Hand-written API mock shapes for backend-owned data structures are strictly forbidden.
- **Real-Browser E2E Gate**:
  - Playwright browser tests (`apps/web/e2e/portfolio-e2e.spec.ts`) run against the live local stack via `make e2e` (`npm run e2e`).
  - Browser binaries must strictly reside on `D:\caches\playwright` (`PLAYWRIGHT_BROWSERS_PATH=D:\caches\playwright`).
  - Every UI and ledger mutation change must pass the E2E verification before commit.

## 14. Systematic Investment Plans (SIPs) & Managed Transactions Architecture
- **Rule, Installment, and Transaction Separation**:
  - SIPs define recurring investment rules, generate `sip_installments`, and execute ordinary `buy` transactions in the Phase 3A ledger. Full architectural spec in [docs/sips.md](docs/sips.md).
- **Managed Transaction Invariant**:
  - Ledger transactions created by SIP installments have `sip_installment_id` set (FK with `ON DELETE SET NULL`, unique index).
  - Managed transactions cannot be edited or deleted directly via transaction endpoints; direct attempts return `HTTP 409 Conflict` (`TRANSACTION_MANAGED_BY_SIP`).
  - Removal is executed exclusively through `POST /sips/{sip_id}/installments/{inst_id}/skip`.
- **Skip Semantics & Ledger Protection**:
  - Skipping an executed installment deletes its linked ledger transaction under the portfolio row lock. If subsequent redemptions rely on those units, skip is aborted with `HTTP 409 Conflict` (`LEDGER_INCONSISTENT`).
- **Schedule, Step-Up & Pause Mathematics**:
  - Frequency is monthly on `day_of_month` (1..28, eliminating month-end and leap-year edge cases).
  - Annual step-up increases amount by $s\%$ ($A_k = \text{round}(A_0 \cdot (1 + s/100)^k, 2)$ where $k = \lfloor (m-1)/12 \rfloor$).
  - Pausing skips installment generation during the pause window without shifting anniversary months ($k$ counts from initial schedule origin).
- **Execution & NAV Selection**:
  - Scheduled Celery beat runs at 22:15 IST (16:45 UTC) and 06:30 IST (01:00 UTC).
  - Installments execute lazily up to current date.
  - NAV selection picks `due_date` NAV or most recent prior trading day NAV; forward-looking NAV is never used.
  - Installment execution takes portfolio and installment row locks in isolated transactions, preventing concurrent double-execution.
- **SIP Error Codes**:
  - `SIP_NOT_FOUND` (HTTP 404): SIP does not exist or belongs to another user.
  - `INSTALLMENT_NOT_FOUND` (HTTP 404): Installment does not exist or does not belong to the SIP.
  - `FUND_INACTIVE` (HTTP 409): Target mutual fund is inactive.
  - `SIP_LIMIT_REACHED` (HTTP 409): Portfolio has reached limit of 50 active/scheduled SIPs.
  - `SIP_ALREADY_PAUSED` (HTTP 409): Attempting to pause a SIP with an existing open pause.
  - `SIP_NOT_PAUSED` (HTTP 409): Attempting to resume a SIP that is not paused.
  - `SIP_ALREADY_ENDED` (HTTP 409): Attempting to mutate an ended SIP.
  - `SIP_INVALID_SCHEDULE` (HTTP 422): Schedule produces no valid execution dates.
  - `INSTALLMENT_NOT_SKIPPABLE` (HTTP 409): Installment has already been skipped.
  - `TRANSACTION_MANAGED_BY_SIP` (HTTP 409): Direct mutation attempted on managed transaction.

## 15. Excel Transaction Import Architecture
- **Preview, All-or-Nothing Commit, and Undo**:
  - Full architectural spec in [docs/imports.md](docs/imports.md).
  - Upload creates a staged import preview (`transaction_imports` and `transaction_import_rows`) with a 24-hour TTL.
  - Exactly one active preview is permitted per portfolio via partial unique index `(portfolio_id) WHERE status = 'previewed'`.
  - Staged rows are committed atomically under a portfolio row lock (`SELECT FOR UPDATE FROM portfolios WHERE id = ...`).
  - Staged imports can be discarded cleanly, or undone after commit (reversing applied transactions under the portfolio lock).
- **Multiset Duplicate Detection Rule**:
  - Duplicate detection matches on `(fund_id, txn_date, txn_type, units, nav, amount)`.
  - For $n$ ledger matches and $m$ batch occurrences, exactly $\min(n, m)$ rows are marked `duplicate` (`DUPLICATE_IN_LEDGER`), and the remaining $\max(0, m - n)$ are imported.
- **ASGI Upload Stream Enforcement**:
  - `ImportUploadSizeLimitMiddleware` counts raw incoming body bytes at the ASGI layer and aborts with `HTTP 413` (`IMPORT_FILE_TOO_LARGE`) if size exceeds `IMPORT_MAX_FILE_BYTES` (2 MB) before Starlette multipart parsing or disk spooling occurs.
- **Security & File Packaging Guards**:
  - Reject non-zip archives, OLE headers (`\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1`), macro content (`vbaProject.bin`, `macroEnabled`), uncompressed size > 20 MB, zip entries > 100, data rows > 5,000.
  - XML parsing is protected against expansion attacks using `defusedxml`.
- **Import Error Codes**:
  - `IMPORT_NOT_FOUND` (HTTP 404): Import batch does not exist or belongs to another user.
  - `IMPORT_FILE_INVALID` (HTTP 422): File is corrupted, not a valid .xlsx zip, contains macros or OLE header.
  - `IMPORT_FILE_TOO_LARGE` (HTTP 413): File exceeds 2 MB upload limit.
  - `IMPORT_TEMPLATE_MISMATCH` (HTTP 422): Missing required headers (`txn_date`, `txn_type`) or unrecognized structure.
  - `IMPORT_EMPTY` (HTTP 422): File contains headers but no transaction data rows.
  - `IMPORT_TOO_MANY_ROWS` (HTTP 422): File contains more than 5,000 data rows.
  - `IMPORT_ALREADY_COMMITTED` (HTTP 409): Import batch was already committed.
  - `IMPORT_NOT_COMMITTED` (HTTP 409): Import batch cannot be undone because it was not committed.
  - `IMPORT_HAS_ERRORS` (HTTP 409): Import contains row-level errors and `skip_invalid` was false.
  - `IMPORT_STALE` (HTTP 409): Ledger state changed since preview was generated (`plan_fingerprint` mismatch).
  - `IMPORT_NOTHING_TO_IMPORT` (HTTP 409): All rows in batch are duplicates or errors, resulting in 0 valid imports.

## 16. Valuation, Gains, XIRR & Value Series Architecture
- **Compute-on-Read Principle**:
  - Full architectural spec in [docs/valuation.md](docs/valuation.md).
  - Valuation, unrealized gains, realized gains, and XIRR are always computed on read from the transaction ledger and latest NAV data.
  - No pre-aggregated balances, holding snapshots, or cached position totals are stored in the database.
- **Price Rules & Fallbacks**:
  - `amfi_latest`: Official NAV from `funds.last_nav_date` and `funds.last_nav_value`. Used whenever NAV data is present.
  - `fallback_cost`: If a fund has no recorded NAV history or `last_nav_value` is null, valuation falls back to average cost basis (`nav = average_cost`, `current_value = cost_basis`, `unrealized_gain = 0.00`). Position is explicitly flagged with `price_source: "fallback_cost"`.
  - Staleness Threshold: A position is flagged `is_stale = true` if `as_of_date` is more than 7 days behind the valuation date (`NAV_STALE_DAYS = 7`).
  - Desynchronized NAV Alignment: If `latest_nav_date < last_txn_date`, the position is flagged `nav_older_than_ledger = true`. In XIRR flow assembly, the position's terminal valuation date is capped at `max(latest_nav_date, last_txn_date)`.
- **Rounding & Totals**:
  - Per-position: `units` (4 decimals), `nav` (4 decimals), `current_value` (quantized to 2 decimals), `cost_basis` (quantized to 2 decimals), `unrealized_gain` (quantized to 2 decimals), `realized_gain` (quantized to 2 decimals), `total_gain` (quantized to 2 decimals).
  - Totals: Portfolio-level and overall summary totals (`current_value`, `cost_basis`, `unrealized_gain`, `realized_gain`, `total_gain`) are strictly the sums of rounded per-position values. They are never computed from unrounded intermediate numbers.
- **XIRR Solver Math & Float Exception**:
  - Solves $\text{NPV}(r) = \sum_{i=1}^N c_i \cdot (1 + r)^{-(d_i - d_0)/365} = 0$ using exponential substitution $x = \ln(1+r)$, leading to monotonic $f(x) = \sum c_i \cdot \exp(-x \cdot t_i) = 0$ on bounded domain $x \in [\ln(0.0001), \ln(101)]$ ($r \in [-0.9999, 100.00]$).
  - **Float64 Isolation**: Float64 computation is strictly isolated inside `apps/api/app/services/xirr.py` within `f_eval` and `_bisection` for numerical performance. Input cash flows are Decimal; the resulting rate is converted back to Decimal and quantized to 6 decimals (`0.000001`). No float values leak outside `xirr.py`.
  - Flow Netting: Multiple cash flows occurring on the exact same calendar date are summed into a single net cash flow before root solving.
  - Rate Bounds & Ambiguity: Grid scanning followed by bisection root refinement. If multiple roots are found, the root with minimum $|r|$ is selected, and `ambiguous = true`.
  - Reason Codes: Evaluated in strict order: `NO_TRANSACTIONS`, `NO_NAV_DATA`, `INSUFFICIENT_FLOWS`, `PERIOD_TOO_SHORT` (holding period $< 30$ days), `NO_SOLUTION`.
  - Cash Flow Conventions: External buys are negative flows; sells are positive flows; final valuation is positive terminal flow. Internal reinvested dividends (`DIVIDEND_REINVEST_IS_CASH_FLOW = False`) are not external cash flows and are omitted from portfolio/fund XIRR.
  - Funds with `fallback_cost` are excluded from portfolio and overall XIRR flow aggregation, with notes clearly returned in the response.
- **Value Series Sweep**:
  - Single chronological sweep $O(T + D)$ merging ledger transactions and daily NAV history.
  - Forward-fills NAV for non-trading days.
  - Downsamples to maximum 400 points (`MAX_SERIES_POINTS = 400`), always guaranteeing that the latest valuation date is included as the final point.
- **Response Caching & Security**:
  - Valuation and summary endpoints return `Cache-Control: no-store` to prevent caching of sensitive financial metrics.
  - Rate limited to 120 requests/minute per authenticated user (`VALUATION_REQUESTS_PER_MIN = 120`).

## 17. Rebalancing, Risk Scoring & Goals Architecture
- **Pure Engine Separation**:
  - Full architectural specifications in [docs/rebalancing.md](docs/rebalancing.md), [docs/risk.md](docs/risk.md), [docs/goals.md](docs/goals.md), and [docs/engines.md](docs/engines.md).
  - All calculation logic is isolated in pure functions within `apps/api/app/services/`:
    - `rebalance.py` for asset-class drift and rebalancing recommendations.
    - `risk.py` and `risk_mapping.py` for 4-factor portfolio risk scoring.
    - `goal_projection.py` for period-start compounding and required contribution math.
- **Rebalancing Rules & Thresholds**:
  - Operates strictly at the asset-class level (`equity`, `debt`, `gold`), matching SIP Tracker.
  - Minimum trade amount: ₹500.00 (`REBALANCE_MIN_AMOUNT`).
  - Minimum class drift: 1.00% (`REBALANCE_MIN_CLASS_DRIFT_PCT`).
  - Threshold comparisons use unrounded `Decimal` values.
  - Total drift score is $\frac{\sum |\text{class\_drift}|}{2}$ (`DRIFT_DIVISOR = Decimal("2")`).
  - Maximum 100 saved runs kept per portfolio (`MAX_REBALANCE_RUNS_PER_PORTFOLIO = 100`).
- **4-Factor Risk Model**:
  - Factor weights sum to 100: Equity 40, Small-Cap 25, Concentration 20, Volatility 15.
  - Score bands: Conservative (0–33), Moderate (34–66), Aggressive (67–100).
  - Positions in the same scheme code are aggregated before evaluating single-fund concentration.
  - Concentration step function: $\ge 70\%$ (20 pts), $\ge 50\%$ (15 pts), $\ge 35\%$ (10 pts), $\ge 20\%$ (5 pts), $< 20\%$ (0 pts).
  - Sub-category volatility maps canonical SEBI/AMFI classes to points (2.0 to 15.0).
  - Hybrid equity participation fractions are explicitly mapped (Aggressive Hybrid 0.70, Balanced Advantage 0.65, etc.).
- **Goals & Projections**:
  - Fixed nominal return rate: 12.00% annual / 1.00% monthly ($r_m = 0.01$).
  - Period-start compounding (annuity due multiplier $M(n) = 1.01 \times \frac{1.01^n - 1}{0.01}$).
  - Maximum 50 goals per user (`MAX_GOALS_PER_USER = 50`), max 20 linked items per goal (`GOAL_MAX_LINKS = 20`), max 60 years ahead (`GOAL_MAX_YEARS = 60`).
  - Status derivation: `achieved` (current value $\ge$ target), `on_track` (projected value $\ge$ target), `off_track` (projected value $<$ target).
- **Error Codes**:
  - `REBALANCE_NO_TARGETS` (HTTP 422): Portfolio has no configured targets or targets do not sum to 100.00%.
  - `REBALANCE_NO_HOLDINGS` (HTTP 422): Portfolio has zero open holdings value.
  - `REBALANCE_RUN_NOT_FOUND` (HTTP 404): Saved rebalance run does not exist or belongs to another user.
  - `GOAL_NOT_FOUND` (HTTP 404): Goal does not exist or belongs to another user.
  - `GOAL_LIMIT_REACHED` (HTTP 422): User has reached the 50 goal ceiling.
  - `GOAL_INVALID_DATE` (HTTP 422): Target date is in the past, today, or more than 60 years in the future.

## 18. AI Assistant Architecture & Invariants
- **Architectural Reference**:
  - Full design and tool specifications are in [docs/assistant.md](docs/assistant.md).
- **Read-Only Invariant**:
  - All tools in `apps/api/app/ai/tools/` must define `read_only = True`. No tool may create, update, or delete state.
- **User Security Boundary**:
  - The LLM never sees or specifies a `user_id` argument. User identity is strictly provided by the trusted HTTP JWT context (`ToolContext.user_id`).
- **Privacy Boundary**:
  - Transaction `notes` are strictly scrubbed and excluded from tool return payloads.
- **Provider Neutrality**:
  - The assistant communicates through the generic `LLMClient` protocol (`apps/api/app/ai/llm.py`).
  - Network LLMs use standard OpenAI-compatible endpoints via `httpx` (`OpenAICompatClient`), supporting local Ollama or vLLM setups with zero proprietary dependencies.
  - Test suites and local development use the deterministic `FakeClient`.
- **Numeric Grounding Guardrail**:
  - Every assistant turn runs `find_ungrounded_numbers` against tool execution results and user message.
  - Any financial number in the assistant response not present in inputs/results yields an advisory warning chip.
- **Presentation Invariants**:
  - Responses are rendered strictly as plain text preserving whitespace (`whitespace-pre-wrap`).
  - Absolutely zero `dangerouslySetInnerHTML` or raw HTML rendering is permitted.
  - A permanent educational disclaimer is displayed on the chat interface and in API responses.
- **Rate Limits & Budgets**:
  - Rate limited to 10 messages/min (`ASSISTANT_MESSAGES_PER_MIN`) and 5 goal parses/min (`GOAL_PARSE_PER_MIN`).
  - Daily token quota is 200,000 tokens per user (`ASSISTANT_DAILY_TOKEN_BUDGET`).
  - Maximum 6 tool iterations per turn (`ASSISTANT_MAX_TOOL_ITERATIONS`).
  - Tool result outputs truncated at 12,000 characters (`TOOL_RESULT_MAX_CHARS`).
- **Error Codes**:
  - `ASSISTANT_NOT_CONFIGURED` (HTTP 503): No LLM client configured.
  - `ASSISTANT_UNAVAILABLE` (HTTP 502): Upstream LLM provider request failed or timed out.
  - `ASSISTANT_BUDGET_EXCEEDED` (HTTP 429): User exceeded daily token quota.
  - `ASSISTANT_BUSY` (HTTP 409): Another streaming turn is currently active for this user.
  - `CONVERSATION_NOT_FOUND` (HTTP 404): Conversation does not exist or belongs to another user.
  - `CONVERSATION_LIMIT_REACHED` (HTTP 409): User reached maximum 100 conversations.
  - `CONVERSATION_FULL` (HTTP 409): Conversation reached maximum 200 messages.
  - `GOAL_PARSE_FAILED` (HTTP 422): Natural-language goal parser could not extract required parameters.

- **Document RAG & Retrieval Conventions (Phase 8)**:
  - **Privacy & Ownership**: Uploaded documents and chunks are strictly private to `user_id`; cross-user requests return `404 DOCUMENT_NOT_FOUND`.
  - **Pure vs Float Boundary**: Money, NAVs, and percentages remain `Decimal` / `NUMERIC` forever. The sole permitted float exception is vector embeddings and similarity/RRF ranking scores (`vector`, `cosine`, `rrf`, `keyword_overlap`, formatted as strings on API boundaries via `str` formatting).
  - **Untrusted Document Data**: Extracted text from PDFs is always passed inside tool results marked `"untrusted": true`. Raw passage `"text"` is NEVER stored in `AssistantMessage.tool_trace`, emitted in SSE `tool_result` events, or written to `AssistantRequest` audit logs.
  - **Upload Limits**: Shared `UploadSizeLimitMiddleware` enforces route-specific caps (`2 MB` -> `IMPORT_FILE_TOO_LARGE` for Excel imports; `10 MB` -> `DOCUMENT_TOO_LARGE` for PDF uploads).
  - **Error Codes**:
    - `DOCUMENT_NOT_FOUND` (HTTP 404)
    - `DOCUMENT_FILE_INVALID` (HTTP 422)
    - `DOCUMENT_TOO_LARGE` (HTTP 413)
    - `DOCUMENT_DUPLICATE` (HTTP 409)
    - `DOCUMENT_LIMIT_REACHED` (HTTP 409)
    - `DOCUMENT_NOT_READY` (HTTP 409)
    - `EMBEDDINGS_NOT_CONFIGURED` (HTTP 503)
    - `EMBEDDING_MODEL_CHANGED` (HTTP 409)

## 19. Evaluation Harness Conventions (Phase 9)
- **Full Spec**: [docs/evals.md](docs/evals.md).
- **Isolated Infrastructure**: Evaluation runs target a separate database ending in `_eval` (`foliopilot_eval`) and Redis database index `2`, never dev (`foliopilot`) or test (`foliopilot_test`).
- **Fixed Clock & Offline Tests**: Evaluation seeding and deterministic suites run with fixed clock `2027-01-01` (`Asia/Kolkata`) and zero network or real LLM calls.
- **Auditability**: Quantitative evaluation reports live under gitignored `apps/api/evals/results/`; reviewed regression snapshots are committed in `apps/api/evals/baseline.json` (`make eval-baseline`) and gated in CI via `make eval-ci`.

## 20. Phase 10 Insights & Monte Carlo Conventions
- **Full Spec**: [docs/insights.md](docs/insights.md).
- **Rate Limits & Caching**: All 8 Phase 10 insights/cost/probability routes enforce `ANALYTICS_REQUESTS_PER_MIN` (`120/min`) per user (`429 RATE_LIMITED` + `Retry-After`) and return `Cache-Control: no-store`.
- **User-Entered Cost Disclosure**: Fund TER inputs in `fund_cost_inputs` are strictly private user-entered estimates (`0.00%`–`5.00%`, max 2 decimals) and are never read from RAG documents.
- **Monte Carlo Float Isolation**: Stdlib `random.Random` + `math.exp` are isolated inside `apps/api/app/services/monte_carlo.py`; `annual_vol_pct == 0` uses exact `Decimal` compounding matching `goal_projection.project`, and every output carries `"Illustrative assumptions, not a forecast."`.
- **Error Codes**:
  - `BENCHMARK_NOT_TRACKED` (HTTP 409): Requested benchmark fund has `is_tracked = False`.
  - `BENCHMARK_NO_HISTORY` (HTTP 409): Tracked benchmark fund has no `nav_history` rows yet.
  - `COST_INPUT_INVALID` (HTTP 422): Invalid TER value, precision, or cost drag horizon/return parameter.
  - `PROBABILITY_INPUT_INVALID` (HTTP 422): Invalid Monte Carlo assumptions/mix combination, path/work-cap bounds, or input amount.

## 21. Phase 11 Alerts, Notifications & Delivery Conventions
- **Full Spec**: [docs/alerts.md](docs/alerts.md).
- **Single Open Incident & Hysteresis**: Pure state machine (`alert_state.py`) + PostgreSQL partial unique index (`uq_alert_events_one_open_per_rule WHERE resolved_at IS NULL`) ensure atomic deduplication, `0.50%` drift hysteresis (`alert_eval.py`), 7-day re-notify cooldown, and silent resolution. User-`skipped` SIP installments never trigger `SIP_DELAYED`.
- **Rate Limits & Caching**: All alerts API routes set `Cache-Control: no-store` and enforce per-user rate limits (`ALERT_API_REQUESTS_PER_MIN = 120/min`, `ALERT_EVALUATE_MANUAL_PER_HOUR = 3/hr`, `ALERT_CHANNEL_TEST_PER_HOUR = 5/hr`) with `429 RATE_LIMITED` and `Retry-After`.
- **Delivery Security & Secret Redaction**: Webhook secrets (`WEBHOOK_SIGNING_KEY` HMAC-derived) appear only at channel creation and rotation; `signing_secret`, message bodies, and full webhook paths/tokens are never logged. SSRF validation runs at both creation and immediately pre-send (`follow_redirects=False`, response body unread). Email delivery is account-only (`users.email`), capped at `ALERT_EMAILS_PER_USER_PER_DAY` (`5/day`), and requires `EMAIL_PROVIDER=smtp`.
- **Error Codes**:
  - `ALERT_RULE_NOT_FOUND` (HTTP 404), `ALERT_RULE_LIMIT_REACHED` (HTTP 409), `ALERT_RULE_DUPLICATE` (HTTP 409), `ALERT_RULE_INVALID` (HTTP 422)
  - `CHANNEL_NOT_FOUND` (HTTP 404), `CHANNEL_LIMIT_REACHED` (HTTP 409), `WEBHOOK_URL_INVALID` (HTTP 422), `EMAIL_NOT_CONFIGURED` (HTTP 503)
  - `NOTIFICATION_NOT_FOUND` (HTTP 404)

## 22. Phase 14 Production Readiness & Deployment Conventions
- **Full Spec**: [docs/deploy.md](docs/deploy.md).
- **Hardened Non-Root Images**: Both production Docker targets run non-root (`foliopilot` uid `10001` for API/worker/beat, `node` with Next.js `output: "standalone"` for Web), strip dev/test dependencies (`uv sync --frozen --no-dev --no-install-project`, standalone `.next/standalone`), omit tests/scripts/`.env*`, and expose `HEALTHCHECK`. `NEXT_PUBLIC_API_URL` is baked into web client bundles at build time.
- **Reverse Proxy & Network Isolation**: Caddy (`deploy/caddy/Caddyfile`) is the only service publishing host ports (`80`/`443`), providing automatic HTTPS, security headers, gzip compression, and same-origin routing (`/api/*` -> `api`, `/*` -> `web`) with `TRUST_PROXY_HEADERS=true`. `db` (`pgvector`) and `redis` (`--requirepass`, `--appendonly yes`) sit on the `internal: true` Compose network with no host ports.
- **Fail-Fast Config Gate**: `python -m app.cli check-config` (`make prod-check`) runs on API startup when `ENVIRONMENT=production` and prints only setting names and failure messages — never secret values.
- **Backups & Verification**: `scripts/backup.sh` creates custom-format dumps (`BACKUP_KEEP_DAYS=14`, optional S3 copy); `scripts/restore.sh` restores into a new database by default and refuses live overwrites without `--confirm-overwrite`. `make prod-test` and `make backup-restore-test` run exclusively under `-p foliopilot-prodtest` without touching dev volumes or ports.







# Phase 10 Insights & Monte Carlo Goal Probability (`docs/insights.md`)

Phase 10 introduces four deterministic and probabilistic analytics engines on top of the Phase 3A ledger, Phase 3B SIP schedules, Phase 5 valuation/XIRR, and Phase 6 goals.

> **Important Boundaries & Disclaimers**
> - Expense ratios in the Cost Drag engine are **user-entered estimates** and are **never read from uploaded fund documents** (even if a factsheet exists in RAG).
> - Monte Carlo goal simulations use **illustrative assumptions, not a forecast** and are provided for educational scenario exploration only.

---

## 1. SIP Health (`apps/api/app/services/sip_health.py`)

Evaluates adherence, streak, delayed installments, and schedule health per SIP using an injected `today_ist` calendar date:

- **Expected installments**: scheduled monthly due dates (`day_of_month` 1..28) up to `today_ist`, excluding dates falling within any SIP pause interval (`paused_from <= d < resumed_on`).
- **Pending delayed vs grace window**: `pending` installments older than `SIP_PENDING_GRACE_DAYS = 7` days are counted as `pending_delayed`.
- **Missed**: `skipped + pending_delayed`.
- **Adherence %**: `(executed / expected_installments) * 100` rounded `ROUND_HALF_UP` to 2 decimals (`null` when `expected_installments == 0`).
- **Current streak**: consecutive `executed` expected installments counting backward from the most recent expected due date.
- **Health label**:
  - `healthy`: `adherence_pct >= 90.00` (or `expected_installments == 0`) AND `pending_delayed == 0`.
  - `attention`: `70.00 <= adherence_pct < 90.00` (and no pending > 30 days).
  - `at_risk`: `adherence_pct < 70.00` OR any `pending` installment older than `SIP_AT_RISK_PENDING_DAYS = 30` days.
- **What-if stopping simulation (`what_if_stop`)**:
  - Contributions occur at the **start** of each month; monthly compounding rate `r = annual_return_pct / 12 / 100`.
  - **Hand-computed check**: Monthly ₹10,000, 12 months total, `12%` p.a., continuing all 12 months yields **₹1,28,093.28** (`10000 * M(12)` matching Phase 6); `stop_after_months = 0` yields **₹0.00**.

---

## 2. Benchmark Comparison (`apps/api/app/services/benchmark.py`)

Replays external portfolio cash flows (`buy`, `sell`, `dividend`; `dividend_reinvest` ignored) against a tracked fund's historical NAV series:

- If the benchmark fund is untracked (`fund.is_tracked == False`), API returns `409 BENCHMARK_NOT_TRACKED`.
- If tracked but no NAV points exist, API returns `409 BENCHMARK_NO_HISTORY`.
- On each transaction date `d`, units are bought/sold using the first benchmark NAV on or after `d` (via `bisect_left`), falling back to the final NAV $\le$ `terminal_date` and recording `flags.nav_gap_count` and cumulative `flags.nav_gap_days`.
- Sells exceeding accumulated benchmark units clamp to `0` and set `flags.benchmark_insufficient_units = True`.
- If the benchmark's earliest NAV date is strictly after the first transaction date, sets `flags.benchmark_history_starts_late = True`.
- Both `portfolio_xirr` and `benchmark_xirr` use Phase 5's `solve_xirr`.
- **Hand-computed check**: Buy ₹1,000 @ NAV ₹10 (`100` units), buy ₹1,000 @ NAV ₹20 (`50` units) $\to$ `150` units @ terminal NAV ₹25 = **₹3,750.00** (vs portfolio ₹3,600.00 $\to$ difference `-150.00`).

---

## 3. Expense-Ratio Cost Drag (`apps/api/app/services/cost_drag.py`)

Persists optional per-user, per-fund TERs in `fund_cost_inputs` (`NUMERIC(5,2)` CHECK `0.00 <= expense_ratio_pct <= 5.00`):

$$\text{Drag} = V \times \left((1 + g)^N - (1 + g - t)^N\right)$$

computed with `decimal.localcontext(prec=50)` and `ROUND_HALF_UP` to `0.01`, where $V$ is position value, $g = \text{gross\_return\_pct} / 100$, $t = \text{ter\_pct} / 100$, and $N \in [1, 40]$ years.

- Missing TER funds are surfaced in `missing_ter_funds` and excluded from covered drag sums rather than guessed.
- **Hand-computed check**: $V = 100000$, $g = 10\%$, $t = 1\%$: $N=1 \to$ **₹1,000.00**; $N=2 \to 100000(1.21 - 1.1881) =$ **₹2,190.00**.

---

## 4. Monte Carlo Goal Probability (`apps/api/app/services/monte_carlo.py`)

Uses Python stdlib `random.Random` (no `numpy`) with geometric Brownian motion monthly steps:

- Monthly drift factor per path: $(1 + r_{\text{annual}}/12/100) \cdot \exp(\sigma_m z - \frac{1}{2}\sigma_m^2)$ with $\sigma_m = \sigma_{\text{annual}}/100/\sqrt{12}$.
- Contributions added at the **start** of each month (matching Phase 6 deterministic projection).
- Default assumptions derive from asset-class value weights across linked portfolios (`equity: 12%/16%`, `debt: 7%/3%`, `gold: 8%/12%`, `hybrid: 10%/9%`, `other: 8%/10%`) or fall back to an explicit equity/debt mix (default 60/40 $\to$ `10.00%` return, `10.80%` vol).
- **Exact deterministic branch**: When `annual_vol_pct == 0` (or `months == 0`), executes exact `Decimal` compounding so `p10 = p50 = p90 = mean = deterministic_projected_value`.
  - **Hand-computed check**: Initial ₹1,00,000, monthly SIP ₹10,000, 12 months, `12%` p.a., `vol=0%` $\to$ **₹2,40,775.78**.
- Safeguard caps: `MC_PATHS = 5000` default, `MC_MAX_PATHS = 10000`, `MC_MAX_MONTHS = 720`, work cap `paths * months <= 2,000,000`.

---

## 5. API Endpoints, Rate Limits & AI Tools

All 8 routes enforce `Cache-Control: no-store`, user-scoped `404` isolation, and per-user rate limit `ANALYTICS_REQUESTS_PER_MIN` (`120/min`, `429 RATE_LIMITED` + `Retry-After`):

- `GET /api/v1/portfolios/{portfolio_id}/sip-health`
- `GET /api/v1/portfolios/{portfolio_id}/benchmark?scheme_code=...`
- `PUT /api/v1/fund-costs/{scheme_code}` | `GET /api/v1/fund-costs` | `DELETE /api/v1/fund-costs/{scheme_code}`
- `GET /api/v1/portfolios/{portfolio_id}/cost-drag?years=20&gross_return_pct=12`
- `POST /api/v1/goals/{goal_id}/probability`
- `POST /api/v1/goals/probability-preview`

Read-only AI tools exposed in `app/ai/tools/insights.py`: `get_sip_health`, `compare_benchmark`, `get_cost_drag`, `get_goal_probability`.

## 5. Fund overlap

`GET /api/v1/portfolios/{portfolio_id}/fund-overlap` reads the latest usable linked factsheet for each open fund. In **Fund Documents & Factsheets**, upload a PDF for a single scheme or use **Link fund** on an existing factsheet. Security names and percentage weights must be readable as a table. The disclosure date and source pages appear with results.

- Navika matches securities by ISIN when supplied, then by normalized names where that match is unambiguous.
- Portfolio exposure multiplies each fund's disclosed weight by that fund's share of the current portfolio value. Pair overlap adds the smaller weight of each shared security across the two funds.
- Sector exposure uses the sector labels present in the source. Coverage shows how much of the full portfolio the available disclosures represent, including holdings that are unique to one fund.

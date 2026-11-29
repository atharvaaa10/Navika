# Pure Engines Catalog (Preparation for Phase 7 AI Assistant)

This catalog indexes all pure, deterministic calculation engines across FolioPilot phases 0 to 6. These functions contain no side effects, do not touch network or database, take typed inputs, and return typed `Decimal` structures. They are designed for direct invocation by HTTP routes, Celery tasks, and the Phase 7 AI tool-calling assistant layer.

## 1. Valuation & Gains Engine (`apps/api/app/services/valuation.py`)

- `compute_position_valuation(units: Decimal, cost_basis: Decimal, nav: Decimal, as_of: date) -> PositionValuation`
  - Computes current value, unrealized gain, and total gain with half-up quantization.
- `aggregate_portfolio_valuation(positions: list[PositionValuation]) -> PortfolioValuation`
  - Sums rounded per-position numbers to guarantee reconciliation consistency across dashboard and detail pages.

## 2. XIRR Engine (`apps/api/app/services/xirr.py`)

- `calculate_xirr(cash_flows: list[CashFlow]) -> XirrResult`
  - Solves the internal rate of return using bounded monotonic exponential root finding and bisection.
  - Cash flows are pre-netted per calendar date. Float64 isolation protects precision.

## 3. Value-Over-Time Series Engine (`apps/api/app/services/valuation.py`)

- `generate_value_series(ledger_txns, nav_history, start_date, end_date) -> list[ValuePoint]`
  - Chronological $O(T + D)$ forward-fill daily valuation generator with max 400 point downsampling.

## 4. Rebalancing & Drift Engine (`apps/api/app/services/rebalance.py`)

- `plan_rebalance(holdings_valuation: ValuationResult, targets: dict[str, Decimal], thresholds: Thresholds) -> RebalancePlan`
  - Asset-class level target comparison, unrounded drift computation, aggregate drift score, and sorted buy/sell suggestions.

## 5. 4-Factor Risk Engine (`apps/api/app/services/risk.py`)

- `evaluate_portfolio_risk(positions: list[PositionDetail]) -> RiskScoreResult`
  - Calculates 4-factor risk score (0 to 100) across equity share (40%), small-cap allocation (25%), concentration step bands (20%), and sub-category volatility weights (15%).
- `map_category_to_volatility_points(asset_class: str, sub_category: str) -> Decimal`
  - Looks up canonical SEBI/AMFI volatility point scale (2.0 to 15.0).
- `get_hybrid_equity_fraction(sub_category: str) -> Decimal`
  - Resolves effective equity participation fraction for hybrid schemes.

## 6. Goal Projection Engine (`apps/api/app/services/goal_projection.py`)

- `project_goal(target_amount: Decimal, target_date: date, current_value: Decimal, monthly_sip: Decimal, as_of: date) -> GoalProjectionResult`
  - Calculates month interval, lump sum compounding, period-start annuity multiplier $M(n)$, shortfall, required SIP, and derived tracking status (`achieved`, `on_track`, `off_track`).

## 7. AI Assistant Engine & Read-Only Tool Catalog (`apps/api/app/ai/tools/`)

All 20 Phase 7, Phase 8, and Phase 10 AI tools strictly delegate to pure engines and read-only user-scoped repositories.
- `list_portfolios`: Delegates to `PortfolioRepository.list_by_user`.
- `get_portfolio_detail`: Delegates to `PortfolioRepository.get_for_user`.
- `get_portfolio_holdings`: Delegates to `TransactionsRepository.get_portfolio_holdings`.
- `get_portfolio_valuation`: Delegates to `ValuationService.get_portfolio_valuation`.
- `get_overall_valuation`: Delegates to `ValuationService.get_overall_valuation`.
- `get_rebalance_plan`: Delegates to `RebalanceService.get_rebalance_plan`.
- `get_portfolio_risk`: Delegates to `RiskService.get_portfolio_risk`.
- `get_overall_risk`: Delegates to `RiskService.get_risk_summary`.
- `list_goals`: Delegates to `GoalService.list_goals`.
- `get_goal_detail`: Delegates to `GoalService.get_goal`.
- `list_sips`: Delegates to `SipService.list_sips`.
- `list_transactions`: Delegates to `TransactionsRepository.get_portfolio_transactions` (scrubbing notes).
- `search_funds`: Delegates to `FundsRepository.search`.
- `get_fund_detail`: Delegates to `FundsRepository.get_by_scheme_code`.
- `search_documents`: Delegates to `RetrievalService.search` (hybrid Postgres `simple` FTS + `pgvector` cosine + RRF + relevance gate, returning `[n]` untrusted snippets).
- `list_documents`: Delegates to `DocumentRepository.list_by_user` (metadata only, no chunk text).
- `get_sip_health`: Delegates to `InsightsService.get_sip_health` (SIP adherence, streak, delayed installments, and stop-contributing what-if).
- `compare_benchmark`: Delegates to `InsightsService.get_benchmark_comparison` (replays portfolio cash flows against benchmark fund NAV history).
- `get_cost_drag`: Delegates to `InsightsService.get_portfolio_cost_drag` (computes compounding fee drag using user-entered TER estimates).
- `get_goal_probability`: Delegates to `InsightsService.compute_goal_probability` (Monte Carlo wealth percentile & success probability simulation).

## 8. Document Processing & Retrieval Engines (Phase 8)

- `doc_text.py`: Pure filename sanitization, Unicode NFKC normalization, control character removal, and majority-page header/footer stripping.
- `doc_chunker.py`: Pure page-aware sentence-overlap prose chunking and header-repeating table splitting.
- `search_query.py`: Pure stopword-filtered keyword tokenization and injection-safe `simple` `tsquery` builder.
- `retrieval_rank.py`: Pure Reciprocal Rank Fusion (`fuse_rrf`), `compute_keyword_overlap`, and `apply_relevance_gate`.
- `citations.py`: Pure post-loop `[n]` citation parser detecting `INVALID_MARKER` and `NO_CITATIONS`.

## 9. Phase 10 Insights & Monte Carlo Engines (`docs/insights.md`)

- `sip_health.py`: Pure SIP adherence, delayed/skipped classification, streak calculation, and start-of-month `what_if_stop` projection.
- `benchmark.py`: Pure cash-flow replay against historical benchmark NAV points with `bisect_left` gap tracking and sell clamping.
- `cost_drag.py`: Pure compounding TER fee drag (`localcontext(prec=50)`) over `[1, 40]` years with `missing_ter_funds` reporting.
- `monte_carlo.py`: Pure `random.Random` Monte Carlo simulation with weighted/mix/override assumptions, work cap `paths * months <= 2,000,000`, and exact `Decimal` match when `annual_vol_pct == 0`.



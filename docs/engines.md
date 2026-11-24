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

# Rebalancing Suggestions & Drift Engine

FolioPilot provides deterministic asset-class rebalancing recommendations based on target allocation percentages configured by the user for equity, debt, and gold asset classes.

## 1. Principles & Methodology

1. **Asset-Class Scope**:
   - Rebalancing recommendations operate strictly at the aggregate asset-class level (`equity`, `debt`, `gold`), matching the proven methodology from SIP Tracker. Fund-level buy/sell trade instructions are deferred to a later phase.
2. **Deterministic & Pure**:
   - Rebalance planning is computed in `apps/api/app/services/rebalance.py` as a pure function:
     `plan_rebalance(holdings_valuation, targets, thresholds) -> RebalancePlan`
   - It reads in-memory valuation outputs from `ValuationService` and target configurations from the database.
3. **Thresholds & Noise Suppression**:
   - `REBALANCE_MIN_AMOUNT`: ₹500.00 (`Decimal("500.00")`). Differences smaller than ₹500 are considered noise and yield `action: "none"`.
   - `REBALANCE_MIN_CLASS_DRIFT_PCT`: 1.00% (`Decimal("1.00")`). Class drift below 1.00 percentage points does not trigger a suggested buy or sell action.
   - Threshold comparisons are performed with unrounded `Decimal` values before formatting.

## 2. Mathematical Formulas

### Current Value and Current Percentage
For each asset class $c \in \{\text{equity}, \text{debt}, \text{gold}\}$:
$$\text{current\_value}_c = \sum_{p \in c} \text{current\_value}_p$$
$$\text{total\_value} = \sum_c \text{current\_value}_c$$
$$\text{current\_pct}_c = \left(\frac{\text{current\_value}_c}{\text{total\_value}}\right) \times 100$$

### Target Value and Difference
If targets are configured and sum to 100.00%:
$$\text{target\_value}_c = \text{total\_value} \times \left(\frac{\text{target\_pct}_c}{100}\right)$$
$$\text{difference}_c = \text{target\_value}_c - \text{current\_value}_c$$
$$\text{class\_drift}_c = |\text{current\_pct}_c - \text{target\_pct}_c|$$

### Aggregate Drift Score
The overall drift score measures the portfolio-wide misalignment across all asset classes:
$$\text{drift\_score} = \frac{\sum_c \text{class\_drift}_c}{2}$$

The divisor 2 reflects that every rupee of excess in one asset class represents a corresponding deficit in another (double-counting).

### Suggestions Sorting
Suggestions are generated for each asset class exceeding the minimum amount and drift thresholds:
- If $\text{difference}_c < 0$: action is `"sell"`, amount is $|\text{difference}_c|$
- If $\text{difference}_c > 0$: action is `"buy"`, amount is $\text{difference}_c$
- Suggestions are sorted deterministically: sells first (largest sell amount to smallest), followed by buys (largest buy amount to smallest).

## 3. Saved Runs & History

- Users can snapshot their rebalancing evaluation by clicking "Save this run" (`POST /api/v1/portfolios/{id}/rebalance-runs`).
- Each saved run stores:
  - `portfolio_id`, `created_at` (UTC timestamp), `as_of` (date), `total_value`, `drift_score`, `methodology_version: 1`, `input_snapshot`, `output_snapshot`.
- Maximum history cap: 100 saved runs per portfolio (`MAX_REBALANCE_RUNS_PER_PORTFOLIO = 100`).
- Individual saved runs can be viewed (`GET /rebalance-runs/{run_id}`) or deleted (`DELETE /rebalance-runs/{run_id}`).

## 4. Error & Reason Codes

- `NO_TARGETS`: Portfolio has no configured target allocations or targets do not sum to 100.00%.
- `NO_HOLDINGS`: Portfolio has no open holdings (zero current value).
- `REBALANCE_RUN_NOT_FOUND` (404): Specified rebalance run does not exist or belongs to another user.

# 4-Factor Risk Scoring Engine

FolioPilot calculates a deterministic 0 to 100 portfolio risk score combining four fundamental structural factors: equity exposure, small-cap allocation, portfolio concentration, and category volatility.

## 1. Score Categories

The composite score maps to three investor risk bands:
- **Conservative**: Score $0 \le S \le 33$
- **Moderate**: Score $34 \le S \le 66$
- **Aggressive**: Score $67 \le S \le 100$

If a portfolio has no open holdings, the risk score is `null` with reason `NO_HOLDINGS` (rendered as "Risk score unavailable (no open positions)").

## 2. The Four Factors and Weights

The four factor weights strictly sum to 100 points:
$$\text{Weight}_{\text{equity}} (40) + \text{Weight}_{\text{small\_cap}} (25) + \text{Weight}_{\text{concentration}} (20) + \text{Weight}_{\text{volatility}} (15) = 100$$

### Factor 1: Equity Exposure (Max 40 points)
Measures the proportion of portfolio assets invested in equities, including the equity portion of hybrid funds.
- Effective equity fraction $f_{\text{equity}}$:
  - Pure equity funds: 1.0
  - Pure debt / gold / others: 0.0
  - Aggressive Hybrid: 0.70
  - Balanced Advantage / Dynamic Asset Allocation: 0.65
  - Multi Asset Allocation: 0.50
  - Balanced Hybrid: 0.50
  - Equity Savings: 0.35
  - Conservative Hybrid: 0.20
  - Arbitrage: 0.10
- Calculation:
  $$\text{effective\_equity\_value} = \sum_i \text{value}_i \times f_{\text{equity}, i}$$
  $$\text{equity\_share\_pct} = \left(\frac{\text{effective\_equity\_value}}{\text{total\_value}}\right) \times 100$$
  $$\text{score}_{\text{equity}} = 40 \times \left(\frac{\text{equity\_share\_pct}}{100}\right)$$

### Factor 2: Small-Cap Allocation (Max 25 points)
Measures exposure to high-volatility small-cap equities.
- Small-cap funds (`equity/small-cap`): weight 1.0.
- Calculation:
  $$\text{small\_cap\_share\_pct} = \left(\frac{\text{value}_{\text{small\_cap}}}{\text{total\_value}}\right) \times 100$$
  $$\text{score}_{\text{small\_cap}} = 25 \times \left(\frac{\text{small\_cap\_share\_pct}}{100}\right)$$

### Factor 3: Single Fund Concentration (Max 20 points)
Identifies concentration risk in the largest single fund holding.
- Holding share: $\text{largest\_share\_pct} = \max_i (\text{value}_i / \text{total\_value}) \times 100$
- Step function bands (`CONCENTRATION_BANDS`):
  - $\ge 70.00\%$: 20.00 points
  - $\ge 50.00\%$: 15.00 points
  - $\ge 35.00\%$: 10.00 points
  - $\ge 20.00\%$: 5.00 points
  - $< 20.00\%$: 0.00 points

### Factor 4: Category Volatility (Max 15 points)
Applies canonical SEBI/AMFI mutual fund sub-category risk points (2 to 15 points):
- Liquid / Overnight debt: 2.0
- Ultra short / Money market debt: 3.0
- Short duration / Corporate bond / Banking & PSU: 4.0
- Medium duration: 5.0
- Gilt / Long duration: 6.0
- Conservative Hybrid: 6.0
- Arbitrage: 4.0
- Equity Savings: 7.0
- Multi Asset Allocation: 9.0
- Balanced Advantage: 9.5
- Aggressive Hybrid: 11.0
- Large-cap / Large & Mid-cap: 12.0
- Flexi-cap / Multi-cap: 12.5
- Mid-cap: 13.5
- Small-cap: 14.5
- Sectoral / Thematic: 15.0
- Gold ETF: 8.0

- Value-weighted calculation:
  $$\text{score}_{\text{volatility}} = \sum_i \left(\frac{\text{value}_i}{\text{total\_value}}\right) \times \text{points}_i$$

### Composite Score Rounding
$$\text{composite\_raw} = \text{score}_{\text{equity}} + \text{score}_{\text{small\_cap}} + \text{score}_{\text{concentration}} + \text{score}_{\text{volatility}}$$
$$\text{composite\_score} = \text{round\_half\_up}(\text{composite\_raw}, 0)$$
Banded from 0 to 100.

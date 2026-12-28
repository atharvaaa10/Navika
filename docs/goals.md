# Financial Goals & Future Value Projections Engine

FolioPilot allows users to define financial goals (e.g. Retirement, Home Purchase, Education) and project future values based on current asset valuations and recurring monthly SIP investments.

## 1. Principles & Mode

- **Fixed Return Mode**:
  - Saved-goal projections use a fixed nominal annual rate of 12.00% (`GOAL_ANNUAL_RETURN_PCT = Decimal("12")`), corresponding to a monthly rate of 1.00% ($r_m = 0.01$).
  - Scenario comparison and Monte Carlo probability offer separate, editable assumptions.
- **Period-Start Annuity (Annuity Due)**:
  - SIP contributions are credited at the beginning of each month (`GOAL_SIP_AT_PERIOD_START = True`), capturing the investor behavior where SIPs deduct early in the monthly cycle and compound across the full monthly interval.
- **Combined Current Assets & Monthly Contributions**:
  - Goals support both manual inputs and multi-select linking to actual FolioPilot portfolios and active SIPs.
  - $\text{current\_value} = \text{manual\_current\_value} + \sum \text{linked\_portfolio\_value}$
  - $\text{monthly\_sip} = \text{manual\_monthly\_sip} + \sum \text{linked\_active\_sip\_amount}$

## 2. Mathematical Formulas

Given:
- Target amount $T$
- Months remaining $n$ between current date and target date ($1 \le n \le 720$)
- Monthly return rate $r_m = 0.01$
- Lump sum current value $P = \text{current\_value}$
- Monthly SIP amount $S = \text{monthly\_sip}$

### Lump Sum Compounding
$$FV_{\text{lump}} = P \times (1 + r_m)^n$$

### Annuity Compounding (Period-Start Multiplier)
The period-start annuity factor $M(n)$ is:
$$M(n) = (1 + r_m) \times \frac{(1 + r_m)^n - 1}{r_m}$$
For $r_m = 0.01$:
$$M(n) = 1.01 \times \frac{1.01^n - 1}{0.01} = 101 \times (1.01^n - 1)$$
$$FV_{\text{sip}} = S \times M(n)$$

### Total Projected Value
$$FV_{\text{total}} = FV_{\text{lump}} + FV_{\text{sip}}$$

### Shortfall & Required SIP
If $FV_{\text{total}} \ge T$:
- $\text{shortfall} = 0.00$
- $\text{required\_sip} = \max\left(0, \frac{T - FV_{\text{lump}}}{M(n)}\right)$
- $\text{additional\_monthly\_needed} = 0.00$

If $FV_{\text{total}} < T$:
- $\text{shortfall} = T - FV_{\text{total}}$
- $\text{required\_sip} = \frac{T - FV_{\text{lump}}}{M(n)}$
- $\text{additional\_monthly\_needed} = \max(0, \text{required\_sip} - S)$

### Derived Status
The goal status is derived automatically:
- **`achieved`**: if $P \ge T$ or months remaining $n = 0$ with $P \ge T$.
- **`on_track`**: if $FV_{\text{total}} \ge T$.
- **`off_track`**: if $FV_{\text{total}} < T$.

## 3. Limits & Constraints

- Maximum goals per user: 50 (`MAX_GOALS_PER_USER = 50`).
- Maximum linked portfolios / SIPs per goal: 20 (`GOAL_MAX_LINKS = 20`).
- Target date must be in the future, up to 60 years ahead (`GOAL_MAX_YEARS = 60`).
- Deleting a linked portfolio or SIP does not delete the goal; it cascades safely in junction tables `goal_portfolios` and `goal_sips`.

## 4. Scenario comparison

`POST /api/v1/goals/{goal_id}/scenarios` compares the current plan with an annual SIP increase, a lump sum today, or an alternate future date. All cases start with the saved goal's latest balance and combined monthly SIP. Changes are applied individually and the comparison leaves the goal untouched.

The comparison divides the entered annual return by 12 for monthly growth. The step-up case raises the monthly amount after each 12 deposits. Inflation compounds over the modeled whole months, increases the target at each case's date, and expresses projected purchasing power in today's rupees. Use 0% inflation when the saved target already represents future prices.

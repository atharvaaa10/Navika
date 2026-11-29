"""Pure mutual fund expense-ratio cost drag engine."""

from collections.abc import Sequence
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal, localcontext

from app.core.constants import COST_DRAG_MAX_TER_PCT, COST_DRAG_MAX_YEARS, COST_DRAG_MIN_TER_PCT

AMOUNT_QUANT = Decimal("0.01")
PERCENT_QUANT = Decimal("0.01")
POWER_PRECISION = 50


@dataclass(frozen=True)
class CostDragPositionInput:
    """Open portfolio position paired with optional user-entered TER."""

    scheme_code: int
    fund_name: str
    asset_class: str
    current_value: Decimal
    expense_ratio_pct: Decimal | None


@dataclass(frozen=True)
class CostDragFundRow:
    """Per-fund cost drag breakdown row."""

    scheme_code: int
    fund_name: str
    asset_class: str
    position_value: Decimal
    expense_ratio_pct: Decimal | None
    annual_cost_inr: Decimal | None
    projected_drag_inr: Decimal | None
    has_ter: bool


@dataclass(frozen=True)
class PortfolioCostDragResult:
    """Portfolio-wide cost drag summary and per-fund breakdown."""

    years: int
    gross_return_pct: Decimal
    total_portfolio_value: Decimal
    covered_value: Decimal
    weighted_avg_ter_pct: Decimal | None
    total_annual_cost_inr: Decimal
    total_projected_drag_inr: Decimal
    funds: list[CostDragFundRow]
    missing_ter_funds: list[dict[str, object]]


def compute_cost_drag(
    position_value: Decimal,
    ter_pct: Decimal,
    gross_return_pct: Decimal,
    years: int,
) -> Decimal:
    """Compute compounding cost drag V * ((1+g)^N - (1+g-t)^N) using 50-digit Decimal precision."""
    if ter_pct < COST_DRAG_MIN_TER_PCT or ter_pct > COST_DRAG_MAX_TER_PCT:
        raise ValueError(
            f"ter_pct must be between {COST_DRAG_MIN_TER_PCT} and {COST_DRAG_MAX_TER_PCT}"
        )
    if years < 1 or years > COST_DRAG_MAX_YEARS:
        raise ValueError(f"years must be between 1 and {COST_DRAG_MAX_YEARS}")
    if position_value <= Decimal("0.00") or ter_pct == Decimal("0.00"):
        return Decimal("0.00")

    with localcontext() as ctx:
        ctx.prec = POWER_PRECISION
        g = gross_return_pct / Decimal("100")
        t = ter_pct / Decimal("100")
        gross_factor = (Decimal("1") + g) ** years
        net_factor = (Decimal("1") + g - t) ** years
        drag = position_value * (gross_factor - net_factor)

    return max(Decimal("0.00"), drag.quantize(AMOUNT_QUANT, rounding=ROUND_HALF_UP))


def compute_portfolio_cost_drag(
    positions: Sequence[CostDragPositionInput],
    *,
    gross_return_pct: Decimal,
    years: int,
) -> PortfolioCostDragResult:
    """Compute portfolio cost drag across open funds, flagging missing user TERs cleanly."""
    if years < 1 or years > COST_DRAG_MAX_YEARS:
        raise ValueError(f"years must be between 1 and {COST_DRAG_MAX_YEARS}")

    rows: list[CostDragFundRow] = []
    missing: list[dict[str, object]] = []
    total_value = Decimal("0.00")
    covered_value = Decimal("0.00")
    weighted_ter_numerator = Decimal("0")
    total_annual = Decimal("0.00")
    total_drag = Decimal("0.00")

    for pos in positions:
        pos_val = pos.current_value.quantize(AMOUNT_QUANT, rounding=ROUND_HALF_UP)
        total_value += pos_val
        if pos.expense_ratio_pct is not None:
            ter = pos.expense_ratio_pct.quantize(PERCENT_QUANT, rounding=ROUND_HALF_UP)
            annual = (pos_val * ter / Decimal("100")).quantize(AMOUNT_QUANT, rounding=ROUND_HALF_UP)
            drag = compute_cost_drag(pos_val, ter, gross_return_pct, years)
            covered_value += pos_val
            weighted_ter_numerator += pos_val * ter
            total_annual += annual
            total_drag += drag
            rows.append(
                CostDragFundRow(
                    scheme_code=pos.scheme_code,
                    fund_name=pos.fund_name,
                    asset_class=pos.asset_class,
                    position_value=pos_val,
                    expense_ratio_pct=ter,
                    annual_cost_inr=annual,
                    projected_drag_inr=drag,
                    has_ter=True,
                )
            )
        else:
            missing.append(
                {
                    "scheme_code": pos.scheme_code,
                    "fund_name": pos.fund_name,
                    "asset_class": pos.asset_class,
                    "position_value": str(pos_val),
                }
            )
            rows.append(
                CostDragFundRow(
                    scheme_code=pos.scheme_code,
                    fund_name=pos.fund_name,
                    asset_class=pos.asset_class,
                    position_value=pos_val,
                    expense_ratio_pct=None,
                    annual_cost_inr=None,
                    projected_drag_inr=None,
                    has_ter=False,
                )
            )

    weighted_avg_ter = (
        (weighted_ter_numerator / covered_value).quantize(PERCENT_QUANT, rounding=ROUND_HALF_UP)
        if covered_value > Decimal("0.00")
        else None
    )

    return PortfolioCostDragResult(
        years=years,
        gross_return_pct=gross_return_pct.quantize(PERCENT_QUANT, rounding=ROUND_HALF_UP),
        total_portfolio_value=total_value.quantize(AMOUNT_QUANT, rounding=ROUND_HALF_UP),
        covered_value=covered_value.quantize(AMOUNT_QUANT, rounding=ROUND_HALF_UP),
        weighted_avg_ter_pct=weighted_avg_ter,
        total_annual_cost_inr=total_annual.quantize(AMOUNT_QUANT, rounding=ROUND_HALF_UP),
        total_projected_drag_inr=total_drag.quantize(AMOUNT_QUANT, rounding=ROUND_HALF_UP),
        funds=rows,
        missing_ter_funds=missing,
    )

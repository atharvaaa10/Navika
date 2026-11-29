"""Pure Monte Carlo goal achievement probability simulation using stdlib random.Random."""

import hashlib
import json
import math
import random
from collections.abc import Sequence
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

from app.core.constants import (
    MC_ASSET_CLASS_ASSUMPTIONS,
    MC_ILLUSTRATIVE_NOTE,
    MC_MAX_MONTHS,
    MC_MAX_PATHS,
    MC_MAX_WORK_CELLS,
    MC_PATHS,
)
from app.services.goal_projection import project

AMOUNT_QUANT = Decimal("0.01")
PERCENT_QUANT = Decimal("0.01")


@dataclass(frozen=True)
class MonteCarloAssumptions:
    """Annual return and volatility assumptions (illustrative, not a forecast)."""

    annual_return_pct: Decimal
    annual_vol_pct: Decimal
    source: str  # "portfolio_weighted" | "user_mix" | "user_override"
    equity_pct: Decimal | None = None
    note: str = MC_ILLUSTRATIVE_NOTE


@dataclass(frozen=True)
class MonteCarloResult:
    """Distribution statistics from Monte Carlo wealth simulation."""

    probability_pct: Decimal
    p10: Decimal
    p50: Decimal
    p90: Decimal
    mean: Decimal
    deterministic_projected_value: Decimal
    paths: int
    months: int
    seed: int
    assumptions: MonteCarloAssumptions


def derive_default_assumptions(
    class_values: dict[str, Decimal] | None = None,
    *,
    mix_equity_pct: Decimal | None = None,
) -> MonteCarloAssumptions:
    """Compute value-weighted return and conservative correlation-1 volatility sum.

    When class_values total <= 0, falls back to explicit equity/debt mix (default 60/40).
    """
    if class_values:
        total = sum((v for v in class_values.values() if v > Decimal("0")), Decimal("0"))
        if total > Decimal("0"):
            ret_num = Decimal("0")
            vol_num = Decimal("0")
            for asset_class, val in class_values.items():
                if val <= Decimal("0"):
                    continue
                ret_a, vol_a = MC_ASSET_CLASS_ASSUMPTIONS.get(
                    asset_class.lower(), MC_ASSET_CLASS_ASSUMPTIONS["other"]
                )
                ret_num += val * ret_a
                vol_num += val * vol_a
            return MonteCarloAssumptions(
                annual_return_pct=(ret_num / total).quantize(PERCENT_QUANT, rounding=ROUND_HALF_UP),
                annual_vol_pct=(vol_num / total).quantize(PERCENT_QUANT, rounding=ROUND_HALF_UP),
                source="portfolio_weighted",
            )

    eq_pct = Decimal("60.00") if mix_equity_pct is None else mix_equity_pct
    if eq_pct < Decimal("0.00") or eq_pct > Decimal("100.00"):
        raise ValueError("mix equity_pct must be between 0 and 100")
    debt_pct = Decimal("100.00") - eq_pct

    eq_ret, eq_vol = MC_ASSET_CLASS_ASSUMPTIONS["equity"]
    db_ret, db_vol = MC_ASSET_CLASS_ASSUMPTIONS["debt"]

    ret = ((eq_pct * eq_ret + debt_pct * db_ret) / Decimal("100")).quantize(
        PERCENT_QUANT, rounding=ROUND_HALF_UP
    )
    vol = ((eq_pct * eq_vol + debt_pct * db_vol) / Decimal("100")).quantize(
        PERCENT_QUANT, rounding=ROUND_HALF_UP
    )
    return MonteCarloAssumptions(
        annual_return_pct=ret,
        annual_vol_pct=vol,
        source="user_mix",
        equity_pct=eq_pct.quantize(PERCENT_QUANT, rounding=ROUND_HALF_UP),
    )


def derive_deterministic_seed(
    *,
    current_value: Decimal,
    monthly_sip: Decimal,
    target_amount: Decimal,
    months: int,
    annual_return_pct: Decimal,
    annual_vol_pct: Decimal,
    paths: int,
) -> int:
    """Derive repeatable 31-bit seed from canonical simulation inputs."""
    canonical = json.dumps(
        [
            str(current_value),
            str(monthly_sip),
            str(target_amount),
            months,
            str(annual_return_pct),
            str(annual_vol_pct),
            paths,
        ],
        separators=(",", ":"),
    )
    digest = hashlib.sha256(canonical.encode("utf-8")).digest()
    return int.from_bytes(digest[:4], "big") & 0x7FFFFFFF


def _linear_percentile(sorted_vals: Sequence[float], p: float) -> Decimal:
    """Compute linear-interpolated percentile quantized to 0.01."""
    n = len(sorted_vals)
    if n == 0:
        return Decimal("0.00")
    if n == 1:
        return Decimal(str(sorted_vals[0])).quantize(AMOUNT_QUANT, rounding=ROUND_HALF_UP)
    idx = (p / 100.0) * (n - 1)
    lo = math.floor(idx)
    hi = math.ceil(idx)
    val = (
        sorted_vals[lo]
        if lo == hi
        else sorted_vals[lo] + (idx - lo) * (sorted_vals[hi] - sorted_vals[lo])
    )
    return Decimal(str(val)).quantize(AMOUNT_QUANT, rounding=ROUND_HALF_UP)


def simulate_goal_probability(
    *,
    current_value: Decimal,
    monthly_sip: Decimal,
    target_amount: Decimal,
    months: int,
    assumptions: MonteCarloAssumptions,
    paths: int = MC_PATHS,
    seed: int | None = None,
) -> MonteCarloResult:
    """Simulate lognormal monthly goal trajectories without numpy."""
    if paths < 1 or paths > MC_MAX_PATHS:
        raise ValueError(f"paths must be between 1 and {MC_MAX_PATHS}")
    if months < 0 or months > MC_MAX_MONTHS:
        raise ValueError(f"months must be between 0 and {MC_MAX_MONTHS}")
    if months * paths > MC_MAX_WORK_CELLS:
        raise ValueError(
            f"Simulation size paths * months ({paths * months}) exceeds cap {MC_MAX_WORK_CELLS}"
        )
    if assumptions.annual_vol_pct < Decimal("0.00"):
        raise ValueError("annual_vol_pct must be non-negative")

    active_seed = (
        seed
        if seed is not None
        else derive_default_assumptions_seed(
            current_value=current_value,
            monthly_sip=monthly_sip,
            target_amount=target_amount,
            months=months,
            annual_return_pct=assumptions.annual_return_pct,
            annual_vol_pct=assumptions.annual_vol_pct,
            paths=paths,
        )
    )

    det_proj = project(
        current_value=current_value,
        monthly_sip=monthly_sip,
        target_amount=target_amount,
        months=months,
    ).projected_value

    if months == 0 or assumptions.annual_vol_pct == Decimal("0.00"):
        r_dec = assumptions.annual_return_pct / Decimal("12") / Decimal("100")
        factor_dec = Decimal("1") + r_dec
        bal_dec = current_value
        for _ in range(months):
            bal_dec = (bal_dec + monthly_sip) * factor_dec
        final_q = bal_dec.quantize(AMOUNT_QUANT, rounding=ROUND_HALF_UP)
        prob = Decimal("100.00") if final_q >= target_amount else Decimal("0.00")
        return MonteCarloResult(
            probability_pct=prob,
            p10=final_q,
            p50=final_q,
            p90=final_q,
            mean=final_q,
            deterministic_projected_value=det_proj,
            paths=paths,
            months=months,
            seed=active_seed,
            assumptions=assumptions,
        )

    rng = random.Random(active_seed)
    r_f = float(assumptions.annual_return_pct) / 12.0 / 100.0
    sigma_m = float(assumptions.annual_vol_pct) / 100.0 / math.sqrt(12.0)
    one_plus_r = 1.0 + r_f
    drift = -0.5 * sigma_m * sigma_m
    start_val = float(current_value)
    sip_val = float(monthly_sip)
    target_val = float(target_amount)

    finals: list[float] = []
    hits = 0
    total_sum = 0.0

    for _ in range(paths):
        bal = start_val
        for _m in range(months):
            z = rng.gauss(0.0, 1.0)
            factor = one_plus_r * math.exp(sigma_m * z + drift)
            bal = (bal + sip_val) * factor
        finals.append(bal)
        total_sum += bal
        if bal >= target_val:
            hits += 1

    finals.sort()
    prob_pct = ((Decimal(hits) * Decimal("100")) / Decimal(paths)).quantize(
        PERCENT_QUANT, rounding=ROUND_HALF_UP
    )
    mean_val = Decimal(str(total_sum / paths)).quantize(AMOUNT_QUANT, rounding=ROUND_HALF_UP)

    return MonteCarloResult(
        probability_pct=prob_pct,
        p10=_linear_percentile(finals, 10.0),
        p50=_linear_percentile(finals, 50.0),
        p90=_linear_percentile(finals, 90.0),
        mean=mean_val,
        deterministic_projected_value=det_proj,
        paths=paths,
        months=months,
        seed=active_seed,
        assumptions=assumptions,
    )


def derive_default_assumptions_seed(
    *,
    current_value: Decimal,
    monthly_sip: Decimal,
    target_amount: Decimal,
    months: int,
    annual_return_pct: Decimal,
    annual_vol_pct: Decimal,
    paths: int,
) -> int:
    """Alias wrapper kept clean for seed derivation."""
    return derive_deterministic_seed(
        current_value=current_value,
        monthly_sip=monthly_sip,
        target_amount=target_amount,
        months=months,
        annual_return_pct=annual_return_pct,
        annual_vol_pct=annual_vol_pct,
        paths=paths,
    )

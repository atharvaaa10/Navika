"""Application orchestration services for Phase 10 Insights & Goal Probability."""

import datetime as dt
import math
from decimal import ROUND_HALF_UP, Decimal
from typing import Any
from uuid import UUID
from zoneinfo import ZoneInfo

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.constants import (
    COST_DRAG_DEFAULT_RETURN_PCT,
    COST_DRAG_DEFAULT_YEARS,
    COST_DRAG_MAX_TER_PCT,
    COST_DRAG_MAX_YEARS,
    COST_DRAG_MIN_TER_PCT,
    COST_DRAG_USER_ENTERED_NOTE,
    GOAL_ANNUAL_RETURN_PCT,
    GOAL_MAX_AMOUNT,
    GOAL_MAX_LINKS,
    GOAL_MAX_YEARS,
    GOAL_MIN_AMOUNT,
    MC_ILLUSTRATIVE_NOTE,
    MC_MAX_MONTHS,
    MC_MAX_PATHS,
    MC_MAX_WORK_CELLS,
)
from app.core.errors import (
    BenchmarkNoHistoryError,
    BenchmarkNotTrackedError,
    CostInputInvalidError,
    FundNotFoundError,
    GoalInvalidDateError,
    GoalNotFoundError,
    NotFoundError,
    PortfolioNotFoundError,
    ProbabilityInputInvalidError,
)
from app.repositories.fund_costs import FundCostRepository
from app.repositories.funds import FundRepository
from app.repositories.nav_history import NavHistoryRepository
from app.repositories.portfolios import PortfolioRepository
from app.repositories.sips import SipRepository
from app.repositories.valuation import ValuationRepository
from app.schemas.insights import (
    BenchmarkComparisonResponse,
    BenchmarkFlagsSchema,
    BenchmarkFundSchema,
    CostDragFundRowSchema,
    DeleteFundCostResponse,
    FundCostItemSchema,
    FundCostListResponse,
    GoalProbabilityPreviewRequest,
    GoalProbabilityRequest,
    GoalProbabilityResponse,
    MissingTerFundSchema,
    PortfolioCostDragResponse,
    ProbabilityAssumptionsSchema,
    SipHealthItemSchema,
    SipHealthResponse,
    SipHealthSummarySchema,
    SipStopWhatIfSchema,
)
from app.schemas.valuation import XirrResultSchema
from app.services.benchmark import (
    BenchmarkNavPoint,
    BenchmarkTxnInput,
    compute_benchmark_comparison,
)
from app.services.cost_drag import CostDragPositionInput, compute_portfolio_cost_drag
from app.services.goal_projection import months_remaining
from app.services.goal_service import GoalService
from app.services.monte_carlo import (
    MonteCarloAssumptions,
    derive_default_assumptions,
    simulate_goal_probability,
)
from app.services.sip_health import (
    SipHealthInput,
    SipInstallmentHealthInput,
    evaluate_portfolio_sip_health,
    what_if_stop,
)
from app.services.sip_schedule import compute_k, derive_status, first_due_date, planned_amount
from app.services.valuation import FundInfo, compute_portfolio_valuation

KOLKATA_TZ = ZoneInfo("Asia/Kolkata")


def _to_fund_info(fund: Any) -> FundInfo:
    return FundInfo(
        id=fund.id,
        scheme_code=fund.scheme_code,
        name=fund.name,
        amc=fund.amc,
        asset_class=fund.asset_class,
        sub_category=fund.sub_category,
        plan_type=fund.plan_type,
        option_type=fund.option_type,
        latest_nav=fund.latest_nav,
        latest_nav_date=fund.latest_nav_date,
    )


def _validate_two_decimal_ter(val: Decimal) -> Decimal:
    if not val.is_finite():
        raise CostInputInvalidError("Expense ratio must be a finite number.")
    exp = val.as_tuple().exponent
    if isinstance(exp, int) and exp < -2:
        raise CostInputInvalidError(
            "Expense ratio cannot have more than 2 decimal places.",
            details={"expense_ratio_pct": str(val)},
        )
    if val < COST_DRAG_MIN_TER_PCT or val > COST_DRAG_MAX_TER_PCT:
        raise CostInputInvalidError(
            f"Expense ratio must be between {COST_DRAG_MIN_TER_PCT}% and {COST_DRAG_MAX_TER_PCT}%.",
            details={"expense_ratio_pct": str(val)},
        )
    return val.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def _validate_finite_decimal(val: Decimal, field_name: str) -> Decimal:
    if not val.is_finite() or math.isnan(float(val)) or math.isinf(float(val)):
        raise ProbabilityInputInvalidError(f"{field_name} must be a finite number.")
    return val


class InsightsService:
    """Orchestration service for Phase 10 SIP health, benchmark, cost drag, and Monte Carlo."""

    @staticmethod
    async def get_sip_health(
        session: AsyncSession,
        portfolio_id: UUID,
        user_id: UUID,
        clock: dt.datetime,
        *,
        stop_after_months: int | None = None,
        horizon_months: int = 12,
        annual_return_pct: Decimal = GOAL_ANNUAL_RETURN_PCT,
    ) -> SipHealthResponse:
        portfolio = await PortfolioRepository.get_by_id(session, portfolio_id, user_id=user_id)
        if portfolio is None:
            raise PortfolioNotFoundError("Portfolio not found")

        if horizon_months < 1 or horizon_months > MC_MAX_MONTHS:
            raise ProbabilityInputInvalidError(
                f"horizon_months must be between 1 and {MC_MAX_MONTHS}."
            )
        if stop_after_months is not None and (
            stop_after_months < 0 or stop_after_months > horizon_months
        ):
            raise ProbabilityInputInvalidError(
                f"stop_after_months must be between 0 and horizon_months ({horizon_months})."
            )
        if (
            not annual_return_pct.is_finite()
            or annual_return_pct < Decimal("-99.00")
            or annual_return_pct > Decimal("100.00")
        ):
            raise ProbabilityInputInvalidError("annual_return_pct must be between -99 and 100.")

        today_ist = clock.astimezone(KOLKATA_TZ).date()

        # Constant query count regardless of number of SIPs: 1 query for SIPs + 1 batch query for installments
        sips = await SipRepository.list_by_portfolio(session, portfolio_id)
        sip_ids = [s.id for s in sips]
        inst_map = await SipRepository.list_installments_for_sips(session, sip_ids)

        health_inputs: list[SipHealthInput] = []
        active_monthly_total = Decimal("0.00")

        for sip in sips:
            pairs = inst_map.get(sip.id, [])
            inst_inputs = [
                SipInstallmentHealthInput(
                    due_date=inst.due_date,
                    status=inst.status,
                    executed_amount=txn.amount if txn is not None else Decimal("0.00"),
                    executed_units=txn.units if txn is not None else Decimal("0.0000"),
                )
                for inst, txn in pairs
            ]
            health_inputs.append(
                SipHealthInput(
                    sip_id=sip.id,
                    scheme_code=sip.fund.scheme_code,
                    fund_name=sip.fund.name,
                    amount=sip.amount,
                    day_of_month=sip.day_of_month,
                    start_date=sip.start_date,
                    end_date=sip.end_date,
                    step_up_percent=sip.step_up_percent,
                    pauses=list(sip.pauses),
                    installments=inst_inputs,
                )
            )

            st = derive_status(sip.start_date, sip.end_date, list(sip.pauses), today_ist)
            if st == "active":
                origin = first_due_date(sip.start_date, sip.day_of_month)
                k = compute_k(origin, today_ist)
                active_monthly_total += planned_amount(sip.amount, sip.step_up_percent, k)

        summary, items = evaluate_portfolio_sip_health(health_inputs, today_ist)

        what_if_schema: SipStopWhatIfSchema | None = None
        if stop_after_months is not None:
            wi = what_if_stop(
                monthly_amount=active_monthly_total,
                months_total=horizon_months,
                stop_after_months=stop_after_months,
                annual_return_pct=annual_return_pct,
            )
            what_if_schema = SipStopWhatIfSchema(
                monthly_amount=str(wi.monthly_amount),
                months_total=wi.months_total,
                stop_after_months=wi.stop_after_months,
                annual_return_pct=str(wi.annual_return_pct),
                stopped_corpus=str(wi.stopped_corpus),
                continuing_corpus=str(wi.continuing_corpus),
                difference=str(wi.difference),
            )

        return SipHealthResponse(
            portfolio_id=str(portfolio_id),
            as_of=today_ist.isoformat(),
            summary=SipHealthSummarySchema(
                total_sips=summary.total_sips,
                healthy_count=summary.healthy_count,
                attention_count=summary.attention_count,
                at_risk_count=summary.at_risk_count,
                expected_installments=summary.expected_installments,
                executed=summary.executed,
                skipped=summary.skipped,
                pending_delayed=summary.pending_delayed,
                missed=summary.missed,
                overall_adherence_pct=(
                    str(summary.overall_adherence_pct)
                    if summary.overall_adherence_pct is not None
                    else None
                ),
            ),
            sips=[
                SipHealthItemSchema(
                    sip_id=str(it.sip_id),
                    scheme_code=it.scheme_code,
                    fund_name=it.fund_name,
                    status=it.status,
                    health_label=it.health_label,  # type: ignore[arg-type]
                    expected_installments=it.expected_installments,
                    executed=it.executed,
                    skipped=it.skipped,
                    pending_delayed=it.pending_delayed,
                    missed=it.missed,
                    adherence_pct=str(it.adherence_pct) if it.adherence_pct is not None else None,
                    current_streak=it.current_streak,
                    total_invested=str(it.total_invested),
                    units_acquired=str(it.units_acquired),
                    next_due_date=it.next_due_date.isoformat() if it.next_due_date else None,
                )
                for it in items
            ],
            what_if=what_if_schema,
        )

    @staticmethod
    async def get_benchmark_comparison(
        session: AsyncSession,
        portfolio_id: UUID,
        user_id: UUID,
        scheme_code: int,
        clock: dt.datetime,
        *,
        scheme_code_must_be_active: bool = False,
    ) -> BenchmarkComparisonResponse:
        portfolio = await PortfolioRepository.get_by_id(session, portfolio_id, user_id=user_id)
        if portfolio is None:
            raise PortfolioNotFoundError("Portfolio not found")

        bench_fund = await FundRepository.get_by_scheme_code(session, scheme_code)
        if bench_fund is None or (scheme_code_must_be_active and not bench_fund.is_active):
            raise FundNotFoundError(f"Benchmark fund {scheme_code} not found")

        if not bench_fund.is_tracked:
            raise BenchmarkNotTrackedError(
                f"Benchmark fund {scheme_code} is not tracked yet. Track it to backfill NAV history first.",
                details={"scheme_code": scheme_code},
            )

        today_ist = clock.astimezone(KOLKATA_TZ).date()

        # Constant query count: 1 query for NAV history + 1 query for transactions
        nav_rows = await NavHistoryRepository.get_history(session, bench_fund.id, to_date=today_ist)
        if not nav_rows:
            raise BenchmarkNoHistoryError(
                f"Benchmark fund {scheme_code} has no NAV history on or before {today_ist.isoformat()}.",
                details={"scheme_code": scheme_code},
            )

        txns = await ValuationRepository.list_transactions_for_portfolios(session, [portfolio_id])
        funds_by_id = {t.fund_id: _to_fund_info(t.fund) for t in txns if t.fund is not None}
        port_val = compute_portfolio_valuation(
            transactions=txns,
            funds_by_id=funds_by_id,
            today_ist=today_ist,
            include_closed=False,
        )

        txn_inputs = [
            BenchmarkTxnInput(
                txn_date=t.txn_date,
                txn_type=t.txn_type,
                amount=t.amount,
            )
            for t in txns
        ]
        nav_points = [BenchmarkNavPoint(nav_date=r.nav_date, nav=r.nav) for r in nav_rows]

        cmp_res = compute_benchmark_comparison(
            txns=txn_inputs,
            benchmark_nav_points=nav_points,
            portfolio_value=port_val.totals.current_value,
            portfolio_xirr=port_val.totals.xirr,
            terminal_date=today_ist,
        )

        return BenchmarkComparisonResponse(
            portfolio_id=str(portfolio_id),
            benchmark=BenchmarkFundSchema(
                scheme_code=bench_fund.scheme_code,
                name=bench_fund.name,
                amc=bench_fund.amc,
            ),
            as_of=today_ist.isoformat(),
            benchmark_value=str(cmp_res.benchmark_value),
            portfolio_value=str(cmp_res.portfolio_value),
            difference=str(cmp_res.difference),
            benchmark_xirr=XirrResultSchema(
                rate=cmp_res.benchmark_xirr.rate,
                reason=cmp_res.benchmark_xirr.reason,
                short_period=cmp_res.benchmark_xirr.short_period,
                ambiguous=cmp_res.benchmark_xirr.ambiguous,
                flows_count=cmp_res.benchmark_xirr.flows_count,
                first_flow_date=cmp_res.benchmark_xirr.first_flow_date,
                last_flow_date=cmp_res.benchmark_xirr.last_flow_date,
                excluded_funds=cmp_res.benchmark_xirr.excluded_funds,
            ),
            portfolio_xirr=XirrResultSchema(
                rate=cmp_res.portfolio_xirr.rate,
                reason=cmp_res.portfolio_xirr.reason,
                short_period=cmp_res.portfolio_xirr.short_period,
                ambiguous=cmp_res.portfolio_xirr.ambiguous,
                flows_count=cmp_res.portfolio_xirr.flows_count,
                first_flow_date=cmp_res.portfolio_xirr.first_flow_date,
                last_flow_date=cmp_res.portfolio_xirr.last_flow_date,
                excluded_funds=cmp_res.portfolio_xirr.excluded_funds,
            ),
            xirr_difference=cmp_res.xirr_difference,
            benchmark_units=str(
                cmp_res.benchmark_units.quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)
            ),
            terminal_nav=str(cmp_res.terminal_nav) if cmp_res.terminal_nav is not None else None,
            terminal_nav_date=(
                cmp_res.terminal_nav_date.isoformat() if cmp_res.terminal_nav_date else None
            ),
            flags=BenchmarkFlagsSchema(
                benchmark_insufficient_units=cmp_res.flags.benchmark_insufficient_units,
                benchmark_history_starts_late=cmp_res.flags.benchmark_history_starts_late,
                nav_gap_days=cmp_res.flags.nav_gap_days,
                nav_gap_count=cmp_res.flags.nav_gap_count,
            ),
        )

    @staticmethod
    async def upsert_fund_cost(
        session: AsyncSession,
        *,
        user_id: UUID,
        scheme_code: int,
        expense_ratio_pct: Decimal,
    ) -> FundCostItemSchema:
        clean_ter = _validate_two_decimal_ter(expense_ratio_pct)
        fund = await FundRepository.get_by_scheme_code(session, scheme_code)
        if fund is None:
            raise FundNotFoundError(f"Fund with scheme code {scheme_code} not found")

        row = await FundCostRepository.upsert(
            session,
            user_id=user_id,
            fund_id=fund.id,
            expense_ratio_pct=clean_ter,
        )
        await session.commit()
        return FundCostItemSchema(
            scheme_code=row.fund.scheme_code,
            fund_name=row.fund.name,
            asset_class=row.fund.asset_class,
            expense_ratio_pct=str(row.expense_ratio_pct),
            updated_at=row.updated_at.isoformat(),
        )

    @staticmethod
    async def list_fund_costs(session: AsyncSession, *, user_id: UUID) -> FundCostListResponse:
        rows = await FundCostRepository.list_by_user(session, user_id)
        return FundCostListResponse(
            items=[
                FundCostItemSchema(
                    scheme_code=r.fund.scheme_code,
                    fund_name=r.fund.name,
                    asset_class=r.fund.asset_class,
                    expense_ratio_pct=str(r.expense_ratio_pct),
                    updated_at=r.updated_at.isoformat(),
                )
                for r in rows
            ],
            note=COST_DRAG_USER_ENTERED_NOTE,
        )

    @staticmethod
    async def delete_fund_cost(
        session: AsyncSession,
        *,
        user_id: UUID,
        scheme_code: int,
    ) -> DeleteFundCostResponse:
        fund = await FundRepository.get_by_scheme_code(session, scheme_code)
        if fund is None:
            raise FundNotFoundError(f"Fund with scheme code {scheme_code} not found")

        deleted = await FundCostRepository.delete_by_user_fund(
            session, user_id=user_id, fund_id=fund.id
        )
        if not deleted:
            raise NotFoundError("No user-entered expense ratio exists for this fund.")
        await session.commit()
        return DeleteFundCostResponse(scheme_code=scheme_code, deleted=True)

    @staticmethod
    async def get_portfolio_cost_drag(
        session: AsyncSession,
        portfolio_id: UUID,
        user_id: UUID,
        clock: dt.datetime,
        *,
        years: int = COST_DRAG_DEFAULT_YEARS,
        gross_return_pct: Decimal = COST_DRAG_DEFAULT_RETURN_PCT,
    ) -> PortfolioCostDragResponse:
        portfolio = await PortfolioRepository.get_by_id(session, portfolio_id, user_id=user_id)
        if portfolio is None:
            raise PortfolioNotFoundError("Portfolio not found")

        if years < 1 or years > COST_DRAG_MAX_YEARS:
            raise CostInputInvalidError(
                f"years must be an integer between 1 and {COST_DRAG_MAX_YEARS}.",
                details={"years": years},
            )
        if (
            not gross_return_pct.is_finite()
            or gross_return_pct < Decimal("0.00")
            or gross_return_pct > Decimal("50.00")
        ):
            raise CostInputInvalidError(
                "gross_return_pct must be between 0.00 and 50.00.",
                details={"gross_return_pct": str(gross_return_pct)},
            )

        today_ist = clock.astimezone(KOLKATA_TZ).date()
        txns = await ValuationRepository.list_transactions_for_portfolios(session, [portfolio_id])
        funds_by_id = {t.fund_id: _to_fund_info(t.fund) for t in txns if t.fund is not None}
        val_res = compute_portfolio_valuation(
            transactions=txns,
            funds_by_id=funds_by_id,
            today_ist=today_ist,
            include_closed=False,
        )

        open_fund_ids = [
            item.fund.id for item in val_res.items if item.current_value > Decimal("0.00")
        ]
        ter_map = await FundCostRepository.get_map_for_user(session, user_id, open_fund_ids)

        pos_inputs = [
            CostDragPositionInput(
                scheme_code=item.scheme_code,
                fund_name=item.fund.name,
                asset_class=item.fund.asset_class,
                current_value=item.current_value,
                expense_ratio_pct=ter_map.get(item.fund.id),
            )
            for item in val_res.items
            if item.current_value > Decimal("0.00")
        ]

        cd_res = compute_portfolio_cost_drag(
            pos_inputs,
            gross_return_pct=gross_return_pct,
            years=years,
        )

        return PortfolioCostDragResponse(
            portfolio_id=str(portfolio_id),
            years=cd_res.years,
            gross_return_pct=str(cd_res.gross_return_pct),
            total_portfolio_value=str(cd_res.total_portfolio_value),
            covered_value=str(cd_res.covered_value),
            weighted_avg_ter_pct=(
                str(cd_res.weighted_avg_ter_pct)
                if cd_res.weighted_avg_ter_pct is not None
                else None
            ),
            total_annual_cost_inr=str(cd_res.total_annual_cost_inr),
            total_projected_drag_inr=str(cd_res.total_projected_drag_inr),
            funds=[
                CostDragFundRowSchema(
                    scheme_code=f.scheme_code,
                    fund_name=f.fund_name,
                    asset_class=f.asset_class,
                    position_value=str(f.position_value),
                    expense_ratio_pct=str(f.expense_ratio_pct)
                    if f.expense_ratio_pct is not None
                    else None,
                    annual_cost_inr=str(f.annual_cost_inr)
                    if f.annual_cost_inr is not None
                    else None,
                    projected_drag_inr=(
                        str(f.projected_drag_inr) if f.projected_drag_inr is not None else None
                    ),
                    has_ter=f.has_ter,
                )
                for f in cd_res.funds
            ],
            missing_ter_funds=[
                MissingTerFundSchema(
                    scheme_code=int(str(m["scheme_code"])),
                    fund_name=str(m["fund_name"]),
                    asset_class=str(m["asset_class"]),
                    position_value=str(m["position_value"]),
                )
                for m in cd_res.missing_ter_funds
            ],
            note=COST_DRAG_USER_ENTERED_NOTE,
        )

    @staticmethod
    async def _run_goal_probability_core(
        session: AsyncSession,
        *,
        user_id: UUID,
        clock: dt.datetime,
        goal_id: UUID | None,
        goal_name: str | None,
        current_value: Decimal,
        monthly_sip: Decimal,
        target_amount: Decimal,
        target_date: dt.date,
        linked_portfolio_ids: list[UUID],
        paths: int,
        seed: int | None,
        assumptions_req: Any,
        mix_req: Any,
    ) -> GoalProbabilityResponse:
        today_ist = clock.astimezone(KOLKATA_TZ).date()
        months = months_remaining(today_ist, target_date)

        if paths < 1 or paths > MC_MAX_PATHS:
            raise ProbabilityInputInvalidError(
                f"paths must be between 1 and {MC_MAX_PATHS}.", details={"paths": paths}
            )
        if months > MC_MAX_MONTHS:
            raise ProbabilityInputInvalidError(f"months cannot exceed {MC_MAX_MONTHS}.")
        if months * paths > MC_MAX_WORK_CELLS:
            raise ProbabilityInputInvalidError(
                f"Simulation work paths*months ({paths * months}) exceeds limit {MC_MAX_WORK_CELLS}."
            )
        if seed is not None and (seed < 0 or seed > 2_147_483_647):
            raise ProbabilityInputInvalidError("seed must be between 0 and 2147483647.")

        if assumptions_req is not None and mix_req is not None:
            raise ProbabilityInputInvalidError(
                "Cannot specify both assumptions and mix overrides at the same time."
            )

        if assumptions_req is not None:
            ret_pct = _validate_finite_decimal(
                assumptions_req.annual_return_pct, "annual_return_pct"
            )
            vol_pct = _validate_finite_decimal(assumptions_req.annual_vol_pct, "annual_vol_pct")
            if ret_pct < Decimal("-99.00") or ret_pct > Decimal("100.00"):
                raise ProbabilityInputInvalidError("annual_return_pct must be between -99 and 100.")
            if vol_pct < Decimal("0.00") or vol_pct > Decimal("100.00"):
                raise ProbabilityInputInvalidError("annual_vol_pct must be between 0 and 100.")
            assumptions = MonteCarloAssumptions(
                annual_return_pct=ret_pct.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP),
                annual_vol_pct=vol_pct.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP),
                source="user_override",
            )
        else:
            class_values: dict[str, Decimal] = {}
            if linked_portfolio_ids:
                txns = await ValuationRepository.list_transactions_for_portfolios(
                    session, linked_portfolio_ids
                )
                by_p: dict[UUID, list[Any]] = {pid: [] for pid in linked_portfolio_ids}
                for t in txns:
                    by_p.setdefault(t.portfolio_id, []).append(t)
                for pid in linked_portfolio_ids:
                    p_txns = by_p.get(pid, [])
                    f_map = {t.fund_id: _to_fund_info(t.fund) for t in p_txns if t.fund is not None}
                    p_val = compute_portfolio_valuation(
                        transactions=p_txns, funds_by_id=f_map, today_ist=today_ist
                    )
                    for item in p_val.items:
                        ac = item.fund.asset_class.lower()
                        class_values[ac] = (
                            class_values.get(ac, Decimal("0.00")) + item.current_value
                        )

            if mix_req is not None:
                eq_pct = _validate_finite_decimal(mix_req.equity_pct, "equity_pct")
                if eq_pct < Decimal("0.00") or eq_pct > Decimal("100.00"):
                    raise ProbabilityInputInvalidError("mix equity_pct must be between 0 and 100.")
                assumptions = derive_default_assumptions(class_values=None, mix_equity_pct=eq_pct)
            else:
                assumptions = derive_default_assumptions(
                    class_values=class_values, mix_equity_pct=None
                )

        sim = simulate_goal_probability(
            current_value=current_value,
            monthly_sip=monthly_sip,
            target_amount=target_amount,
            months=months,
            assumptions=assumptions,
            paths=paths,
            seed=seed,
        )

        return GoalProbabilityResponse(
            goal_id=str(goal_id) if goal_id else None,
            goal_name=goal_name,
            target_amount=str(target_amount.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)),
            target_date=target_date.isoformat(),
            months=sim.months,
            current_value=str(current_value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)),
            monthly_sip=str(monthly_sip.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)),
            probability_pct=str(sim.probability_pct),
            p10=str(sim.p10),
            p50=str(sim.p50),
            p90=str(sim.p90),
            mean=str(sim.mean),
            deterministic_projected_value=str(sim.deterministic_projected_value),
            paths=sim.paths,
            seed=sim.seed,
            assumptions=ProbabilityAssumptionsSchema(
                annual_return_pct=str(sim.assumptions.annual_return_pct),
                annual_vol_pct=str(sim.assumptions.annual_vol_pct),
                source=sim.assumptions.source,
                equity_pct=(
                    str(sim.assumptions.equity_pct)
                    if sim.assumptions.equity_pct is not None
                    else None
                ),
                note=sim.assumptions.note,
            ),
            note=MC_ILLUSTRATIVE_NOTE,
        )

    @staticmethod
    async def get_goal_probability(
        session: AsyncSession,
        goal_id: UUID,
        user_id: UUID,
        clock: dt.datetime,
        payload: GoalProbabilityRequest,
    ) -> GoalProbabilityResponse:
        goal_svc = GoalService(session, clock=lambda: clock)
        detail = await goal_svc.get_goal(goal_id, user_id)
        if detail is None:
            raise GoalNotFoundError("Goal not found")

        linked_pids = [UUID(str(p["id"])) for p in detail["linked_portfolios"]]
        return await InsightsService._run_goal_probability_core(
            session,
            user_id=user_id,
            clock=clock,
            goal_id=goal_id,
            goal_name=str(detail["name"]),
            current_value=Decimal(detail["inputs"]["current_value"]),
            monthly_sip=Decimal(detail["inputs"]["monthly_sip"]),
            target_amount=Decimal(detail["target_amount"]),
            target_date=dt.date.fromisoformat(str(detail["target_date"])),
            linked_portfolio_ids=linked_pids,
            paths=payload.paths,
            seed=payload.seed,
            assumptions_req=payload.assumptions,
            mix_req=payload.mix,
        )

    @staticmethod
    async def preview_goal_probability(
        session: AsyncSession,
        user_id: UUID,
        clock: dt.datetime,
        payload: GoalProbabilityPreviewRequest,
    ) -> GoalProbabilityResponse:
        today_ist = clock.astimezone(KOLKATA_TZ).date()
        if payload.target_amount < GOAL_MIN_AMOUNT or payload.target_amount > GOAL_MAX_AMOUNT:
            raise ProbabilityInputInvalidError("Invalid target_amount range.")
        if payload.manual_current_value < Decimal("0.00") or payload.manual_monthly_sip < Decimal(
            "0.00"
        ):
            raise ProbabilityInputInvalidError("Current value and monthly SIP cannot be negative.")
        if payload.target_date <= today_ist:
            raise GoalInvalidDateError("Target date must be in the future")
        try:
            max_dt = dt.date(today_ist.year + GOAL_MAX_YEARS, today_ist.month, today_ist.day)
        except ValueError:
            max_dt = dt.date(today_ist.year + GOAL_MAX_YEARS, today_ist.month, 28)
        if payload.target_date > max_dt:
            raise GoalInvalidDateError(
                f"Target date cannot exceed {GOAL_MAX_YEARS} years into the future"
            )
        if len(payload.portfolio_ids) > GOAL_MAX_LINKS or len(payload.sip_ids) > GOAL_MAX_LINKS:
            raise ProbabilityInputInvalidError(f"Cannot link more than {GOAL_MAX_LINKS} items.")

        goal_svc = GoalService(session, clock=lambda: clock)
        parsed_pids = [UUID(pid) for pid in payload.portfolio_ids]
        parsed_sids = [UUID(sid) for sid in payload.sip_ids]
        prev = await goal_svc.preview_goal(
            user_id=user_id,
            name="Preview",
            target_amount=payload.target_amount,
            target_date=payload.target_date,
            manual_current_value=payload.manual_current_value,
            manual_monthly_sip=payload.manual_monthly_sip,
            portfolio_ids=parsed_pids or None,
            sip_ids=parsed_sids or None,
        )

        return await InsightsService._run_goal_probability_core(
            session,
            user_id=user_id,
            clock=clock,
            goal_id=None,
            goal_name="Preview",
            current_value=Decimal(prev["inputs"]["current_value"]),
            monthly_sip=Decimal(prev["inputs"]["monthly_sip"]),
            target_amount=Decimal(prev["target_amount"]),
            target_date=dt.date.fromisoformat(str(prev["target_date"])),
            linked_portfolio_ids=parsed_pids,
            paths=payload.paths,
            seed=payload.seed,
            assumptions_req=payload.assumptions,
            mix_req=payload.mix,
        )

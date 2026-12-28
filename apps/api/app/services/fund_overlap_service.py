"""Build portfolio overlap from the latest usable factsheet for each open holding."""

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.repositories.documents import DocumentRepository
from app.schemas.fund_overlap import (
    FundOverlapResponse,
    OverlapDisclosure,
    OverlapFundPair,
    OverlapFundSource,
    OverlapSector,
    OverlapSecurity,
    OverlapSecurityFund,
    OverlapSourceState,
)
from app.services.fund_overlap import (
    DisclosedSecurity,
    ExposurePart,
    FundExposure,
    calculate_exposure,
    extract_disclosed_securities,
)
from app.services.valuation_service import ValuationService


@dataclass
class _Source:
    disclosure: OverlapDisclosure
    status: str
    tables: list[tuple[int, str]] = field(default_factory=list)


def _percent(number: Decimal) -> str:
    return str(number.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def _total_exposure(parts: list[ExposurePart]) -> Decimal:
    return sum((part.portfolio_pct for part in parts), Decimal(0))


def _select_factsheet(
    sources: list[_Source],
) -> tuple[list[DisclosedSecurity], _Source | None]:
    for source in sources:
        if source.status == "ready":
            securities = extract_disclosed_securities(source.tables)
            if securities:
                return securities, source
    waiting = next(
        (source for source in sources if source.status in {"queued", "processing"}), None
    )
    return [], waiting or next(iter(sources), None)


async def get_fund_overlap(
    session: AsyncSession,
    portfolio_id: UUID,
    user_id: UUID,
    clock: datetime,
) -> FundOverlapResponse:
    valuation = await ValuationService.get_portfolio_valuation(
        session, portfolio_id, user_id, clock
    )
    tables = await DocumentRepository.list_factsheet_tables(
        session,
        user_id,
        [item.scheme_code for item in valuation.items],
    )
    by_scheme: dict[int, dict[UUID, _Source]] = defaultdict(dict)
    for code, document_id, title, as_of, status, page, text in tables:
        if document_id not in by_scheme[code]:
            by_scheme[code][document_id] = _Source(
                disclosure=OverlapDisclosure(id=document_id, title=title, as_of_date=as_of),
                status=status,
            )
        if page is not None and text is not None:
            by_scheme[code][document_id].tables.append((page, text))

    funds = []
    sources = []
    for position in valuation.items:
        code = position.scheme_code
        securities, source = _select_factsheet(list(by_scheme[code].values()))
        state: OverlapSourceState
        if securities:
            state = "available"
            funds.append(FundExposure(code, Decimal(position.current_value), securities))
        elif source is None:
            state = "missing"
        elif source.status in {"queued", "processing"}:
            state = "processing"
        else:
            state = "unreadable"
        sources.append(
            OverlapFundSource(
                scheme_code=code,
                fund_name=position.fund.name,
                state=state,
                disclosure=source.disclosure if source else None,
                holdings_weight_pct=_percent(
                    sum((item.weight_pct for item in securities), Decimal(0))
                )
                if securities
                else None,
                estimated_value=position.nav_source == "fallback_cost",
            )
        )

    exposures, sectors, pairs = calculate_exposure(funds, Decimal(valuation.totals.current_value))
    shared = [
        (key, parts)
        for key, parts in exposures.items()
        if len({part.scheme_code for part in parts}) > 1
    ]
    shared.sort(key=lambda pair: (-_total_exposure(pair[1]), pair[0]))
    comparable = len(funds) >= 2

    return FundOverlapResponse(
        valuation_as_of=date.fromisoformat(valuation.as_of) if valuation.as_of else None,
        total_funds=len(valuation.items),
        covered_funds=len(funds),
        recognized_pct=_percent(
            sum((_total_exposure(parts) for parts in exposures.values()), Decimal(0))
        ),
        shared_exposure_pct=_percent(
            sum((_total_exposure(parts) for _, parts in shared), Decimal(0))
        )
        if comparable
        else None,
        shared_security_count=len(shared) if comparable else None,
        sector_coverage_pct=_percent(sum((value for _, value in sectors), Decimal(0))),
        sources=sources,
        securities=[
            OverlapSecurity(
                name=max(parts, key=lambda part: part.portfolio_pct).security.name,
                isin=key.removeprefix("isin:") if key.startswith("isin:") else None,
                portfolio_pct=_percent(_total_exposure(parts)),
                funds=[
                    OverlapSecurityFund(
                        scheme_code=part.scheme_code,
                        weight_pct=_percent(part.security.weight_pct),
                        page=part.security.page,
                    )
                    for part in parts
                ],
            )
            for key, parts in shared[:25]
        ],
        sectors=[
            OverlapSector(name=name, portfolio_pct=_percent(value)) for name, value in sectors[:12]
        ],
        fund_pairs=[
            OverlapFundPair(
                first_code=pair.first_code,
                second_code=pair.second_code,
                shared_count=pair.shared_count,
                overlap_pct=_percent(pair.overlap_pct),
            )
            for pair in pairs[:10]
        ],
    )

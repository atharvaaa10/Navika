"""Extract disclosed securities and measure overlap without assuming undisclosed weights."""

import re
import unicodedata
from collections import Counter, defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, replace
from decimal import Decimal

HUNDRED = Decimal(100)
_WEIGHT = re.compile(r"\d{1,3}(?:\.\d{1,8})?\s*%?")
_ISIN = re.compile(r"[A-Z]{2}[A-Z0-9]{9}[0-9]")
_TOTAL_OR_CASH = re.compile(
    r"^(?:(?:grand |sub |portfolio )?total\b|subtotal\b|cash\b|net assets?\b|"
    r"(?:net )?current assets?\b|(?:treps|triparty repo)\b|"
    r"(?:listed|unlisted|equity|debt|derivatives?)(?:$| and | related | instruments?$| exposure$))"
)
_SECURITY_HEADERS = {
    "holding",
    "holdings",
    "company",
    "company name",
    "name of company",
    "name of the company",
    "instrument",
    "instrument name",
    "name of instrument",
    "name of instruments",
    "name of the instrument",
    "security",
    "security name",
    "name of security",
    "name of securities",
    "name of the security",
    "issuer",
    "issuer name",
    "name of issuer",
    "name of the issuer",
    "name of the issuer instrument",
    "name of security issuer",
    "name of the instrument issuer",
    "name of the instrument s",
    "stock",
    "stock name",
}
_SECTOR_HEADERS = {
    "sector",
    "sector name",
    "industry",
    "industry name",
    "industry classification",
    "sector industry",
}
_WEIGHT_HEADERS = {
    "weight",
    "weightage",
    "portfolio weight",
    "portfolio weightage",
    "portfolio allocation",
    "allocation",
    "pct of nav",
    "pct to nav",
    "pct net assets",
    "pct of net assets",
    "pct to net assets",
    "pct age to nav",
    "pct of net asset value",
    "pct to net asset value",
    "pct to net asset",
    "pct of total net assets",
    "pct to total net assets",
    "pct of aum",
    "pct to aum",
    "pct nav",
    "pct of portfolio",
    "pct allocation",
    "percentage of nav",
    "percentage to nav",
    "percentage of net assets",
    "percentage to net assets",
}


@dataclass(frozen=True)
class DisclosedSecurity:
    name: str
    isin: str | None
    sector: str | None
    weight_pct: Decimal
    page: int


def _words(text: str) -> str:
    normalized = unicodedata.normalize("NFKC", text).casefold()
    return " ".join(re.sub(r"[^\w]+", " ", normalized.replace("_", " ")).split())


def security_name_key(name: str) -> str:
    return re.sub(r"\s+(?:ltd|limited)$", "", _words(name.replace("&", " and ")))


def security_keys(securities: Iterable[DisclosedSecurity]) -> dict[DisclosedSecurity, str]:
    """Match ISINs first and use identical normalized names where unambiguous."""
    items = list(securities)
    isins_by_name: dict[str, set[str]] = defaultdict(set)
    for item in items:
        if item.isin:
            isins_by_name[security_name_key(item.name)].add(item.isin)

    keys = {}
    for item in items:
        name = security_name_key(item.name)
        matches = isins_by_name.get(name, set())
        if item.isin:
            keys[item] = f"isin:{item.isin}"
        elif len(matches) == 1:
            keys[item] = f"isin:{next(iter(matches))}"
        else:
            keys[item] = f"{'ambiguous' if matches else 'name'}:{name}"
    return keys


def _parse_table(page: int, content: str) -> list[DisclosedSecurity]:
    rows = [[cell.strip() for cell in line.split("|")] for line in content.splitlines()]
    for row_index, row in enumerate(rows[:4]):
        headers = [_words(cell.replace("%", " pct ")) for cell in row]
        name_index = next(
            (i for i, label in enumerate(headers) if label in _SECURITY_HEADERS), None
        )
        weight_index = next(
            (
                i
                for i, label in enumerate(headers)
                if label in _WEIGHT_HEADERS or label.removesuffix(" pct") in _WEIGHT_HEADERS
            ),
            None,
        )
        if name_index is not None and weight_index is not None:
            body_start = row_index + 1
            break
    else:
        return []

    sector_index = next((i for i, label in enumerate(headers) if label in _SECTOR_HEADERS), None)
    isin_index = next(
        (i for i, label in enumerate(headers) if label in {"isin", "isin code", "isin no"}), None
    )
    securities = []
    for fields in rows[body_start:]:
        if len(fields) != len(headers):
            continue
        name = " ".join(fields[name_index].strip("*#†‡ ").split())
        normalized_name = security_name_key(name)
        weight_text = fields[weight_index].strip("*#†‡ ")
        if (
            not normalized_name
            or _TOTAL_OR_CASH.match(normalized_name)
            or not _WEIGHT.fullmatch(weight_text)
        ):
            continue
        weight = Decimal(weight_text.removesuffix("%").strip())
        if not 0 < weight <= HUNDRED:
            continue
        candidate_isin = fields[isin_index].upper() if isin_index is not None else ""
        sector = fields[sector_index] if sector_index is not None else ""
        securities.append(
            DisclosedSecurity(
                name=name,
                isin=candidate_isin if _ISIN.fullmatch(candidate_isin) else None,
                sector=sector
                if _words(sector) not in {"", "na", "n a", "not applicable"}
                else None,
                weight_pct=weight,
                page=page,
            )
        )
    return securities


def extract_disclosed_securities(tables: Iterable[tuple[int, str]]) -> list[DisclosedSecurity]:
    """Deduplicate repeated table rows and omit conflicted weights within a disclosure."""
    securities = [item for page, content in tables for item in _parse_table(page, content)]
    keys = security_keys(securities)
    rows_by_key: dict[str, list[DisclosedSecurity]] = defaultdict(list)
    for item in securities:
        rows_by_key[keys[item]].append(item)

    result = []
    for rows in rows_by_key.values():
        if len({item.weight_pct for item in rows}) != 1:
            continue
        first = rows[0]
        sectors = {_words(item.sector): item.sector for item in rows if item.sector}
        result.append(
            replace(
                first,
                isin=next((item.isin for item in rows if item.isin), None),
                sector=next(iter(sectors.values())) if len(sectors) == 1 else None,
            )
        )

    total = sum((item.weight_pct for item in result), Decimal(0))
    if total > Decimal("100.25"):
        return []  # Often multiple schemes supplied as a single document.
    if total > HUNDRED:
        return [replace(item, weight_pct=item.weight_pct * HUNDRED / total) for item in result]
    return result


@dataclass(frozen=True)
class FundExposure:
    scheme_code: int
    position_value: Decimal
    securities: list[DisclosedSecurity]


@dataclass(frozen=True)
class ExposurePart:
    scheme_code: int
    security: DisclosedSecurity
    portfolio_pct: Decimal


@dataclass(frozen=True)
class PairOverlap:
    first_code: int
    second_code: int
    shared_count: int
    overlap_pct: Decimal


def calculate_exposure(
    funds: list[FundExposure],
    portfolio_value: Decimal,
) -> tuple[dict[str, list[ExposurePart]], list[tuple[str, Decimal]], list[PairOverlap]]:
    """Calculate portfolio-weighted exposures and pairwise sums of the smaller weights."""
    keys = security_keys(item for fund in funds for item in fund.securities)
    exposures: dict[str, list[ExposurePart]] = defaultdict(list)
    sector_weights: dict[str, Decimal] = defaultdict(Decimal)
    sector_labels: dict[str, str] = {}
    pair_counts: Counter[tuple[int, int]] = Counter()
    pair_weights: dict[tuple[int, int], Decimal] = defaultdict(Decimal)
    for fund in sorted(funds, key=lambda fund: fund.scheme_code):
        fund_rows: dict[str, list[DisclosedSecurity]] = defaultdict(list)
        for security in fund.securities:
            key = keys[security]
            if key.startswith("ambiguous:"):
                key = f"{key}:{fund.scheme_code}"
            fund_rows[key].append(security)
        for key, rows in fund_rows.items():
            if len({item.weight_pct for item in rows}) != 1:
                continue
            security = rows[0]
            percent = (
                security.weight_pct * fund.position_value / portfolio_value
                if portfolio_value
                else Decimal(0)
            )
            exposures[key].append(ExposurePart(fund.scheme_code, security, percent))
            if security.sector:
                sector = _words(security.sector)
                sector_labels.setdefault(sector, security.sector)
                sector_weights[sector] += percent

    for parts in exposures.values():
        for index, first in enumerate(parts):
            for second in parts[index + 1 :]:
                if first.scheme_code != second.scheme_code:
                    pair = (first.scheme_code, second.scheme_code)
                    pair_counts[pair] += 1
                    pair_weights[pair] += min(first.security.weight_pct, second.security.weight_pct)

    pairs = [
        PairOverlap(a, b, count, pair_weights[(a, b)]) for (a, b), count in pair_counts.items()
    ]
    pairs.sort(key=lambda pair: (-pair.overlap_pct, pair.first_code, pair.second_code))
    sectors = [
        (sector_labels[key], weight)
        for key, weight in sorted(sector_weights.items(), key=lambda item: (-item[1], item[0]))
    ]
    return exposures, sectors, pairs

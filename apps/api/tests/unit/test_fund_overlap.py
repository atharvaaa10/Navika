from decimal import Decimal

from app.services.fund_overlap import FundExposure, calculate_exposure, extract_disclosed_securities


def test_deduplicates_repeated_tables_and_drops_mixed_scheme_or_conflicting_weights() -> None:
    table = "Company Name | Weight (%)\nHarbor Bank | 12\nChart Systems | 17\nGrand Total | 29"
    other = "Company Name | Weight (%)\nHarbor Bank | 15"
    rows = extract_disclosed_securities([(1, table), (2, table), (2, other)])
    assert [(row.name, row.weight_pct, row.page) for row in rows] == [
        ("Chart Systems", Decimal("17"), 1)
    ]
    assert not extract_disclosed_securities([(1, "Company | % to NAV\nOne Co | 60\nTwo Co | 41")])
    assert not extract_disclosed_securities([(1, "Sector | Weight (%)\nFinancial Services | 60")])


def test_does_not_merge_ambiguous_names_with_distinct_isins() -> None:
    names = "Holding | ISIN | Weight (%)\nHarbor Bank | {} | 20"
    funds = [
        FundExposure(code, Decimal("100"), extract_disclosed_securities([(1, names.format(isin))]))
        for code, isin in [(1, "INE000A01001"), (2, "INE000A01002"), (3, ""), (4, "")]
    ]
    exposures, _, pairs = calculate_exposure(funds, Decimal("400"))
    assert len(exposures) == 4
    assert pairs == []

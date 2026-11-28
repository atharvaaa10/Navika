"""Shared synthetic fund definitions for fixture generation and integration tests.

Used by:
- apps/api/scripts/generate_import_fixtures.py
- apps/api/tests/integration/test_imports_api.py
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class SyntheticFund:
    scheme_code: int
    name: str
    isin_growth: str | None
    isin_reinvest: str | None
    asset_class: str
    sub_category: str
    is_active: bool = True
    nav: str = "50.00"


# Canonical funds used in Phase 4 tests and fixtures
SYNTHETIC_PPFC = SyntheticFund(
    scheme_code=122639,
    name="Parag Parikh Flexi Cap Fund - Direct Plan - Growth",
    isin_growth="INF879O01018",
    isin_reinvest="INF879O01026",
    asset_class="equity",
    sub_category="flexi-cap",
    is_active=True,
    nav="50.00",
)

SYNTHETIC_ISIN_FUND_A = SyntheticFund(
    scheme_code=999001,
    name="FolioPilot Synthetic Growth Fund A",
    isin_growth="INF999001018",
    isin_reinvest="INF999001026",
    asset_class="equity",
    sub_category="flexi-cap",
    is_active=True,
    nav="100.00",
)

SYNTHETIC_ISIN_FUND_B = SyntheticFund(
    scheme_code=999002,
    name="FolioPilot Synthetic Bluechip Fund B",
    isin_growth="INF999002016",
    isin_reinvest="INF999002024",
    asset_class="equity",
    sub_category="large-cap",
    is_active=True,
    nav="200.00",
)

SYNTHETIC_INACTIVE_FUND = SyntheticFund(
    scheme_code=999003,
    name="FolioPilot Synthetic Inactive Fund C",
    isin_growth="INF999003014",
    isin_reinvest="INF999003022",
    asset_class="debt",
    sub_category="liquid",
    is_active=False,
    nav="10.00",
)

SYNTHETIC_AMBIGUOUS_FUND_1 = SyntheticFund(
    scheme_code=999004,
    name="FolioPilot Synthetic Shared ISIN Fund 1",
    isin_growth="INF999999999",
    isin_reinvest=None,
    asset_class="equity",
    sub_category="index",
    is_active=True,
    nav="30.00",
)

SYNTHETIC_AMBIGUOUS_FUND_2 = SyntheticFund(
    scheme_code=999005,
    name="FolioPilot Synthetic Shared ISIN Fund 2",
    isin_growth="INF999999999",
    isin_reinvest=None,
    asset_class="equity",
    sub_category="index",
    is_active=True,
    nav="40.00",
)

SYNTHETIC_VALUATION_FUND = SyntheticFund(
    scheme_code=999101,
    name="FolioPilot Synthetic Valuation Fund",
    isin_growth="INF999101018",
    isin_reinvest="INF999101026",
    asset_class="equity",
    sub_category="flexi-cap",
    is_active=True,
    nav="115.5000",
)

SYNTHETIC_DEBT_FUND = SyntheticFund(
    scheme_code=999102,
    name="FolioPilot Synthetic Debt Fund",
    isin_growth="INF999102016",
    isin_reinvest="INF999102024",
    asset_class="debt",
    sub_category="short-duration",
    is_active=True,
    nav="25.0000",
)

ALL_SYNTHETIC_FUNDS: list[SyntheticFund] = [
    SYNTHETIC_PPFC,
    SYNTHETIC_ISIN_FUND_A,
    SYNTHETIC_ISIN_FUND_B,
    SYNTHETIC_INACTIVE_FUND,
    SYNTHETIC_AMBIGUOUS_FUND_1,
    SYNTHETIC_AMBIGUOUS_FUND_2,
    SYNTHETIC_VALUATION_FUND,
    SYNTHETIC_DEBT_FUND,
]

# Phase 9 Evaluation Synthetic Funds (all latest_nav_date 2027-01-01, plan direct, option growth)
SYNTHETIC_BALANCED_FUND = SyntheticFund(
    scheme_code=999103,
    name="FolioPilot Synthetic Balanced Fund",
    isin_growth="INF999103014",
    isin_reinvest="INF999103022",
    asset_class="hybrid",
    sub_category="balanced-advantage",
    is_active=True,
    nav="45.0000",
)

EVAL_LARGE_CAP_FUND = SyntheticFund(
    scheme_code=999201,
    name="Eval Large Cap Fund",
    isin_growth="INF999201016",
    isin_reinvest=None,
    asset_class="equity",
    sub_category="large-cap",
    is_active=True,
    nav="100.0000",
)

EVAL_SMALL_CAP_FUND = SyntheticFund(
    scheme_code=999202,
    name="Eval Small Cap Fund",
    isin_growth="INF999202014",
    isin_reinvest=None,
    asset_class="equity",
    sub_category="small-cap",
    is_active=True,
    nav="100.0000",
)

EVAL_LIQUID_FUND = SyntheticFund(
    scheme_code=999203,
    name="Eval Liquid Fund",
    isin_growth="INF999203012",
    isin_reinvest=None,
    asset_class="debt",
    sub_category="liquid",
    is_active=True,
    nav="100.0000",
)

EVAL_GOLD_ETF = SyntheticFund(
    scheme_code=999204,
    name="Eval Gold ETF",
    isin_growth="INF999204010",
    isin_reinvest=None,
    asset_class="gold",
    sub_category="gold-etf",
    is_active=True,
    nav="100.0000",
)

EVAL_FLEXI_FUND = SyntheticFund(
    scheme_code=999205,
    name="Eval Flexi Fund",
    isin_growth="INF999205017",
    isin_reinvest=None,
    asset_class="equity",
    sub_category="flexi-cap",
    is_active=True,
    nav="80.0000",
)

EVAL_ADDITIONAL_FUNDS: list[SyntheticFund] = [
    SYNTHETIC_BALANCED_FUND,
    EVAL_LARGE_CAP_FUND,
    EVAL_SMALL_CAP_FUND,
    EVAL_LIQUID_FUND,
    EVAL_GOLD_ETF,
    EVAL_FLEXI_FUND,
]

ALL_EVAL_SYNTHETIC_FUNDS: list[SyntheticFund] = [
    *ALL_SYNTHETIC_FUNDS,
    *EVAL_ADDITIONAL_FUNDS,
]

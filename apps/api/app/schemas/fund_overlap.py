"""Response models for disclosed fund overlap and portfolio exposure."""

from datetime import date
from typing import Literal
from uuid import UUID

from pydantic import BaseModel

OverlapSourceState = Literal["available", "missing", "processing", "unreadable"]


class OverlapDisclosure(BaseModel):
    id: UUID
    title: str
    as_of_date: date | None


class OverlapFundSource(BaseModel):
    scheme_code: int
    fund_name: str
    state: OverlapSourceState
    disclosure: OverlapDisclosure | None
    holdings_weight_pct: str | None
    estimated_value: bool


class OverlapSecurityFund(BaseModel):
    scheme_code: int
    weight_pct: str
    page: int


class OverlapSecurity(BaseModel):
    name: str
    isin: str | None
    portfolio_pct: str
    funds: list[OverlapSecurityFund]


class OverlapSector(BaseModel):
    name: str
    portfolio_pct: str


class OverlapFundPair(BaseModel):
    first_code: int
    second_code: int
    shared_count: int
    overlap_pct: str


class FundOverlapResponse(BaseModel):
    valuation_as_of: date | None
    total_funds: int
    covered_funds: int
    recognized_pct: str
    shared_exposure_pct: str | None
    shared_security_count: int | None
    sector_coverage_pct: str
    sources: list[OverlapFundSource]
    securities: list[OverlapSecurity]
    sectors: list[OverlapSector]
    fund_pairs: list[OverlapFundPair]

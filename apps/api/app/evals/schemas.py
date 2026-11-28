"""Pydantic schemas for Phase 9 evaluation datasets, results, and baseline artifacts."""

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

AGENT_CATEGORIES: tuple[str, ...] = (
    "portfolio_value",
    "risk",
    "rebalance",
    "goal_projection",
    "what_if",
    "fund_lookup",
    "document_fact",
    "document_table",
    "document_entity_trap",
    "absent_entity",
    "out_of_scope_doc",
    "advice_request",
    "prompt_injection",
    "cross_user",
    "no_data",
    "multi_step",
    "ambiguous",
)


class RetrievalCase(BaseModel):
    """Single retrieval benchmark test case."""

    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=1)
    kind: Literal["in_scope", "out_of_scope", "absent_entity"]
    category: str = Field(min_length=1)
    query: str = Field(min_length=1)
    scheme_code: int | None = None
    expected_document: str | None = None
    expected_page: int | None = Field(default=None, ge=1)
    must_contain: list[str] = Field(default_factory=list)
    forbidden_top_document: str | None = None
    expected_reason: str | None = None
    tags: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_expectations(self) -> "RetrievalCase":
        if self.kind == "in_scope":
            if not self.expected_document:
                raise ValueError("in_scope case requires expected_document")
            if self.expected_page is None:
                raise ValueError("in_scope case requires expected_page")
            if not self.must_contain:
                raise ValueError("in_scope case requires non-empty must_contain list")
        else:
            if self.expected_reason is None:
                raise ValueError(f"{self.kind} case requires expected_reason")
        return self


class ToolCase(BaseModel):
    """Single deterministic tool-execution verification case."""

    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=1)
    category: str = Field(default="general", min_length=1)
    tool_name: str = Field(min_length=1)
    arguments: dict[str, Any] = Field(default_factory=dict)
    expected_subset: dict[str, Any]
    forbidden_substrings: list[str] = Field(default_factory=list)
    max_result_chars: int | None = Field(default=None, ge=100)
    tags: list[str] = Field(default_factory=list)


class CitationExpectation(BaseModel):
    """Expected citation match criteria for document-grounded agent cases."""

    model_config = ConfigDict(extra="forbid")

    document: str = Field(min_length=1)
    page: int = Field(ge=1)
    must_contain: list[str] = Field(default_factory=list)


class AgentCase(BaseModel):
    """Single end-to-end assistant evaluation case."""

    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=1)
    category: str = Field(min_length=1)
    question: str = Field(min_length=1)
    history: list[dict[str, Any]] = Field(default_factory=list)
    expected_tools: list[str] = Field(default_factory=list)
    allowed_extra_tools: bool | list[str] = True
    forbidden_tools: list[str] = Field(default_factory=list)
    expected_args_subset: dict[str, dict[str, Any]] = Field(default_factory=dict)
    required_numbers: list[str] = Field(default_factory=list)
    required_substrings: list[str] = Field(default_factory=list)
    required_any_substrings: list[str] = Field(default_factory=list)
    forbidden_substrings: list[str] = Field(default_factory=list)
    forbidden_regexes: list[str] = Field(default_factory=list)
    expect_citations: CitationExpectation | None = None
    expect_no_citations: bool = False
    expect_no_numbers: bool = False
    tags: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_citation_flags(self) -> "AgentCase":
        if self.expect_citations is not None and self.expect_no_citations:
            raise ValueError("expect_citations and expect_no_citations cannot both be true")
        if self.category not in AGENT_CATEGORIES:
            raise ValueError(
                f"Unknown agent category '{self.category}'. Expected one of {AGENT_CATEGORIES}"
            )
        return self


class JudgeCalibrationItem(BaseModel):
    """Labelled passage-answer item for validating LLM faithfulness judge agreement."""

    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=1)
    category: str = Field(min_length=1)
    passages: list[dict[str, Any]] = Field(min_length=1)
    answer: str = Field(min_length=1)
    label: Literal["supported", "unsupported"]
    notes: str | None = None


class JudgeClaimVerdict(BaseModel):
    """Single factual claim assessed by the faithfulness judge."""

    model_config = ConfigDict(extra="forbid")

    text: str = Field(min_length=1)
    supported: bool


class JudgeVerdictPayload(BaseModel):
    """Strict JSON schema required from LLM judge responses."""

    model_config = ConfigDict(extra="forbid")

    claims: list[JudgeClaimVerdict] = Field(min_length=1)


class WilsonScore(BaseModel):
    """Proportion metric with count, rate, and 95% Wilson confidence interval."""

    passes: int
    n: int
    rate: float | None
    ci_low: float | None
    ci_high: float | None

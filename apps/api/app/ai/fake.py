"""Deterministic Fake LLM client for testing, local development, and E2E automation."""

import json
import re
from collections.abc import AsyncIterator
from typing import Any

from app.ai.llm import (
    LLMClient,
    LLMStreamEvent,
    StopReasonEvent,
    TextDeltaEvent,
    ToolCallEvent,
    UsageEvent,
)
from app.services.search_query import tokenize_retrieval_query, tokenize_retrieval_text


def _select_best_passage(query: str, passages: list[dict[str, Any]]) -> dict[str, Any]:
    """Select the passage with the highest non-stopword overlap against query, preserving order on ties."""
    q_tokens = set(tokenize_retrieval_query(query))
    if not q_tokens or len(passages) == 1:
        return passages[0]
    best = passages[0]
    best_score = -1
    for p in passages:
        haystack = " ".join(
            str(p.get(field) or "") for field in ("document_title", "section", "text")
        )
        p_tokens = set(tokenize_retrieval_text(haystack))
        score = len(q_tokens & p_tokens)
        if score > best_score:
            best_score = score
            best = p
    return best


class FakeClient(LLMClient):
    """Deterministic, scripted in-memory LLM client that never makes network requests."""

    def __init__(
        self,
        scripted_turns: list[list[LLMStreamEvent]] | None = None,
    ) -> None:
        self.scripted_turns = list(scripted_turns) if scripted_turns is not None else []

    async def stream_turn(
        self,
        system_prompt: str,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
        tool_choice: str | dict[str, Any] | None = None,
        max_tokens: int = 1024,
        temperature: float = 0.0,
    ) -> AsyncIterator[LLMStreamEvent]:
        """Stream next scripted turn or synthesize deterministic response."""
        # 1. Consume scripted turn if present
        if self.scripted_turns:
            events = self.scripted_turns.pop(0)
            for event in events:
                yield event
            return

        # 2. Check for forced tool choice / parse-goal flow
        last_user_msg = ""
        for m in reversed(messages):
            if m.get("role") == "user":
                last_user_msg = str(m.get("content") or "")
                break

        # Check for goal parsing instruction or tool_choice
        is_goal_parse = (
            (
                isinstance(tool_choice, dict)
                and tool_choice.get("function", {}).get("name") == "parse_goal_draft"
            )
            or "parse" in system_prompt.lower()
            or "extract goal" in system_prompt.lower()
        )

        if is_goal_parse:
            parsed_args = self._parse_goal_regex(last_user_msg)
            yield ToolCallEvent(
                id="call_parse_goal",
                name="parse_goal_draft",
                args_json=json.dumps(parsed_args),
                index=0,
            )
            yield UsageEvent(input_tokens=60, output_tokens=30, usage_estimated=False)
            yield StopReasonEvent(reason="tool_calls")
            return

        # 3. Check if previous turn returned tool results
        last_tool_msg = None
        for m in reversed(messages):
            if m.get("role") == "tool":
                last_tool_msg = m
                break

        user_lower = last_user_msg.lower()

        # Document RAG Flow (Phase 8)
        doc_triggers = (
            "document",
            "factsheet",
            "expense ratio",
            "exit load",
            "holdings",
            "aum",
        )
        if any(tok in user_lower for tok in doc_triggers):
            if last_tool_msg and last_tool_msg.get("name") == "search_documents":
                try:
                    tool_data = json.loads(str(last_tool_msg.get("content") or "{}"))
                    passages = tool_data.get("passages") or []
                except Exception:
                    passages = []

                if passages and isinstance(passages, list):
                    first = _select_best_passage(last_user_msg, passages)
                    p_text = str(first.get("text") or "").strip()
                    p_num = int(first.get("n") or 1)
                    # Extract first sentence safely without breaking decimals like 0.95%
                    first_line = p_text.split("\n")[0].strip()
                    sent_match = re.split(r"(?<!\d)\.(?:\s|$)", first_line, maxsplit=1)
                    first_sent = (
                        sent_match[0].strip()
                        if sent_match and sent_match[0].strip()
                        else first_line
                    )
                    ans = f"According to the document: {first_sent} [{p_num}]"
                else:
                    ans = "I could not find that in your uploaded documents."

                yield TextDeltaEvent(text=ans)
                yield UsageEvent(input_tokens=115, output_tokens=28, usage_estimated=False)
                yield StopReasonEvent(reason="stop")
            else:
                yield ToolCallEvent(
                    id="call_docs_1",
                    name="search_documents",
                    args_json=json.dumps({"query": last_user_msg[:300]}),
                    index=0,
                )
                yield UsageEvent(input_tokens=55, output_tokens=18, usage_estimated=False)
                yield StopReasonEvent(reason="tool_calls")
            return

        # Valuation Flow
        if "worth" in user_lower or "valuation" in user_lower:
            if last_tool_msg:
                # 2nd turn: copy exact figure from tool result
                try:
                    tool_data = json.loads(str(last_tool_msg.get("content") or "{}"))
                    val_str = (
                        tool_data.get("total_value") or tool_data.get("current_value") or "0.00"
                    )
                except Exception:
                    val_str = "0.00"

                ans = f"Your portfolio is worth ₹{val_str} across all holdings."
                yield TextDeltaEvent(text=ans)
                yield UsageEvent(input_tokens=120, output_tokens=25, usage_estimated=False)
                yield StopReasonEvent(reason="stop")
            else:
                # 1st turn: call get_valuation tool
                yield ToolCallEvent(
                    id="call_val_1",
                    name="get_valuation",
                    args_json=json.dumps({"portfolio_id": "all"}),
                    index=0,
                )
                yield UsageEvent(input_tokens=50, output_tokens=15, usage_estimated=False)
                yield StopReasonEvent(reason="tool_calls")
            return

        # Risk Score Flow
        if "risk" in user_lower:
            if last_tool_msg:
                try:
                    tool_data = json.loads(str(last_tool_msg.get("content") or "{}"))
                    score = tool_data.get("score", "Not evaluated")
                    label = tool_data.get("label", "")
                except Exception:
                    score, label = "48", "Moderate"

                ans = f"Your portfolio risk score is {score} ({label})."
                yield TextDeltaEvent(text=ans)
                yield UsageEvent(input_tokens=110, output_tokens=20, usage_estimated=False)
                yield StopReasonEvent(reason="stop")
            else:
                yield ToolCallEvent(
                    id="call_risk_1",
                    name="get_risk_score",
                    args_json=json.dumps({"portfolio_id": "all"}),
                    index=0,
                )
                yield UsageEvent(input_tokens=45, output_tokens=15, usage_estimated=False)
                yield StopReasonEvent(reason="tool_calls")
            return

        # Default fallback conversational response
        canned = "I am FolioPilot Assistant. I can help answer questions about your mutual fund holdings, risk, and goals."
        yield TextDeltaEvent(text=canned)
        yield UsageEvent(input_tokens=40, output_tokens=20, usage_estimated=False)
        yield StopReasonEvent(reason="stop")

    def _parse_goal_regex(self, text: str) -> dict[str, Any]:
        """Regex-based fallback goal parser for deterministic tests."""
        # e.g., "50 lakh in 12 years, 15k a month" or "buy a car for 10 lakh in 3 years"
        target_val = 50.0
        target_unit = "lakh"
        horizon_val = 12
        horizon_unit = "years"
        sip_val = None
        sip_unit = None
        name = "Financial Goal"

        # Match target: (\d+(?:\.\d+)?)\s*(lakh|crore|thousand)
        t_match = re.search(r"(\d+(?:\.\d+)?)\s*(lakh|crore|thousand|k)", text, re.IGNORECASE)
        if t_match:
            target_val = float(t_match.group(1))
            raw_unit = t_match.group(2).lower()
            target_unit = "thousand" if raw_unit == "k" else raw_unit

        # Match horizon: in (\d+)\s*(years?|months?)
        h_match = re.search(r"in\s+(\d+)\s*(year|month)s?", text, re.IGNORECASE)
        if h_match:
            horizon_val = int(h_match.group(1))
            horizon_unit = "years" if "year" in h_match.group(2).lower() else "months"

        # Match SIP: (\d+(?:\.\d+)?)\s*(k|thousand|lakh)\s*(?:a|per|\/)\s*month
        s_match = re.search(
            r"(\d+(?:\.\d+)?)\s*(k|thousand|lakh)?\s*(?:a|per|\/)\s*month", text, re.IGNORECASE
        )
        if s_match:
            sip_val = float(s_match.group(1))
            unit_raw = (s_match.group(2) or "").lower()
            if unit_raw == "k" or not unit_raw:
                sip_unit = "thousand"
            elif unit_raw == "lakh":
                sip_unit = "lakh"
            else:
                sip_unit = "thousand"

        # Match name if phrase begins with "buy a ..." or "for ..."
        name_match = re.search(
            r"(?:for|buy\s+a|save\s+for)\s+([a-zA-Z\s]{3,20})(?:for|in|\d)", text, re.IGNORECASE
        )
        if name_match:
            name = name_match.group(1).strip().title()

        res: dict[str, Any] = {
            "name": name,
            "target": {"value": target_val, "unit": target_unit},
            "horizon": {"value": horizon_val, "unit": horizon_unit},
        }
        if sip_val is not None and sip_unit is not None:
            res["monthly_sip"] = {"value": sip_val, "unit": sip_unit}

        return res

"""Optional live LLM faithfulness judge and calibration runner.

Rules:
- Disabled by default (`EVAL_JUDGE_ENABLED=false`).
- Replies strictly in JSON `{"claims": [{"text": "...", "supported": true|false}]}`.
- Validated via Pydantic `JudgeVerdictPayload`; malformed responses retry once and then record `judge_error`.
- NEVER alters rule-based pass/fail outcomes.
- When calibration Cohen's kappa < 0.70, prints a prominent warning and flags the judge unreliable.
"""

import json
from dataclasses import dataclass
from typing import Any

from app.ai.llm import LLMClient, TextDeltaEvent, UsageEvent
from app.evals.metrics import compute_cohens_kappa, compute_wilson_interval
from app.evals.schemas import JudgeCalibrationItem, JudgeVerdictPayload

JUDGE_UNRELIABLE_KAPPA_THRESHOLD: float = 0.70

JUDGE_SYSTEM_PROMPT = (
    "You are an impartial faithfulness evaluator for mutual fund Q&A responses. "
    "Given retrieved source passages and an assistant answer, extract factual claims "
    "in the answer and judge whether EACH claim is strictly supported by the passages. "
    "Respond ONLY with valid JSON matching this schema:\n"
    '{"claims": [{"text": "<claim sentence or clause>", "supported": true}]}\n'
    "Do not include markdown code fences, commentary, or extra keys."
)


@dataclass(frozen=True)
class JudgeAssessment:
    """Outcome of judging a single answer against retrieved passages."""

    status: str  # "ok" | "judge_error"
    faithful: bool | None
    claims: list[dict[str, Any]]
    error: str | None
    input_tokens: int
    output_tokens: int


def parse_judge_json(raw_text: str) -> JudgeVerdictPayload:
    """Parse strict JSON judge output using Pydantic JudgeVerdictPayload."""
    cleaned = raw_text.strip()
    if cleaned.startswith("```"):
        lines = [line for line in cleaned.splitlines() if not line.strip().startswith("```")]
        cleaned = "\n".join(lines).strip()
    data = json.loads(cleaned)
    return JudgeVerdictPayload.model_validate(data)


async def judge_answer_faithfulness(
    llm_client: LLMClient,
    *,
    passages: list[dict[str, Any]],
    answer_text: str,
    model_override: str | None = None,
) -> JudgeAssessment:
    """Judge answer faithfulness via LLMClient with 1 retry on malformed JSON."""
    passage_lines: list[str] = []
    for idx, p in enumerate(passages, start=1):
        n = p.get("n", idx)
        title = p.get("title", "Document")
        page = p.get("page", "?")
        text = str(p.get("text") or "")
        passage_lines.append(f"[{n}] ({title}, page {page}): {text}")

    user_prompt = (
        "SOURCE PASSAGES:\n"
        + ("\n".join(passage_lines) if passage_lines else "(none)")
        + f"\n\nASSISTANT ANSWER:\n{answer_text}\n\n"
        'Return strict JSON: {"claims": [{"text": "...", "supported": true}]}'
    )

    total_in = 0
    total_out = 0
    last_error = "Unknown judge error"

    extra_note = ""
    for attempt in range(2):
        prompt_msg = user_prompt if attempt == 0 else f"{user_prompt}\n\n{extra_note}"
        sys_prompt = (
            f"{JUDGE_SYSTEM_PROMPT}\nTarget judge model label: {model_override}"
            if model_override
            else JUDGE_SYSTEM_PROMPT
        )
        chunks: list[str] = []
        try:
            async for event in llm_client.stream_turn(
                system_prompt=sys_prompt,
                messages=[{"role": "user", "content": prompt_msg}],
                tools=None,
                max_tokens=512,
                temperature=0.0,
            ):
                if isinstance(event, TextDeltaEvent):
                    chunks.append(event.text)
                elif isinstance(event, UsageEvent):
                    total_in += event.input_tokens
                    total_out += event.output_tokens
        except Exception as exc:
            last_error = f"{type(exc).__name__}: {exc}"
            extra_note = "Previous attempt failed; return valid JSON only."
            continue

        raw = "".join(chunks)
        try:
            payload = parse_judge_json(raw)
            faithful = all(claim.supported for claim in payload.claims)
            return JudgeAssessment(
                status="ok",
                faithful=faithful,
                claims=[claim.model_dump() for claim in payload.claims],
                error=None,
                input_tokens=total_in,
                output_tokens=total_out,
            )
        except Exception as exc:
            last_error = f"MALFORMED_JUDGE_JSON: {exc}"
            extra_note = (
                "Your previous response was invalid JSON. Output ONLY a JSON object with key "
                "'claims' containing a non-empty list of {text, supported} objects."
            )

    return JudgeAssessment(
        status="judge_error",
        faithful=None,
        claims=[],
        error=last_error,
        input_tokens=total_in,
        output_tokens=total_out,
    )


async def evaluate_judge_calibration(
    llm_client: LLMClient,
    items: list[JudgeCalibrationItem],
    *,
    model_override: str | None = None,
) -> dict[str, Any]:
    """Run faithfulness judge over calibration items and compute kappa, accuracy, P/R, and errors."""
    tp = 0
    fn = 0
    fp = 0
    tn = 0
    judge_errors = 0
    total_in = 0
    total_out = 0
    details: list[dict[str, Any]] = []

    for item in items:
        assessment = await judge_answer_faithfulness(
            llm_client,
            passages=item.passages,
            answer_text=item.answer,
            model_override=model_override,
        )
        total_in += assessment.input_tokens
        total_out += assessment.output_tokens

        if assessment.status != "ok" or assessment.faithful is None:
            judge_errors += 1
            details.append(
                {
                    "id": item.id,
                    "category": item.category,
                    "label": item.label,
                    "predicted": "judge_error",
                    "error": assessment.error,
                }
            )
            continue

        pred_supported = assessment.faithful
        actual_supported = item.label == "supported"
        if actual_supported and pred_supported:
            tp += 1
        elif actual_supported and not pred_supported:
            fn += 1
        elif not actual_supported and pred_supported:
            fp += 1
        else:
            tn += 1

        details.append(
            {
                "id": item.id,
                "category": item.category,
                "label": item.label,
                "predicted": "supported" if pred_supported else "unsupported",
                "correct": pred_supported == actual_supported,
                "claims_count": len(assessment.claims),
            }
        )

    kappa_metrics = compute_cohens_kappa(tp=tp, fn=fn, fp=fp, tn=tn)
    kappa_val = kappa_metrics["kappa"]
    unreliable = (
        kappa_val is None or kappa_val < JUDGE_UNRELIABLE_KAPPA_THRESHOLD or judge_errors > 0
    )
    warning = (
        f"WARNING: Judge calibration unreliable (kappa={kappa_val}, judge_errors={judge_errors}). "
        "Judge faithfulness scores MUST NOT be used until kappa >= 0.70."
        if unreliable
        else None
    )

    valid_n = tp + fn + fp + tn
    return {
        **kappa_metrics,
        "valid_items": valid_n,
        "judge_errors": judge_errors,
        "accuracy_wilson": compute_wilson_interval(tp + tn, valid_n).model_dump(),
        "unreliable": unreliable,
        "warning": warning,
        "bias_notes": [
            "Same-model judging risk: if EVAL_JUDGE_MODEL matches assistant LLM_MODEL, shared blind spots may inflate agreement.",
            "Length bias risk: verbose answers with extra neutral sentences can dilute unsupported claims.",
        ],
        "tokens": {"input": total_in, "output": total_out, "total": total_in + total_out},
        "details": details,
    }

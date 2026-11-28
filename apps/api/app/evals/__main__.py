"""CLI entrypoint for FolioPilot Phase 9 evaluation harness (`python -m app.evals ...`)."""

import argparse
import asyncio
import json
import sys
from pathlib import Path

from app.evals.report import compare_result_files
from app.evals.runners import (
    DATASETS_DIR,
    RetrievalMode,
    run_baseline_command,
    run_calibrate_command,
    run_ci_command,
    run_judge_calibration_command,
    run_live_agent_command,
    run_retrieval_command,
    run_seed_command,
    run_selftest_command,
    run_tools_command,
)
from app.evals.validator import validate_all_datasets


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m app.evals",
        description="FolioPilot Phase 9 evaluation harness CLI",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("validate", help="Validate all committed JSONL datasets without DB access")
    sub.add_parser("seed", help="Drop, recreate, migrate, and seed foliopilot_eval database")

    p_ret = sub.add_parser("retrieval", help="Run retrieval suite against foliopilot_eval")
    p_ret.add_argument(
        "--mode",
        action="append",
        choices=["keyword_only", "hybrid_fake", "hybrid_real"],
        help="Retrieval mode(s) to run (defaults to keyword_only, hybrid_fake, hybrid_real)",
    )

    sub.add_parser("tools", help="Run deterministic tool suite against foliopilot_eval")
    sub.add_parser("selftest", help="Run scripted self-test agents through real assistant loop")
    sub.add_parser("calibrate", help="Run pure refusal threshold calibration sweep")
    sub.add_parser("baseline", help="Generate committed baseline.json from deterministic suites")
    sub.add_parser("ci", help="Run CI deterministic suites and check baseline regression gate")

    p_agent = sub.add_parser("agent", help="Run LIVE agent evaluation suite (requires real LLM)")
    p_agent.add_argument("--trials", type=int, default=3, help="Trials per case (default: 3)")
    p_agent.add_argument("--category", action="append", help="Filter to agent category")
    p_agent.add_argument("--case", action="append", help="Filter to specific case ID")
    p_agent.add_argument("--concurrency", type=int, default=1, help="Max concurrent requests")
    p_agent.add_argument(
        "--judge-calibration",
        type=Path,
        default=None,
        help="Optional recent judge_calibration results JSON file",
    )

    sub.add_parser("judge-calibration", help="Run LIVE judge calibration suite")

    p_cmp = sub.add_parser("compare", help="Compare two evaluation results JSON files")
    p_cmp.add_argument("--a", type=Path, required=True, help="Baseline/first results JSON path")
    p_cmp.add_argument("--b", type=Path, required=True, help="Candidate/second results JSON path")

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)

    if args.command == "validate":
        validate_all_datasets(DATASETS_DIR, enforce_minimums=True)
        print("All evaluation datasets validated successfully.")
        return 0
    if args.command == "seed":
        return asyncio.run(run_seed_command())
    if args.command == "retrieval":
        modes: list[RetrievalMode] | None = args.mode
        return asyncio.run(run_retrieval_command(modes=modes))
    if args.command == "tools":
        return asyncio.run(run_tools_command())
    if args.command == "selftest":
        return asyncio.run(run_selftest_command())
    if args.command == "calibrate":
        return asyncio.run(run_calibrate_command())
    if args.command == "baseline":
        return asyncio.run(run_baseline_command())
    if args.command == "ci":
        return asyncio.run(run_ci_command())
    if args.command == "agent":
        return asyncio.run(
            run_live_agent_command(
                trials=args.trials,
                categories=args.category,
                case_ids=args.case,
                concurrency=args.concurrency,
                judge_calibration_file=args.judge_calibration,
            )
        )
    if args.command == "judge-calibration":
        return asyncio.run(run_judge_calibration_command())
    if args.command == "compare":
        cmp_res = compare_result_files(args.a, args.b)
        print(json.dumps(cmp_res, indent=2))
        return 0

    return 1


if __name__ == "__main__":
    sys.exit(main())

"""CLI entrypoints for manual operations: sync-nav, backfill-nav, reclassify, run-sips, embed-pending, reembed, seed-demo-docs."""

import asyncio
import datetime as dt
import hashlib
import sys
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.db import get_db_session
from app.core.synthetic_funds import SYNTHETIC_DEBT_FUND, SYNTHETIC_VALUATION_FUND
from app.models.fund import Fund
from app.repositories.documents import DocumentRepository
from app.repositories.funds import FundRepository
from app.repositories.users import UserRepository
from app.services.doc_pdf import validate_pdf_bytes
from app.services.fund_classification import classify_fund
from app.services.ingest_service import IngestService
from app.services.nav_backfill import backfill_fund_nav_history


def run_sync_nav() -> None:
    """Trigger manual AMFI NAV sync and print summary results."""
    from app.workers.tasks import sync_amfi_nav

    print("Initiating manual AMFI NAV sync...")
    result = sync_amfi_nav()
    print("AMFI NAV sync completed with summary:")
    for k, v in result.items():
        print(f"  {k}: {v}")


async def _async_backfill(scheme_code: int) -> None:
    print(f"Initiating historical NAV backfill for scheme_code={scheme_code}...")
    async for session in get_db_session():
        fund = await FundRepository.get_by_scheme_code(session, scheme_code)
        if fund is None:
            print(f"Error: Fund with scheme code {scheme_code} not found in database.")
            sys.exit(1)
        fund.is_tracked = True
        await session.flush()
        run = await backfill_fund_nav_history(session, fund)
        print("Backfill completed with summary:")
        print(f"  status: {run.status}")
        print(f"  schemes_parsed: {run.schemes_parsed}")
        print(f"  nav_rows_written: {run.nav_rows_written}")
        print(f"  duration_ms: {run.duration_ms}")
        if run.error_summary:
            print(f"  error_summary: {run.error_summary}")
        break


def run_backfill_nav(scheme_code_str: str) -> None:
    try:
        code = int(scheme_code_str)
    except ValueError:
        print(f"Error: Invalid scheme code '{scheme_code_str}', must be an integer.")
        sys.exit(1)
    asyncio.run(_async_backfill(code))


async def _get_distribution(session: AsyncSession) -> list[tuple[str, str, int]]:
    stmt = (
        select(Fund.asset_class, Fund.classification_source, func.count(Fund.id))
        .group_by(Fund.asset_class, Fund.classification_source)
        .order_by(func.count(Fund.id).desc())
    )
    res = await session.execute(stmt)
    return [(str(r[0]), str(r[1]), int(r[2])) for r in res.all()]


async def _async_reclassify() -> None:
    print("Starting database fund reclassification from stored name and category_raw...")
    async for session in get_db_session():
        # Before distribution
        dist_before = await _get_distribution(session)

        # Process in batches
        batch_size = 1000
        offset = 0
        total_reclassified = 0

        while True:
            stmt = select(Fund).order_by(Fund.scheme_code).limit(batch_size).offset(offset)
            res = await session.execute(stmt)
            funds_batch = res.scalars().all()
            if not funds_batch:
                break

            for fund in funds_batch:
                cls = classify_fund(
                    name=fund.name,
                    category_raw=fund.category_raw,
                    plan_raw=fund.plan_type,
                    option_raw=fund.option_type,
                )
                fund.asset_class = cls.asset_class
                fund.sub_category = cls.sub_category
                fund.classification_source = cls.classification_source
                fund.plan_type = cls.plan_type
                fund.option_type = cls.option_type

            await session.flush()
            total_reclassified += len(funds_batch)
            offset += batch_size

        await session.commit()

        # After distribution
        dist_after = await _get_distribution(session)

        print("\n=== CLASSIFICATION DISTRIBUTION BEFORE ===")
        for ac, src, cnt in dist_before:
            print(f"  {ac:<12} | {src:<15} | {cnt:>6}")

        print("\n=== CLASSIFICATION DISTRIBUTION AFTER ===")
        for ac, src, cnt in dist_after:
            print(f"  {ac:<12} | {src:<15} | {cnt:>6}")

        # Count still other/unknown
        stmt_unknown = (
            select(Fund.scheme_code, Fund.name, Fund.category_raw)
            .where(Fund.asset_class == "other", Fund.classification_source == "unknown")
            .order_by(func.random())
            .limit(30)
        )
        res_unknown = await session.execute(stmt_unknown)
        unknown_sample = res_unknown.all()

        stmt_unknown_count = select(func.count(Fund.id)).where(
            Fund.asset_class == "other", Fund.classification_source == "unknown"
        )
        cnt_unknown = (await session.execute(stmt_unknown_count)).scalar_one() or 0

        print(f"\nTotal funds still other/unknown: {cnt_unknown}")
        print("\n=== 30 RANDOM REMAINING OTHER/UNKNOWN EXAMPLES ===")
        for r in unknown_sample:
            print(f"  [{r[0]}] {r[1]}  (Category: {r[2]})")

        break


def run_reclassify() -> None:
    asyncio.run(_async_reclassify())


def run_sips() -> None:
    """Trigger manual execution of due SIP installments and print summary results."""
    from app.workers.tasks import execute_due_sip_installments

    print("Initiating manual SIP installments execution...")
    result = execute_due_sip_installments()
    print("SIP installments execution completed with summary:")
    for k, v in result.items():
        print(f"  {k}: {v}")


async def _async_embed_pending() -> None:
    from app.workers.tasks import _build_embedder_from_settings

    settings = get_settings()
    embedder = _build_embedder_from_settings(settings)
    if embedder is None:
        print("Error: EMBEDDING_PROVIDER is 'none'. Configure an embedding provider first.")
        sys.exit(1)
    print(f"Embedding pending document chunks with model={embedder.model_name}...")
    async for session in get_db_session():
        res = await IngestService.embed_pending_all(
            session, embedder, batch_size=settings.EMBEDDING_BATCH_SIZE
        )
        print("embed-pending completed:")
        for k, v in res.items():
            print(f"  {k}: {v}")
        break


def run_embed_pending() -> None:
    asyncio.run(_async_embed_pending())


async def _async_reembed() -> None:
    from app.workers.tasks import _build_embedder_from_settings

    settings = get_settings()
    embedder = _build_embedder_from_settings(settings)
    if embedder is None:
        print("Error: EMBEDDING_PROVIDER is 'none'. Configure an embedding provider first.")
        sys.exit(1)
    print(f"Clearing all chunk embeddings and re-embedding with model={embedder.model_name}...")
    async for session in get_db_session():
        res = await IngestService.reembed_all(
            session, embedder, batch_size=settings.EMBEDDING_BATCH_SIZE
        )
        print("reembed completed:")
        for k, v in res.items():
            print(f"  {k}: {v}")
        break


def run_reembed() -> None:
    asyncio.run(_async_reembed())


async def _async_seed_demo_docs(email: str) -> None:
    settings = get_settings()
    if settings.ENVIRONMENT == "production":
        print("Error: seed-demo-docs is forbidden in production environment.")
        sys.exit(1)

    fixtures_dir = Path(__file__).resolve().parent.parent / "tests" / "fixtures" / "docs"
    specs = [
        (
            "synthetic-growth-factsheet.pdf",
            "Synthetic Growth Fund Factsheet",
            "factsheet",
            SYNTHETIC_VALUATION_FUND.scheme_code,
            dt.date(2026, 9, 30),
        ),
        (
            "synthetic-debt-factsheet.pdf",
            "Synthetic Debt Fund Factsheet",
            "factsheet",
            SYNTHETIC_DEBT_FUND.scheme_code,
            dt.date(2026, 9, 30),
        ),
        (
            "synthetic-long-table.pdf",
            "Synthetic Long Holdings Table",
            "scheme_document",
            None,
            dt.date(2026, 9, 30),
        ),
    ]

    async for session in get_db_session():
        user = await UserRepository.get_by_email(session, email.strip().lower())
        if user is None:
            print(f"Error: User with email {email!r} not found.")
            sys.exit(1)

        now = dt.datetime.now(dt.UTC)
        # Ensure synthetic funds exist
        for sf in (SYNTHETIC_VALUATION_FUND, SYNTHETIC_DEBT_FUND):
            existing_fund = await FundRepository.get_by_scheme_code(session, sf.scheme_code)
            if existing_fund is None:
                from decimal import Decimal

                session.add(
                    Fund(
                        scheme_code=sf.scheme_code,
                        isin_growth=sf.isin_growth,
                        isin_reinvest=sf.isin_reinvest,
                        name=sf.name,
                        name_normalized=sf.name.lower(),
                        amc="Synthetic AMC",
                        category_raw=sf.sub_category,
                        asset_class=sf.asset_class,
                        sub_category=sf.sub_category,
                        classification_source="category",
                        plan_type="direct",
                        option_type="growth",
                        latest_nav=Decimal(sf.nav),
                        latest_nav_date=dt.date(2026, 11, 1),
                        is_active=True,
                        is_tracked=False,
                        first_seen_at=now,
                        last_seen_at=now,
                    )
                )
        await session.flush()

        from app.workers.tasks import _build_embedder_from_settings

        embedder = _build_embedder_from_settings(settings)
        seeded = 0
        for fname, title, doc_type, scheme_code, as_of_date in specs:
            pdf_path = fixtures_dir / fname
            if not pdf_path.exists():
                print(f"Error: Missing fixture PDF at {pdf_path}. Run 'make doc-fixtures' first.")
                sys.exit(1)
            raw_bytes = pdf_path.read_bytes()
            sha256 = hashlib.sha256(raw_bytes).hexdigest()
            existing_doc = await DocumentRepository.get_by_user_sha256(session, user.id, sha256)
            if existing_doc is not None:
                print(f"  Skipping already seeded {fname} (id={existing_doc.id})")
                continue

            fund_id = None
            if scheme_code is not None:
                fund_obj = await FundRepository.get_by_scheme_code(session, scheme_code)
                fund_id = fund_obj.id if fund_obj else None

            pages = validate_pdf_bytes(raw_bytes)
            doc = await DocumentRepository.create_with_upload(
                session,
                user_id=user.id,
                fund_id=fund_id,
                title=title,
                doc_type=doc_type,
                as_of_date=as_of_date,
                filename=fname,
                file_sha256=sha256,
                file_size=len(raw_bytes),
                page_count=pages,
                raw_bytes=raw_bytes,
                embedding_status="none" if embedder is None else "pending",
            )
            await session.commit()
            res = await IngestService.process_document(session, doc.id, settings=settings)
            if embedder is not None and res.get("status") == "ready":
                await IngestService.embed_document_chunks(
                    session, doc.id, embedder, batch_size=settings.EMBEDDING_BATCH_SIZE
                )
            seeded += 1
            print(f"  Seeded {fname}: doc_id={doc.id}, result={res}")

        print(f"seed-demo-docs finished ({seeded} newly seeded).")
        break


def run_seed_demo_docs(email: str) -> None:
    asyncio.run(_async_seed_demo_docs(email))


def run_check_config() -> None:
    """Validate production configuration settings and print only field names and issues."""
    from pydantic import ValidationError

    from app.services.config_check import check_production_config

    try:
        settings = get_settings()
    except ValidationError as exc:
        print("check-config FAILED (Settings validation error):")
        for err in exc.errors():
            loc = ".".join(str(p) for p in err.get("loc", [])) or "settings"
            print(f"  - {loc}: {err.get('msg', 'invalid configuration')}")
        sys.exit(1)

    issues = check_production_config(settings)
    if issues:
        print(f"check-config FAILED ({len(issues)} issue(s)):")
        for issue in issues:
            print(f"  - {issue.name}: {issue.message}")
        sys.exit(1)

    print("check-config PASSED: all production configuration checks satisfied.")


def run_doc_inspect(file_arg: str) -> None:
    """Inspect a local PDF through Phase 8 extraction and chunking without DB or network."""
    from app.core.errors import DocumentFileInvalidError
    from app.services.doc_inspect import (
        format_inspection_report,
        inspect_pdf_bytes,
        resolve_inspection_path,
    )
    from app.services.doc_pdf import DocumentExtractionError

    target = resolve_inspection_path(file_arg)
    if not target.is_file():
        print(
            f"Error: File not found: {file_arg} "
            "(place real factsheets under apps/api/evals/local-docs/)"
        )
        sys.exit(1)

    pdf_bytes = target.read_bytes()
    try:
        report = inspect_pdf_bytes(pdf_bytes, file_name=target.name)
    except (DocumentFileInvalidError, DocumentExtractionError) as exc:
        code = getattr(exc, "code", None) or getattr(exc, "failure_code", "DOCUMENT_ERROR")
        msg = getattr(exc, "message", str(exc))
        print(f"doc-inspect FAILED [{code}]: {msg}")
        sys.exit(1)

    print(format_inspection_report(report))


def main() -> None:
    if len(sys.argv) < 2:
        print(
            "Usage: python -m app.cli "
            "[sync-nav | backfill-nav <scheme_code> | reclassify | run-sips | "
            "embed-pending | reembed | seed-demo-docs <email> | check-config | doc-inspect <file>]"
        )
        sys.exit(1)

    cmd = sys.argv[1].lower()
    if cmd == "sync-nav":
        run_sync_nav()
    elif cmd == "backfill-nav":
        if len(sys.argv) < 3:
            print(
                "Error: Missing scheme_code argument. "
                "Usage: python -m app.cli backfill-nav <scheme_code>"
            )
            sys.exit(1)
        run_backfill_nav(sys.argv[2])
    elif cmd == "reclassify":
        run_reclassify()
    elif cmd == "run-sips":
        run_sips()
    elif cmd == "embed-pending":
        run_embed_pending()
    elif cmd == "reembed":
        run_reembed()
    elif cmd == "seed-demo-docs":
        if len(sys.argv) < 3 or not sys.argv[2].strip():
            print("Error: Missing EMAIL argument. Usage: python -m app.cli seed-demo-docs <email>")
            sys.exit(1)
        run_seed_demo_docs(sys.argv[2])
    elif cmd == "check-config":
        run_check_config()
    elif cmd == "doc-inspect":
        if len(sys.argv) < 3 or not sys.argv[2].strip():
            print("Error: Missing FILE argument. Usage: python -m app.cli doc-inspect <path>")
            sys.exit(1)
        run_doc_inspect(sys.argv[2])
    else:
        print(
            f"Unknown command '{cmd}'. "
            "Available commands: sync-nav, backfill-nav, reclassify, run-sips, "
            "embed-pending, reembed, seed-demo-docs, check-config, doc-inspect"
        )
        sys.exit(1)


if __name__ == "__main__":
    main()

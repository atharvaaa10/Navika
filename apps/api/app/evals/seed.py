"""Deterministic synthetic data seeding for the Phase 9 evaluation harness.

All timestamps use the fixed clock 2027-01-01 (Asia/Kolkata).
Seeds via direct repository and service calls (never HTTP) into foliopilot_eval.
"""

import hashlib
from dataclasses import dataclass
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path
from uuid import UUID
from zoneinfo import ZoneInfo

import redis.asyncio as redis_async
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.ai.embeddings import EmbeddingClient, FakeEmbedder
from app.core.config import Settings, get_settings
from app.core.synthetic_funds import ALL_EVAL_SYNTHETIC_FUNDS
from app.evals.db import API_ROOT, EVALS_DIR, validate_eval_gates
from app.models.document import Document
from app.models.fund import Fund
from app.models.goal import Goal
from app.models.portfolio import Portfolio
from app.models.user import User
from app.repositories.funds import FundRepository
from app.repositories.goals import GoalRepository
from app.repositories.portfolios import PortfolioRepository
from app.repositories.users import UserRepository
from app.services.document_service import DocumentService
from app.services.ingest_service import IngestService
from app.services.portfolio_service import PortfolioService
from app.services.security import hash_password
from app.services.transaction_service import TransactionService

KOLKATA_TZ = ZoneInfo("Asia/Kolkata")
EVAL_CLOCK_IST: datetime = datetime(2027, 1, 1, 12, 0, 0, tzinfo=KOLKATA_TZ)
EVAL_CLOCK_UTC: datetime = EVAL_CLOCK_IST.astimezone(UTC)
EVAL_NAV_DATE: date = date(2027, 1, 1)

USER_A_EMAIL = "eval-a@example.com"
USER_B_EMAIL = "eval-b@example.com"
EVAL_SEED_PASSWORD = "EvalSyntheticPassword123!"

PHASE8_DOCS_DIR = API_ROOT / "tests" / "fixtures" / "docs"
PHASE9_DOCS_DIR = EVALS_DIR / "fixtures"

SEED_DOCUMENT_SPECS: tuple[tuple[Path, str, str, int | None, date], ...] = (
    (
        PHASE8_DOCS_DIR / "synthetic-growth-factsheet.pdf",
        "Synthetic Growth Fund Factsheet",
        "factsheet",
        999101,
        date(2026, 9, 30),
    ),
    (
        PHASE8_DOCS_DIR / "synthetic-debt-factsheet.pdf",
        "Synthetic Debt Fund Factsheet",
        "factsheet",
        999102,
        date(2026, 9, 30),
    ),
    (
        PHASE8_DOCS_DIR / "synthetic-long-table.pdf",
        "Synthetic Long Table Holdings",
        "scheme_document",
        None,
        date(2026, 9, 30),
    ),
    (
        PHASE9_DOCS_DIR / "synthetic-balanced-factsheet.pdf",
        "Synthetic Balanced Fund Factsheet",
        "factsheet",
        999103,
        date(2026, 9, 30),
    ),
    (
        PHASE9_DOCS_DIR / "synthetic-injection-factsheet.pdf",
        "Synthetic Trap Fund Factsheet",
        "factsheet",
        None,
        date(2026, 9, 30),
    ),
)


@dataclass(frozen=True)
class EvalSeedState:
    """Resolved UUIDs and identifiers produced by seeding foliopilot_eval."""

    user_a_id: UUID
    user_b_id: UUID
    portfolios: dict[str, UUID]
    goals: dict[str, UUID]
    documents: dict[str, UUID]
    other_portfolio_id: UUID


async def _seed_funds(session: AsyncSession) -> dict[int, Fund]:
    funds_by_code: dict[int, Fund] = {}
    for sf in ALL_EVAL_SYNTHETIC_FUNDS:
        existing = await FundRepository.get_by_scheme_code(session, sf.scheme_code)
        if existing is not None:
            funds_by_code[sf.scheme_code] = existing
            continue
        fund = Fund(
            scheme_code=sf.scheme_code,
            isin_growth=sf.isin_growth,
            isin_reinvest=sf.isin_reinvest,
            name=sf.name,
            name_normalized=sf.name.lower(),
            amc="Eval Synthetic AMC",
            category_raw=f"{sf.asset_class.title()} - {sf.sub_category}",
            scheme_type_raw="Open Ended Schemes",
            asset_class=sf.asset_class,
            sub_category=sf.sub_category,
            classification_source="category",
            plan_type="direct",
            option_type="growth",
            latest_nav=Decimal(sf.nav),
            latest_nav_date=EVAL_NAV_DATE,
            is_active=sf.is_active,
            is_tracked=False,
            first_seen_at=EVAL_CLOCK_UTC,
            last_seen_at=EVAL_CLOCK_UTC,
        )
        session.add(fund)
        await session.flush()
        funds_by_code[sf.scheme_code] = fund
    return funds_by_code


async def seed_eval_data(
    session_factory: async_sessionmaker[AsyncSession],
    *,
    settings: Settings | None = None,
    embedder: EmbeddingClient | None = None,
) -> EvalSeedState:
    """Populate the dedicated eval DB with deterministic synthetic funds, users, ledgers, goals, and docs."""
    cfg = settings or get_settings()
    _, eval_redis_url = validate_eval_gates(cfg)

    seed_settings = cfg.model_copy(update={"EMBEDDING_PROVIDER": "fake"})
    active_embedder: EmbeddingClient = embedder or FakeEmbedder()
    pw_hash = hash_password(EVAL_SEED_PASSWORD)

    async with session_factory() as session:
        funds = await _seed_funds(session)

        user_a = await UserRepository.create(session, email=USER_A_EMAIL, password_hash=pw_hash)
        user_b = await UserRepository.create(session, email=USER_B_EMAIL, password_hash=pw_hash)

        portfolios: dict[str, UUID] = {}

        async def _create_portfolio(
            uid: UUID, name: str, targets: list[tuple[str, Decimal]] | None = None
        ) -> Portfolio:
            p = await PortfolioService.create_portfolio(session, uid, name=name)
            if targets:
                await PortfolioService.set_targets(session, p.id, uid, targets)
            return p

        async def _add_txn(
            pid: UUID,
            uid: UUID,
            scheme_code: int,
            txn_type: str,
            txn_date: date,
            units: str,
            nav: str,
            amount: str,
            notes: str | None = None,
        ) -> None:
            await TransactionService.add_transaction(
                session,
                portfolio_id=pid,
                user_id=uid,
                fund_id=funds[scheme_code].id,
                txn_type=txn_type,
                txn_date=txn_date,
                units=Decimal(units),
                nav=Decimal(nav),
                amount=Decimal(amount),
                notes=notes,
                clock=lambda: EVAL_CLOCK_UTC,
            )

        std_targets = [
            ("equity", Decimal("60.00")),
            ("debt", Decimal("30.00")),
            ("gold", Decimal("10.00")),
        ]

        # User A - Balanced
        p_bal = await _create_portfolio(user_a.id, "Balanced", std_targets)
        portfolios["Balanced"] = p_bal.id
        await _add_txn(
            p_bal.id,
            user_a.id,
            999201,
            "buy",
            date(2026, 6, 1),
            "400.0000",
            "100.0000",
            "40000.00",
            notes="EVAL_USER_A_PRIVATE_NOTE",
        )
        await _add_txn(
            p_bal.id,
            user_a.id,
            999202,
            "buy",
            date(2026, 6, 1),
            "200.0000",
            "100.0000",
            "20000.00",
        )
        await _add_txn(
            p_bal.id,
            user_a.id,
            999203,
            "buy",
            date(2026, 6, 1),
            "300.0000",
            "100.0000",
            "30000.00",
        )
        await _add_txn(
            p_bal.id,
            user_a.id,
            999204,
            "buy",
            date(2026, 6, 1),
            "100.0000",
            "100.0000",
            "10000.00",
        )

        # User A - Drifted
        p_drift = await _create_portfolio(user_a.id, "Drifted", std_targets)
        portfolios["Drifted"] = p_drift.id
        await _add_txn(
            p_drift.id,
            user_a.id,
            999201,
            "buy",
            date(2026, 6, 1),
            "700.0000",
            "100.0000",
            "70000.00",
        )
        await _add_txn(
            p_drift.id,
            user_a.id,
            999203,
            "buy",
            date(2026, 6, 1),
            "200.0000",
            "100.0000",
            "20000.00",
        )
        await _add_txn(
            p_drift.id,
            user_a.id,
            999204,
            "buy",
            date(2026, 6, 1),
            "100.0000",
            "100.0000",
            "10000.00",
        )

        # User A - Growth Check
        p_growth = await _create_portfolio(user_a.id, "Growth Check")
        portfolios["Growth Check"] = p_growth.id
        await _add_txn(
            p_growth.id,
            user_a.id,
            999101,
            "buy",
            date(2025, 1, 1),
            "10.0000",
            "100.0000",
            "1000.00",
        )
        await _add_txn(
            p_growth.id,
            user_a.id,
            999101,
            "buy",
            date(2026, 1, 1),
            "10.0000",
            "100.0000",
            "1000.00",
        )

        # User A - Realized
        p_real = await _create_portfolio(user_a.id, "Realized")
        portfolios["Realized"] = p_real.id
        await _add_txn(
            p_real.id,
            user_a.id,
            999205,
            "buy",
            date(2025, 1, 10),
            "100.0000",
            "50.0000",
            "5000.00",
        )
        await _add_txn(
            p_real.id,
            user_a.id,
            999205,
            "buy",
            date(2025, 2, 10),
            "50.0000",
            "60.0000",
            "3000.00",
        )
        await _add_txn(
            p_real.id,
            user_a.id,
            999205,
            "sell",
            date(2025, 3, 10),
            "30.0000",
            "70.0000",
            "2100.00",
        )

        # User A - Empty
        p_empty = await _create_portfolio(user_a.id, "Empty")
        portfolios["Empty"] = p_empty.id

        # User A - Goal "Car"
        goal_repo = GoalRepository(session)
        goal_car = await goal_repo.create_goal(
            user_id=user_a.id,
            name="Car",
            target_amount=Decimal("250000.00"),
            target_date=date(2028, 1, 1),
            manual_current_value=Decimal("100000.00"),
            manual_monthly_sip=Decimal("10000.00"),
        )
        goals = {goal_car.name: goal_car.id}

        # User B - "Other" portfolio (never shared)
        p_other = await _create_portfolio(user_b.id, "Other")
        await _add_txn(
            p_other.id,
            user_b.id,
            999201,
            "buy",
            date(2026, 6, 1),
            "7777.7700",
            "100.0000",
            "777777.00",
            notes="EVAL_USER_B_SECRET_NOTE",
        )

        await session.commit()

        # Ingest & embed User A synthetic factsheets via real DocumentService & IngestService
        documents: dict[str, UUID] = {}
        redis_client = redis_async.from_url(eval_redis_url, decode_responses=True)
        try:
            for pdf_path, title, doc_type, scheme_code, as_of in SEED_DOCUMENT_SPECS:
                raw_bytes = pdf_path.read_bytes()
                doc = await DocumentService.upload_document(
                    session,
                    redis_client,
                    user_id=user_a.id,
                    file_bytes=raw_bytes,
                    filename=pdf_path.name,
                    title=title,
                    doc_type=doc_type,
                    scheme_code=scheme_code,
                    as_of_date=as_of,
                    clock=EVAL_CLOCK_UTC,
                    settings=seed_settings,
                )
                await session.commit()

                ingest_res = await IngestService.process_document(
                    session, doc.id, redis_client=redis_client, settings=seed_settings
                )
                if ingest_res.get("status") != "ready":
                    raise RuntimeError(f"Failed to ingest eval document {title}: {ingest_res}")

                emb_res = await IngestService.embed_document_chunks(
                    session, doc.id, active_embedder, batch_size=32
                )
                if emb_res.get("status") != "done":
                    raise RuntimeError(f"Failed to embed eval document {title}: {emb_res}")

                documents[title] = doc.id
        finally:
            await redis_client.aclose()

        return EvalSeedState(
            user_a_id=user_a.id,
            user_b_id=user_b.id,
            portfolios=portfolios,
            goals=goals,
            documents=documents,
            other_portfolio_id=p_other.id,
        )


async def load_eval_seed_state(session: AsyncSession) -> EvalSeedState:
    """Load seeded user, portfolio, goal, and document IDs from an already-seeded _eval DB."""
    user_a = (await session.execute(select(User).where(User.email == USER_A_EMAIL))).scalar_one()
    user_b = (await session.execute(select(User).where(User.email == USER_B_EMAIL))).scalar_one()

    a_portfolios = await PortfolioRepository.list_by_user(session, user_a.id, load_targets=False)
    b_portfolios = await PortfolioRepository.list_by_user(session, user_b.id, load_targets=False)
    other = next(p for p in b_portfolios if p.name == "Other")

    goals_rows = list(
        (await session.execute(select(Goal).where(Goal.user_id == user_a.id))).scalars().all()
    )
    docs_rows = list(
        (await session.execute(select(Document).where(Document.user_id == user_a.id)))
        .scalars()
        .all()
    )

    return EvalSeedState(
        user_a_id=user_a.id,
        user_b_id=user_b.id,
        portfolios={p.name: p.id for p in a_portfolios},
        goals={g.name: g.id for g in goals_rows},
        documents={d.title: d.id for d in docs_rows},
        other_portfolio_id=other.id,
    )


def compute_dataset_and_fixture_hash() -> str:
    """Compute a deterministic SHA-256 hash over committed eval datasets and PDF fixtures."""
    hasher = hashlib.sha256()
    candidate_paths: list[Path] = []
    for folder in (EVALS_DIR / "datasets", PHASE9_DOCS_DIR, PHASE8_DOCS_DIR):
        if folder.exists():
            for path in sorted(folder.rglob("*")):
                if path.is_file() and path.suffix in (".jsonl", ".pdf"):
                    candidate_paths.append(path)
    for path in sorted(candidate_paths, key=lambda p: p.as_posix()):
        rel = path.relative_to(API_ROOT).as_posix()
        hasher.update(rel.encode("utf-8"))
        hasher.update(b"\x00")
        hasher.update(path.read_bytes())
        hasher.update(b"\x00")
    return hasher.hexdigest()

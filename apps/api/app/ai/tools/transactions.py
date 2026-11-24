"""Transaction history read tool with strict privacy guards (notes excluded)."""

import uuid
from datetime import date
from typing import Any

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import joinedload

from app.ai.tools.registry import Tool, ToolContext
from app.models.fund import Fund
from app.models.transaction import Transaction
from app.repositories.portfolios import PortfolioRepository


class ListTransactionsArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    portfolio_id: str = Field(description="UUID of portfolio to inspect transactions for")
    scheme_code: int | None = Field(default=None, description="Filter by fund scheme code")
    txn_type: str | None = Field(
        default=None, description="Filter by transaction type: 'buy', 'sell', 'dividend_reinvest'"
    )
    from_date: str | None = Field(default=None, description="Start date filter YYYY-MM-DD")
    to_date: str | None = Field(default=None, description="End date filter YYYY-MM-DD")
    limit: int = Field(
        default=20, le=20, ge=1, description="Maximum transactions to return (at most 20)"
    )


async def handle_list_transactions(args: ListTransactionsArgs, ctx: ToolContext) -> dict[str, Any]:
    try:
        pid = uuid.UUID(args.portfolio_id)
    except ValueError:
        return {
            "error": {
                "code": "PORTFOLIO_NOT_FOUND",
                "message": f"Invalid portfolio ID: {args.portfolio_id}",
            }
        }

    async with ctx.session_factory() as session:
        portfolio = await PortfolioRepository.get_by_id(session, pid, ctx.user_id)
        if not portfolio:
            return {
                "error": {
                    "code": "PORTFOLIO_NOT_FOUND",
                    "message": f"Portfolio {args.portfolio_id} not found",
                }
            }

        query = (
            select(Transaction)
            .join(Fund, Transaction.fund_id == Fund.id)
            .where(Transaction.portfolio_id == pid)
            .options(joinedload(Transaction.fund))
            .order_by(Transaction.txn_date.desc(), Transaction.created_at.desc())
        )

        if args.scheme_code is not None:
            query = query.where(Fund.scheme_code == args.scheme_code)
        if args.txn_type:
            query = query.where(Transaction.txn_type == args.txn_type.lower())
        if args.from_date:
            try:
                f_dt = date.fromisoformat(args.from_date)
                query = query.where(Transaction.txn_date >= f_dt)
            except ValueError:
                return {
                    "error": {
                        "code": "INVALID_DATE",
                        "message": "Invalid from_date format YYYY-MM-DD",
                    }
                }
        if args.to_date:
            try:
                t_dt = date.fromisoformat(args.to_date)
                query = query.where(Transaction.txn_date <= t_dt)
            except ValueError:
                return {
                    "error": {
                        "code": "INVALID_DATE",
                        "message": "Invalid to_date format YYYY-MM-DD",
                    }
                }

        query = query.limit(min(args.limit, 20))
        result = await session.execute(query)
        txns = list(result.scalars().all())

        # STRICT PRIVACY INVARIANT: notes are NEVER included in any tool result!
        return {
            "portfolio_id": str(pid),
            "transactions": [
                {
                    "id": str(t.id),
                    "scheme_code": t.fund.scheme_code if t.fund else None,
                    "fund_name": t.fund.name if t.fund else None,
                    "txn_type": t.txn_type.lower(),
                    "txn_date": t.txn_date.isoformat(),
                    "units": str(t.units),
                    "nav": str(t.nav),
                    "amount": str(t.amount),
                    "is_sip": t.sip_installment_id is not None,
                }
                for t in txns
            ],
            "count": len(txns),
        }


list_transactions_tool = Tool(
    name="list_transactions",
    description="List historical buys, sells, and dividend reinvestments for a portfolio (notes excluded for privacy).",
    args_model=ListTransactionsArgs,
    handler=handle_list_transactions,
)

"""Generates canonical contract fixtures matching backend schemas."""

import json
import sys
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any
from uuid import UUID

# Ensure apps/api is in sys.path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.core.constants import COST_DRAG_USER_ENTERED_NOTE
from app.services.alert_eval import evaluate_drift_above
from app.services.benchmark import (
    BenchmarkNavPoint,
    BenchmarkTxnInput,
    compute_benchmark_comparison,
)
from app.services.cost_drag import CostDragPositionInput, compute_portfolio_cost_drag
from app.services.monte_carlo import derive_default_assumptions, simulate_goal_probability
from app.services.sip_health import (
    SipHealthInput,
    SipInstallmentHealthInput,
    evaluate_portfolio_sip_health,
    what_if_stop,
)
from app.services.webhook import derive_channel_secret
from app.services.xirr import XirrResult

FIXTURE_DIR = (
    Path(__file__).resolve().parent.parent.parent / "web" / "src" / "test" / "fixtures" / "contract"
)


def generate_fixtures() -> dict[str, Any]:
    FIXTURE_DIR.mkdir(parents=True, exist_ok=True)

    portfolio_id = "11111111-1111-1111-1111-111111111111"
    fund_id = "33333333-3333-3333-3333-333333333333"

    # 1. Targets
    targets_data = [
        {"asset_class": "equity", "target_pct": "60.00"},
        {"asset_class": "debt", "target_pct": "30.00"},
        {"asset_class": "gold", "target_pct": "10.00"},
    ]

    # 2. Portfolio Detail
    portfolio_detail_data = {
        "id": portfolio_id,
        "name": "Retirement",
        "description": "Long-term retirement portfolio",
        "created_at": "2026-01-01T00:00:00Z",
        "updated_at": "2026-01-01T00:00:00Z",
        "targets": targets_data,
        "total_cost_basis": "6400.00",
        "open_positions": 1,
        "total_transactions": 3,
    }

    # 3. Holdings
    holdings_data = {
        "items": [
            {
                "scheme_code": 122639,
                "fund": {
                    "name": "Parag Parikh Flexi Cap Fund",
                    "amc": "PPFAS Mutual Fund",
                    "asset_class": "equity",
                    "sub_category": "flexi-cap",
                    "plan_type": "direct",
                    "option_type": "growth",
                    "latest_nav": "33.84000000",
                    "latest_nav_date": "2026-11-06",
                },
                "units": "120.0000",
                "avg_cost": "53.3333",
                "cost_basis": "6400.00",
                "total_bought": "8000.00",
                "total_sold": "2100.00",
                "first_txn_date": "2025-01-10",
                "last_txn_date": "2025-03-10",
                "txn_count": 3,
                "is_closed": False,
            }
        ],
        "totals": {
            "cost_basis": "6400.00",
            "open_positions": 1,
        },
    }

    # 4. Transactions List
    transactions_data = {
        "items": [
            {
                "id": "22222222-2222-2222-2222-222222222221",
                "portfolio_id": portfolio_id,
                "fund_id": fund_id,
                "scheme_code": 122639,
                "fund_name": "Parag Parikh Flexi Cap Fund",
                "txn_type": "buy",
                "txn_date": "2025-01-10",
                "units": "100.0000",
                "nav": "50.00000000",
                "amount": "5000.00",
                "notes": "Initial purchase",
                "created_at": "2026-01-01T00:00:00Z",
                "updated_at": "2026-01-01T00:00:00Z",
            },
            {
                "id": "22222222-2222-2222-2222-222222222222",
                "portfolio_id": portfolio_id,
                "fund_id": fund_id,
                "scheme_code": 122639,
                "fund_name": "Parag Parikh Flexi Cap Fund",
                "txn_type": "buy",
                "txn_date": "2025-02-10",
                "units": "50.0000",
                "nav": "60.00000000",
                "amount": "3000.00",
                "notes": None,
                "created_at": "2026-01-01T00:00:00Z",
                "updated_at": "2026-01-01T00:00:00Z",
            },
            {
                "id": "22222222-2222-2222-2222-222222222223",
                "portfolio_id": portfolio_id,
                "fund_id": fund_id,
                "scheme_code": 122639,
                "fund_name": "Parag Parikh Flexi Cap Fund",
                "txn_type": "sell",
                "txn_date": "2025-03-10",
                "units": "30.0000",
                "nav": "70.00000000",
                "amount": "2100.00",
                "notes": None,
                "created_at": "2026-01-01T00:00:00Z",
                "updated_at": "2026-01-01T00:00:00Z",
            },
        ],
        "has_more": False,
    }

    # 5. Error Responses
    error_insufficient_units = {
        "code": "INSUFFICIENT_UNITS",
        "message": "Insufficient units for sell transaction",
        "details": {
            "available_units": "120.0000",
            "date": "2025-03-11",
        },
    }

    error_ledger_inconsistent = {
        "code": "LEDGER_INCONSISTENT",
        "message": "Operation would cause negative unit balance in transaction history",
        "details": {
            "fund": fund_id,
            "fund_id": fund_id,
            "date": "2025-04-10",
        },
    }

    # 6. Funds responses
    funds_search_data = {
        "items": [
            {
                "id": fund_id,
                "scheme_code": 122639,
                "name": "Parag Parikh Flexi Cap Fund",
                "amc": "PPFAS Mutual Fund",
                "category_raw": "Open Ended Schemes(Equity Scheme - Flexi Cap Fund)",
                "asset_class": "equity",
                "sub_category": "flexi-cap",
                "plan_type": "direct",
                "option_type": "growth",
                "latest_nav": "33.84000000",
                "latest_nav_date": "2026-11-06",
                "is_active": True,
                "is_tracked": True,
            }
        ],
        "has_more": False,
    }

    fund_detail_data = {
        "id": fund_id,
        "scheme_code": 122639,
        "isin_growth": "INF879O01027",
        "isin_reinvest": None,
        "name": "Parag Parikh Flexi Cap Fund",
        "amc": "PPFAS Mutual Fund",
        "scheme_type_raw": "Open Ended",
        "category_raw": "Open Ended Schemes(Equity Scheme - Flexi Cap Fund)",
        "asset_class": "equity",
        "sub_category": "flexi-cap",
        "classification_source": "category",
        "plan_type": "direct",
        "option_type": "growth",
        "latest_nav": "33.84000000",
        "latest_nav_date": "2026-11-06",
        "is_active": True,
        "is_tracked": True,
    }

    nav_history_data = {
        "scheme_code": 122639,
        "name": "Parag Parikh Flexi Cap Fund",
        "history_available": True,
        "points": [
            {"date": "2026-11-04", "nav": "33.72000000"},
            {"date": "2026-11-05", "nav": "33.80000000"},
            {"date": "2026-11-06", "nav": "33.84000000"},
        ],
    }

    nav_status_data = {
        "last_run_time": "2026-11-08T10:00:00Z",
        "last_run_status": "success",
        "last_success_time": "2026-11-08T10:00:00Z",
        "schemes_parsed": 14584,
        "funds_created": 0,
        "funds_updated": 0,
        "nav_rows_written": 0,
        "is_stale": False,
    }

    track_fund_data = {
        "scheme_code": 122639,
        "status": "already_tracked",
    }

    # 7. SIPs responses
    sip_id = "44444444-4444-4444-4444-444444444444"
    installment_id_1 = "55555555-5555-5555-5555-555555555551"
    installment_id_2 = "55555555-5555-5555-5555-555555555552"

    sip_detail_data = {
        "id": sip_id,
        "portfolio_id": portfolio_id,
        "fund": {
            "scheme_code": 122639,
            "name": "Parag Parikh Flexi Cap Fund",
            "amc": "PPFAS Mutual Fund",
            "plan_type": "direct",
            "option_type": "growth",
            "asset_class": "equity",
            "sub_category": "flexi-cap",
        },
        "amount": "5000.00",
        "day_of_month": 10,
        "start_date": "2026-05-10",
        "end_date": "2026-10-10",
        "step_up_percent": "0.00",
        "notes": "Monthly Flexi Cap SIP",
        "status": "active",
        "next_due_date": "2026-06-10",
        "next_installment_amount": "5000.00",
        "pauses": [],
        "stats": {
            "installments_total": 6,
            "executed": 1,
            "pending": 5,
            "skipped": 0,
            "total_invested": "5000.00",
            "units_acquired": "90.2527",
        },
        "created_at": "2026-05-01T00:00:00Z",
    }

    sips_list_data = {
        "items": [sip_detail_data],
        "total": 1,
    }

    sip_installments_data = {
        "items": [
            {
                "id": installment_id_1,
                "sip_id": sip_id,
                "due_date": "2026-05-10",
                "planned_amount": "5000.00",
                "status": "executed",
                "nav_date": "2026-05-11",
                "transaction": {
                    "id": "22222222-2222-2222-2222-222222222221",
                    "txn_date": "2026-05-11",
                    "units": "90.2527",
                    "nav": "55.40000000",
                    "amount": "5000.00",
                },
            },
            {
                "id": installment_id_2,
                "sip_id": sip_id,
                "due_date": "2026-06-10",
                "planned_amount": "5000.00",
                "status": "pending",
                "nav_date": None,
                "transaction": None,
            },
        ],
        "total": 2,
        "has_more": False,
        "limit": 50,
        "offset": 0,
    }

    sip_preview_data = {
        "items": [
            {"due_date": "2026-05-10", "planned_amount": "5000.00"},
            {"due_date": "2026-06-10", "planned_amount": "5000.00"},
            {"due_date": "2026-07-10", "planned_amount": "5000.00"},
            {"due_date": "2026-08-10", "planned_amount": "5000.00"},
            {"due_date": "2026-09-10", "planned_amount": "5000.00"},
            {"due_date": "2026-10-10", "planned_amount": "5000.00"},
        ],
        "count": 6,
    }

    error_sip_invalid_schedule = {
        "code": "SIP_INVALID_SCHEDULE",
        "message": "SIP schedule contains no valid due dates in the specified range",
        "details": {
            "start_date": "2026-05-10",
            "day_of_month": 10,
            "end_date": "2026-05-01",
        },
    }

    error_sip_already_paused = {
        "code": "SIP_ALREADY_PAUSED",
        "message": "SIP is already paused",
        "details": {
            "open_pause_id": "66666666-6666-6666-6666-666666666666",
        },
    }

    error_sip_not_paused = {
        "code": "SIP_NOT_PAUSED",
        "message": "SIP is not currently paused",
        "details": {},
    }

    error_sip_already_ended = {
        "code": "SIP_ALREADY_ENDED",
        "message": "SIP has already ended",
        "details": {
            "end_date": "2026-10-10",
        },
    }

    error_transaction_managed_by_sip = {
        "code": "TRANSACTION_MANAGED_BY_SIP",
        "message": "Transaction is managed by a SIP and cannot be edited or deleted directly",
        "details": {
            "sip_installment_id": installment_id_1,
        },
    }

    error_installment_not_skippable = {
        "code": "INSTALLMENT_NOT_SKIPPABLE",
        "message": "Installment has already been skipped",
        "details": {
            "status": "skipped",
        },
    }

    error_fund_inactive = {
        "code": "FUND_INACTIVE",
        "message": "Fund is inactive and cannot accept new investments",
        "details": {
            "fund_id": fund_id,
        },
    }

    # Phase 4 Import Contract Fixtures
    import_id = "55555555-5555-5555-5555-555555555555"
    import_summary_data = {
        "id": import_id,
        "portfolio_id": portfolio_id,
        "filename": "worked-example.xlsx",
        "file_sha256": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
        "status": "previewed",
        "rows_total": 3,
        "rows_ok": 3,
        "rows_warning": 0,
        "rows_duplicate": 0,
        "rows_error": 0,
        "will_import": 3,
        "plan_fingerprint": "1234567890abcdef1234567890abcdef1234567890abcdef1234567890abcdef",
        "extra_columns": [],
        "funds_count": 1,
        "date_range": {
            "from": "2025-01-10",
            "to": "2025-03-10",
        },
        "totals": {
            "buy_amount": "8000.00",
            "sell_amount": "2100.00",
        },
        "blocking_errors": [],
        "previewed_at": "2026-01-01T00:00:00Z",
        "expires_at": "2026-01-02T00:00:00Z",
        "committed_count": None,
        "committed_at": None,
        "undone_count": None,
        "undone_at": None,
    }

    import_rows_data = {
        "items": [
            {
                "row_number": 2,
                "status": "ok",
                "fund": {
                    "scheme_code": 122639,
                    "name": "Parag Parikh Flexi Cap Fund",
                    "amc": "PPFAS Mutual Fund",
                    "plan_type": "direct",
                    "option_type": "growth",
                    "is_active": True,
                },
                "fund_name_in_file": "Parag Parikh Flexi Cap",
                "txn_type": "buy",
                "txn_date": "2025-01-10",
                "units": "100.0000",
                "nav": "50.00000000",
                "amount": "5000.00",
                "notes": "Initial lump sum",
                "raw": {
                    "txn_date": "2025-01-10",
                    "scheme_code": "122639",
                    "txn_type": "buy",
                    "units": "100",
                    "nav": "50",
                    "amount": "5000",
                },
                "messages": [],
            }
        ],
        "has_more": False,
    }

    import_history_data = [import_summary_data]

    error_import_file_invalid = {
        "code": "IMPORT_FILE_INVALID",
        "message": "Invalid import file format",
        "details": None,
    }

    error_import_file_too_large = {
        "code": "IMPORT_FILE_TOO_LARGE",
        "message": "Import file exceeds maximum allowed size",
        "details": {"max_bytes": 2097152},
    }

    error_import_template_mismatch = {
        "code": "IMPORT_TEMPLATE_MISMATCH",
        "message": "Missing required columns in template header",
        "details": {"missing_headers": ["txn_type"]},
    }

    error_import_has_errors = {
        "code": "IMPORT_HAS_ERRORS",
        "message": "Import contains invalid rows",
        "details": {"rows_error": 9, "will_import": 1},
    }

    error_import_stale = {
        "code": "IMPORT_STALE",
        "message": "Import preview is stale due to recent ledger changes",
        "details": None,
    }

    error_import_nothing_to_import = {
        "code": "IMPORT_NOTHING_TO_IMPORT",
        "message": "No rows to import",
        "details": None,
    }

    error_import_already_committed = {
        "code": "IMPORT_ALREADY_COMMITTED",
        "message": "Import has already been committed",
        "details": None,
    }

    # 13. Phase 5 Valuation, Summary, and Series Fixtures
    val_fund_summary = {
        "name": "Parag Parikh Flexi Cap Fund",
        "amc": "PPFAS Mutual Fund",
        "asset_class": "equity",
        "sub_category": "flexi-cap",
        "plan_type": "direct",
        "option_type": "growth",
    }

    valuation_data = {
        "as_of": "2026-11-14",
        "items": [
            {
                "scheme_code": 122639,
                "fund": val_fund_summary,
                "units": "120.0000",
                "avg_cost": "53.3333",
                "cost_basis": "6400.00",
                "nav": "80.00000000",
                "nav_date": "2026-11-14",
                "nav_source": "amfi_latest",
                "nav_age_days": 0,
                "is_stale": False,
                "nav_older_than_ledger": False,
                "current_value": "9600.00",
                "unrealized_gain": "3200.00",
                "unrealized_gain_pct": "50.00",
                "realized_gain": "500.00",
                "xirr": {
                    "rate": "0.100000",
                    "reason": None,
                    "short_period": False,
                    "ambiguous": False,
                    "flows_count": 4,
                    "first_flow_date": "2024-01-15",
                    "last_flow_date": "2026-11-14",
                    "excluded_funds": 0,
                },
                "is_closed": False,
            }
        ],
        "totals": {
            "cost_basis": "6400.00",
            "current_value": "9600.00",
            "unrealized_gain": "3200.00",
            "unrealized_gain_pct": "50.00",
            "realized_gain": "500.00",
            "total_gain": "3700.00",
            "open_positions": 1,
            "fallback_positions": 0,
            "stale_positions": 0,
            "xirr": {
                "rate": "0.100000",
                "reason": None,
                "short_period": False,
                "ambiguous": False,
                "flows_count": 4,
                "first_flow_date": "2024-01-15",
                "last_flow_date": "2026-11-14",
                "excluded_funds": 0,
            },
        },
    }

    valuation_with_fallback = {
        "as_of": "2026-11-14",
        "items": [
            {
                "scheme_code": 999888,
                "fund": {
                    "name": "Fallback Test Fund",
                    "amc": "Test AMC",
                    "asset_class": "debt",
                    "sub_category": "liquid",
                    "plan_type": "direct",
                    "option_type": "growth",
                },
                "units": "50.0000",
                "avg_cost": "100.0000",
                "cost_basis": "5000.00",
                "nav": "100.00000000",
                "nav_date": None,
                "nav_source": "fallback_cost",
                "nav_age_days": 0,
                "is_stale": False,
                "nav_older_than_ledger": True,
                "current_value": "5000.00",
                "unrealized_gain": "0.00",
                "unrealized_gain_pct": "0.00",
                "realized_gain": "0.00",
                "xirr": {
                    "rate": None,
                    "reason": "NO_NAV_DATA",
                    "short_period": False,
                    "ambiguous": False,
                    "flows_count": 1,
                    "first_flow_date": "2026-01-01",
                    "last_flow_date": "2026-01-01",
                    "excluded_funds": 0,
                },
                "is_closed": False,
            }
        ],
        "totals": {
            "cost_basis": "5000.00",
            "current_value": "5000.00",
            "unrealized_gain": "0.00",
            "unrealized_gain_pct": "0.00",
            "realized_gain": "0.00",
            "total_gain": "0.00",
            "open_positions": 1,
            "fallback_positions": 1,
            "stale_positions": 0,
            "xirr": {
                "rate": None,
                "reason": "NO_NAV_DATA",
                "short_period": False,
                "ambiguous": False,
                "flows_count": 1,
                "first_flow_date": "2026-01-01",
                "last_flow_date": "2026-01-01",
                "excluded_funds": 1,
            },
        },
    }

    valuation_with_stale = {
        "as_of": "2026-10-30",
        "items": [
            {
                "scheme_code": 122639,
                "fund": val_fund_summary,
                "units": "10.0000",
                "avg_cost": "50.0000",
                "cost_basis": "500.00",
                "nav": "60.00000000",
                "nav_date": "2026-10-30",
                "nav_source": "amfi_latest",
                "nav_age_days": 15,
                "is_stale": True,
                "nav_older_than_ledger": False,
                "current_value": "600.00",
                "unrealized_gain": "100.00",
                "unrealized_gain_pct": "20.00",
                "realized_gain": "0.00",
                "xirr": {
                    "rate": "0.150000",
                    "reason": None,
                    "short_period": True,
                    "ambiguous": False,
                    "flows_count": 2,
                    "first_flow_date": "2026-06-01",
                    "last_flow_date": "2026-10-30",
                    "excluded_funds": 0,
                },
                "is_closed": False,
            }
        ],
        "totals": {
            "cost_basis": "500.00",
            "current_value": "600.00",
            "unrealized_gain": "100.00",
            "unrealized_gain_pct": "20.00",
            "realized_gain": "0.00",
            "total_gain": "100.00",
            "open_positions": 1,
            "fallback_positions": 0,
            "stale_positions": 1,
            "xirr": {
                "rate": "0.150000",
                "reason": None,
                "short_period": True,
                "ambiguous": False,
                "flows_count": 2,
                "first_flow_date": "2026-06-01",
                "last_flow_date": "2026-10-30",
                "excluded_funds": 0,
            },
        },
    }

    valuation_with_xirr_null = {
        "as_of": "2026-11-14",
        "items": [
            {
                "scheme_code": 122639,
                "fund": val_fund_summary,
                "units": "10.0000",
                "avg_cost": "50.0000",
                "cost_basis": "500.00",
                "nav": "55.00000000",
                "nav_date": "2026-11-14",
                "nav_source": "amfi_latest",
                "nav_age_days": 0,
                "is_stale": False,
                "nav_older_than_ledger": False,
                "current_value": "550.00",
                "unrealized_gain": "50.00",
                "unrealized_gain_pct": "10.00",
                "realized_gain": "0.00",
                "xirr": {
                    "rate": None,
                    "reason": "PERIOD_TOO_SHORT",
                    "short_period": True,
                    "ambiguous": False,
                    "flows_count": 2,
                    "first_flow_date": "2026-11-01",
                    "last_flow_date": "2026-11-14",
                    "excluded_funds": 0,
                },
                "is_closed": False,
            }
        ],
        "totals": {
            "cost_basis": "500.00",
            "current_value": "550.00",
            "unrealized_gain": "50.00",
            "unrealized_gain_pct": "10.00",
            "realized_gain": "0.00",
            "total_gain": "50.00",
            "open_positions": 1,
            "fallback_positions": 0,
            "stale_positions": 0,
            "xirr": {
                "rate": None,
                "reason": "PERIOD_TOO_SHORT",
                "short_period": True,
                "ambiguous": False,
                "flows_count": 2,
                "first_flow_date": "2026-11-01",
                "last_flow_date": "2026-11-14",
                "excluded_funds": 0,
            },
        },
    }

    valuation_with_ambiguous_xirr = {
        "as_of": "2026-11-14",
        "items": [
            {
                "scheme_code": 122639,
                "fund": val_fund_summary,
                "units": "10.0000",
                "avg_cost": "50.0000",
                "cost_basis": "500.00",
                "nav": "60.00000000",
                "nav_date": "2026-11-14",
                "nav_source": "amfi_latest",
                "nav_age_days": 0,
                "is_stale": False,
                "nav_older_than_ledger": False,
                "current_value": "600.00",
                "unrealized_gain": "100.00",
                "unrealized_gain_pct": "20.00",
                "realized_gain": "0.00",
                "xirr": {
                    "rate": "0.100000",
                    "reason": None,
                    "short_period": False,
                    "ambiguous": True,
                    "flows_count": 3,
                    "first_flow_date": "2024-01-01",
                    "last_flow_date": "2026-11-14",
                    "excluded_funds": 0,
                },
                "is_closed": False,
            }
        ],
        "totals": {
            "cost_basis": "500.00",
            "current_value": "600.00",
            "unrealized_gain": "100.00",
            "unrealized_gain_pct": "20.00",
            "realized_gain": "0.00",
            "total_gain": "100.00",
            "open_positions": 1,
            "fallback_positions": 0,
            "stale_positions": 0,
            "xirr": {
                "rate": "0.100000",
                "reason": None,
                "short_period": False,
                "ambiguous": True,
                "flows_count": 3,
                "first_flow_date": "2024-01-01",
                "last_flow_date": "2026-11-14",
                "excluded_funds": 0,
            },
        },
    }

    val_totals: dict[str, Any] = valuation_data["totals"]  # type: ignore[assignment]
    valuation_summary_data = {
        "as_of": "2026-11-14",
        "totals": val_totals,
        "portfolios": [
            {
                "id": portfolio_id,
                "name": "Retirement",
                "cost_basis": "6400.00",
                "current_value": "9600.00",
                "unrealized_gain": "3200.00",
                "unrealized_gain_pct": "50.00",
                "realized_gain": "500.00",
                "total_gain": "3700.00",
                "open_positions": 1,
                "fallback_positions": 0,
                "stale_positions": 0,
                "xirr": val_totals["xirr"],
            }
        ],
        "allocation": {
            "by_asset_class": [
                {
                    "asset_class": "equity",
                    "current_value": "9600.00",
                    "percent": "100.00",
                }
            ],
            "by_sub_category": [
                {
                    "sub_category": "flexi-cap",
                    "current_value": "9600.00",
                    "percent": "100.00",
                }
            ],
        },
        "top_holdings": [
            {
                "scheme_code": 122639,
                "fund": val_fund_summary,
                "units": "120.0000",
                "current_value": "9600.00",
                "unrealized_gain": "3200.00",
            }
        ],
        "counts": {
            "portfolios": 1,
            "open_positions": 1,
            "fallback_positions": 0,
            "stale_positions": 0,
        },
    }

    value_series_data = {
        "range": "1y",
        "start_date": "2025-11-14",
        "end_date": "2026-11-14",
        "points": [
            {
                "date": "2025-11-14",
                "value": "5000.00",
                "cost_basis": "5000.00",
            },
            {
                "date": "2026-11-14",
                "value": "9600.00",
                "cost_basis": "6400.00",
            },
        ],
    }

    # ---------------------------------------------------------
    # Phase 6: Rebalancing, Risk Scoring, and Goals Fixtures
    # ---------------------------------------------------------
    disclaimer_text = (
        "For educational and informational purposes only. "
        "Not investment advice. Projections do not account for taxes, exit loads, or market volatility."
    )
    risk_methodology_note = (
        "The 4-factor risk score is calculated at the category level and is approximate. "
        "It evaluates asset class equity exposure, small-cap concentration, single-fund concentration, "
        "and category-level historical volatility. It is not based on individual portfolio holdings "
        "or securities and does not constitute investment advice."
    )

    rebalance_data = {
        "portfolio_id": portfolio_id,
        "as_of": "2026-11-24",
        "total_value": "100000.00",
        "drift_score": "10.0000",
        "reason": None,
        "thresholds": {
            "min_amount": "500.00",
            "min_class_drift_pct": "1.00",
        },
        "rows": [
            {
                "asset_class": "equity",
                "has_target": True,
                "current_value": "70000.00",
                "current_pct": "70.00",
                "target_pct": "60.00",
                "target_value": "60000.00",
                "difference": "-10000.00",
                "class_drift": "10.00",
                "action": "sell",
                "amount": "10000.00",
            },
            {
                "asset_class": "debt",
                "has_target": True,
                "current_value": "20000.00",
                "current_pct": "20.00",
                "target_pct": "30.00",
                "target_value": "30000.00",
                "difference": "10000.00",
                "class_drift": "10.00",
                "action": "buy",
                "amount": "10000.00",
            },
            {
                "asset_class": "gold",
                "has_target": True,
                "current_value": "10000.00",
                "current_pct": "10.00",
                "target_pct": "10.00",
                "target_value": "10000.00",
                "difference": "0.00",
                "class_drift": "0.00",
                "action": "hold",
                "amount": None,
            },
        ],
        "suggestions": [
            {
                "asset_class": "equity",
                "action": "sell",
                "amount": "10000.00",
                "reason": "Target 60.00% vs current 70.00%",
            },
            {
                "asset_class": "debt",
                "action": "buy",
                "amount": "10000.00",
                "reason": "Target 30.00% vs current 20.00%",
            },
        ],
        "flags": {
            "fallback_positions": 0,
            "stale_positions": 0,
        },
        "methodology_version": 1,
        "disclaimer": disclaimer_text,
    }

    rebalance_no_targets: dict[str, Any] = {
        "portfolio_id": portfolio_id,
        "as_of": "2026-11-24",
        "total_value": "0.00",
        "drift_score": None,
        "reason": "NO_TARGETS",
        "thresholds": {
            "min_amount": "500.00",
            "min_class_drift_pct": "1.00",
        },
        "rows": [],
        "suggestions": [],
        "flags": {
            "fallback_positions": 0,
            "stale_positions": 0,
        },
        "methodology_version": 1,
        "disclaimer": disclaimer_text,
    }

    rebalance_no_holdings: dict[str, Any] = {
        "portfolio_id": portfolio_id,
        "as_of": "2026-11-24",
        "total_value": "0.00",
        "drift_score": None,
        "reason": "NO_HOLDINGS",
        "thresholds": {
            "min_amount": "500.00",
            "min_class_drift_pct": "1.00",
        },
        "rows": [],
        "suggestions": [],
        "flags": {
            "fallback_positions": 0,
            "stale_positions": 0,
        },
        "methodology_version": 1,
        "disclaimer": disclaimer_text,
    }

    run_summary_item = {
        "id": "44444444-4444-4444-4444-444444444441",
        "portfolio_id": portfolio_id,
        "created_at": "2026-11-24T10:00:00Z",
        "as_of": "2026-11-24",
        "total_value": "100000.00",
        "drift_score": "10.0000",
        "suggestions_count": 2,
        "methodology_version": 1,
    }

    rebalance_runs_list = {
        "items": [run_summary_item],
        "has_more": False,
    }

    rebalance_run_detail = {
        **run_summary_item,
        "snapshot": rebalance_data,
    }

    risk_data = {
        "scope": "portfolio",
        "portfolio_id": portfolio_id,
        "as_of": "2026-11-24",
        "score": 48,
        "label": "Moderate",
        "reason": None,
        "total_value": "100000.00",
        "factors": [
            {
                "key": "equity",
                "score": "24.00",
                "max": 40,
                "detail": {"share_pct": "60.00"},
                "explanation": "Effective equity exposure of 60.00% contributes 24.00 points.",
            },
            {
                "key": "small_cap",
                "score": "5.00",
                "max": 25,
                "detail": {"share_pct": "20.00"},
                "explanation": "Small-cap equity allocation of 20.00% contributes 5.00 points.",
            },
            {
                "key": "concentration",
                "score": "13.00",
                "max": 20,
                "detail": {"share_pct": "40.00"},
                "explanation": "Largest single fund accounts for 40.00% of portfolio (13 points).",
            },
            {
                "key": "volatility",
                "score": "5.90",
                "max": 15,
                "detail": {"points": "5.90"},
                "explanation": "Weighted category volatility score is 5.90 out of 15.",
            },
        ],
        "largest_holding": {
            "scheme_code": 122639,
            "name": "Parag Parikh Flexi Cap Fund",
            "share_pct": "40.00",
        },
        "flags": {
            "fallback_positions": 0,
            "stale_positions": 0,
            "hybrid_equity_estimated": False,
        },
        "methodology_version": 1,
        "methodology_note": risk_methodology_note,
        "disclaimer": disclaimer_text,
    }

    risk_summary_data = {
        "overall": risk_data,
        "portfolios": [
            {
                "portfolio_id": portfolio_id,
                "portfolio_name": "Retirement",
                "score": 48,
                "label": "Moderate",
                "reason": None,
                "total_value": "100000.00",
            }
        ],
        "as_of": "2026-11-24",
    }

    risk_with_reason: dict[str, Any] = {
        "scope": "portfolio",
        "portfolio_id": portfolio_id,
        "as_of": "2026-11-24",
        "score": None,
        "label": None,
        "reason": "NO_HOLDINGS",
        "total_value": "0.00",
        "factors": [],
        "largest_holding": None,
        "flags": {
            "fallback_positions": 0,
            "stale_positions": 0,
            "hybrid_equity_estimated": False,
        },
        "methodology_version": 1,
        "methodology_note": risk_methodology_note,
        "disclaimer": disclaimer_text,
    }

    goal_detail_data = {
        "id": "55555555-5555-5555-5555-555555555551",
        "name": "House Down Payment",
        "target_amount": "250000.00",
        "target_date": "2027-11-24",
        "months_remaining": 12,
        "status": "off_track",
        "inputs": {
            "manual_current_value": "100000.00",
            "linked_portfolios_value": "0.00",
            "current_value": "100000.00",
            "manual_monthly_sip": "10000.00",
            "linked_sips_monthly": "0.00",
            "monthly_sip": "10000.00",
        },
        "projection": {
            "assumed_annual_return_pct": "12.00",
            "projected_value": "240775.78",
            "shortfall": "9224.22",
            "required_sip": "10720.12",
            "additional_monthly_needed": "720.12",
            "progress_pct": "40.00",
        },
        "linked_portfolios": [],
        "linked_sips": [],
        "flags": {
            "fallback_positions": 0,
            "stale_positions": 0,
            "shares_portfolios": False,
            "has_step_up_sips": False,
        },
        "as_of": "2026-11-24",
        "disclaimer": disclaimer_text,
        "created_at": "2026-11-24T00:00:00Z",
    }

    goal_preview_data = {
        **goal_detail_data,
        "id": None,
        "created_at": None,
    }

    goals_list_data = [goal_detail_data]

    # Error fixtures (Phase 6)
    error_rebalance_no_targets = {
        "code": "REBALANCE_NO_TARGETS",
        "message": "Portfolio has no target allocations set",
    }
    error_rebalance_no_holdings = {
        "code": "REBALANCE_NO_HOLDINGS",
        "message": "Portfolio has no open holdings",
    }
    error_goal_invalid_date = {
        "code": "GOAL_INVALID_DATE",
        "message": "Target date must be in the future and within 60 years",
    }
    error_goal_limit_reached = {
        "code": "GOAL_LIMIT_REACHED",
        "message": "Maximum number of goals reached",
    }
    error_goal_not_found = {
        "code": "GOAL_NOT_FOUND",
        "message": "Goal not found",
    }

    # Assistant fixtures (Phase 7)
    conv_id = "44444444-4444-4444-4444-444444444441"
    msg_user_id = "55555555-5555-5555-5555-555555555551"
    msg_asst_id = "55555555-5555-5555-5555-555555555552"

    assistant_status_data = {
        "configured": True,
        "provider": "fake",
        "model": "gpt-4o-mini",
        "daily_budget_tokens": 200000,
        "daily_used_tokens": 1500,
        "daily_remaining_tokens": 198500,
    }

    assistant_conversations_data = {
        "items": [
            {
                "id": conv_id,
                "title": "Portfolio valuation query",
                "message_count": 2,
                "created_at": "2026-11-24T10:00:00Z",
                "updated_at": "2026-11-24T10:01:00Z",
            }
        ],
        "has_more": False,
    }

    assistant_conversation_detail_data = {
        "id": conv_id,
        "title": "Portfolio valuation query",
        "message_count": 2,
        "created_at": "2026-11-24T10:00:00Z",
        "updated_at": "2026-11-24T10:01:00Z",
        "messages": [
            {
                "id": msg_user_id,
                "conversation_id": conv_id,
                "role": "user",
                "content": "What is my portfolio worth?",
                "status": "complete",
                "tool_trace": [],
                "ungrounded_numbers": [],
                "citations": [],
                "citation_issues": [],
                "prompt_version": 2,
                "created_at": "2026-11-24T10:00:00Z",
            },
            {
                "id": msg_asst_id,
                "conversation_id": conv_id,
                "role": "assistant",
                "content": "Your portfolio is worth ₹1,25,000.00 across all holdings.",
                "status": "complete",
                "tool_trace": [
                    {
                        "id": "call_val_1",
                        "name": "get_valuation",
                        "args": {"portfolio_id": "all"},
                        "output": {"total_value": "125000.00", "currency": "INR"},
                        "duration_ms": 120,
                    }
                ],
                "ungrounded_numbers": [],
                "citations": [
                    {
                        "n": 1,
                        "document_id": "66666666-6666-6666-6666-666666666661",
                        "title": "Synthetic Growth Fund Factsheet",
                        "page": 1,
                        "section": "FUND OVERVIEW",
                        "chunk_id": "77777777-7777-7777-7777-777777777771",
                        "snippet": "Exit load: 1% if redeemed within 365 days of allotment; nil thereafter.",
                        "as_of_date": "2026-09-30",
                    }
                ],
                "citation_issues": [],
                "prompt_version": 2,
                "created_at": "2026-11-24T10:00:05Z",
            },
        ],
    }

    assistant_usage_data = {
        "total_requests": 12,
        "total_input_tokens": 4500,
        "total_output_tokens": 1200,
        "total_cost_usd": "0.00285",
        "p50_latency_ms": 350.0,
        "p95_latency_ms": 820.0,
        "p50_ttft_ms": 120.0,
        "p95_ttft_ms": 250.0,
        "daily_usage": [
            {
                "date": "2026-11-24",
                "requests": 12,
                "input_tokens": 4500,
                "output_tokens": 1200,
                "cost_usd": "0.00285",
            }
        ],
    }

    assistant_parse_goal_data = {
        "name": "Retirement Fund",
        "target_amount": "25000000.00",
        "target_date": "2036-11-24",
        "category": "retirement",
        "confidence": 0.95,
        "suggested_portfolio_ids": [],
        "extracted_horizon_months": None,
    }

    assistant_sse_stream_data = [
        {"event": "message_start", "data": {"message_id": msg_asst_id, "role": "assistant"}},
        {
            "event": "tool_start",
            "data": {
                "tool_call_id": "call_val_1",
                "tool_name": "get_valuation",
                "args": {"portfolio_id": "all"},
            },
        },
        {
            "event": "tool_result",
            "data": {
                "tool_call_id": "call_val_1",
                "tool_name": "get_valuation",
                "output": {"total_value": "125000.00"},
                "duration_ms": 120,
                "is_error": False,
            },
        },
        {"event": "text_delta", "data": {"text": "Your portfolio is worth ₹1,25,000.00."}},
        {
            "event": "message_complete",
            "data": {
                "message_id": msg_asst_id,
                "status": "complete",
                "finish_reason": "stop",
                "ungrounded_numbers": [],
                "citations": [
                    {
                        "n": 1,
                        "document_id": "66666666-6666-6666-6666-666666666661",
                        "title": "Synthetic Growth Fund Factsheet",
                        "page": 1,
                        "section": "FUND OVERVIEW",
                        "chunk_id": "77777777-7777-7777-7777-777777777771",
                        "snippet": "Exit load: 1% if redeemed within 365 days of allotment; nil thereafter.",
                        "as_of_date": "2026-09-30",
                    }
                ],
                "citation_issues": [],
                "usage": {
                    "input_tokens": 120,
                    "output_tokens": 25,
                    "latency_ms": 350,
                    "ttft_ms": 120,
                },
            },
        },
    ]

    error_assistant_not_configured = {
        "code": "ASSISTANT_NOT_CONFIGURED",
        "message": "AI Assistant is not configured",
    }
    error_assistant_budget_exceeded = {
        "code": "ASSISTANT_BUDGET_EXCEEDED",
        "message": "Daily assistant token budget exceeded",
    }
    error_assistant_busy = {
        "code": "ASSISTANT_BUSY",
        "message": "Another request is already in progress for this conversation",
    }
    error_conversation_limit_reached = {
        "code": "CONVERSATION_LIMIT_REACHED",
        "message": "Maximum conversations limit reached",
    }
    error_conversation_not_found = {
        "code": "CONVERSATION_NOT_FOUND",
        "message": "Conversation not found",
    }
    error_conversation_full = {
        "code": "CONVERSATION_FULL",
        "message": "Conversation has reached maximum limit of 200 messages",
    }
    error_goal_parse_failed = {
        "code": "GOAL_PARSE_FAILED",
        "message": "Could not extract financial goal parameters from text",
    }

    # 8. Phase 8: Document RAG (executed with pure chunker + FakeEmbedder + FakeClient semantics)
    doc_id = "66666666-6666-6666-6666-666666666661"
    chunk_id = "77777777-7777-7777-7777-777777777771"

    document_detail_data = {
        "id": doc_id,
        "title": "Synthetic Growth Fund Factsheet",
        "doc_type": "factsheet",
        "fund": {
            "scheme_code": 999101,
            "name": "FolioPilot Synthetic Valuation Fund",
        },
        "as_of_date": "2026-09-30",
        "filename": "synthetic-growth-factsheet.pdf",
        "file_size": 2765,
        "page_count": 2,
        "status": "ready",
        "failure_code": None,
        "chunk_count": 3,
        "embedding_status": "done",
        "embedding_model": "fake-hash-64",
        "created_at": "2026-11-28T09:00:00Z",
    }
    documents_list_data = {
        "items": [document_detail_data],
        "has_more": False,
    }
    document_chunks_data = {
        "items": [
            {
                "chunk_index": 0,
                "page_number": 1,
                "chunk_type": "text",
                "section": "FUND OVERVIEW",
                "text": "Exit load: 1% if redeemed within 365 days of allotment; nil thereafter.",
                "char_count": 71,
                "has_embedding": True,
            },
            {
                "chunk_index": 2,
                "page_number": 2,
                "chunk_type": "table",
                "section": "FUND OVERVIEW",
                "text": "Holding | Weight (%)\nAlpha Ltd | 11.20\nBeta Ltd | 10.80",
                "char_count": 56,
                "has_embedding": True,
            },
        ],
        "has_more": False,
    }
    document_search_results_data = {
        "retrieval_mode": "hybrid",
        "reason": None,
        "flags": {"embedding_unavailable": False},
        "passages": [
            {
                "chunk_id": chunk_id,
                "document_id": doc_id,
                "title": "Synthetic Growth Fund Factsheet",
                "doc_type": "factsheet",
                "scheme_code": 999101,
                "fund_name": "FolioPilot Synthetic Valuation Fund",
                "as_of_date": "2026-09-30",
                "page": 1,
                "section": "FUND OVERVIEW",
                "chunk_type": "text",
                "text": "Exit load: 1% if redeemed within 365 days of allotment; nil thereafter.",
                "scores": {
                    "rrf": "0.032522",
                    "cosine": "0.7812",
                    "keyword_overlap": "0.4000",
                },
            }
        ],
    }
    document_search_no_docs_data = {
        "retrieval_mode": "keyword_only",
        "reason": "NO_DOCUMENTS",
        "flags": {"embedding_unavailable": False},
        "passages": [],
    }
    document_search_no_relevant_data = {
        "retrieval_mode": "hybrid",
        "reason": "NO_RELEVANT_DOCUMENTS",
        "flags": {"embedding_unavailable": False},
        "passages": [],
    }
    document_status_data = {
        "embedding_provider": "fake",
        "embedding_model": "fake-hash-64",
        "retrieval_mode": "hybrid",
        "documents_ready": 1,
        "chunks_total": 3,
        "chunks_embedded": 3,
        "limits": {
            "max_bytes": 10485760,
            "max_pages": 60,
            "max_chunks": 1500,
            "max_documents_per_user": 50,
            "max_chunks_per_user": 20000,
            "uploads_per_hour": 20,
        },
    }

    error_document_not_found = {
        "code": "DOCUMENT_NOT_FOUND",
        "message": "Document not found",
    }
    error_document_file_invalid = {
        "code": "DOCUMENT_FILE_INVALID",
        "message": "Uploaded file does not have a valid %PDF- signature",
        "details": {"reason": "not_a_pdf"},
    }
    error_document_too_large = {
        "code": "DOCUMENT_TOO_LARGE",
        "message": "Upload exceeds maximum allowed size of 10485760 bytes",
    }
    error_document_duplicate = {
        "code": "DOCUMENT_DUPLICATE",
        "message": "An identical PDF has already been uploaded",
        "details": {"existing_document_id": doc_id},
    }
    error_document_limit_reached = {
        "code": "DOCUMENT_LIMIT_REACHED",
        "message": "Maximum document limit (50) reached",
    }
    error_document_not_ready = {
        "code": "DOCUMENT_NOT_READY",
        "message": "Document is in 'queued' state and chunks are not available yet",
    }
    error_embeddings_not_configured = {
        "code": "EMBEDDINGS_NOT_CONFIGURED",
        "message": "No embedding provider configured on this server.",
    }
    error_embedding_model_changed = {
        "code": "EMBEDDING_MODEL_CHANGED",
        "message": "Configured embedding model differs from existing chunks. Run 'make reembed'.",
    }

    # --- Phase 10: SIP Health, Benchmark Comparison, Cost Drag & Goal Probability ---
    as_of_p10 = date(2026, 4, 15)
    sip_summary_p10, sip_items_p10 = evaluate_portfolio_sip_health(
        [
            SipHealthInput(
                sip_id=UUID("66666666-6666-6666-6666-666666666661"),
                scheme_code=122639,
                fund_name="Parag Parikh Flexi Cap Fund",
                amount=Decimal("10000.00"),
                day_of_month=5,
                start_date=date(2026, 1, 5),
                end_date=None,
                step_up_percent=Decimal("0.00"),
                pauses=[],
                installments=[
                    SipInstallmentHealthInput(
                        due_date=date(2026, 1, 5),
                        status="executed",
                        executed_amount=Decimal("10000.00"),
                        executed_units=Decimal("300.0000"),
                    ),
                    SipInstallmentHealthInput(
                        due_date=date(2026, 2, 5),
                        status="executed",
                        executed_amount=Decimal("10000.00"),
                        executed_units=Decimal("295.0000"),
                    ),
                    SipInstallmentHealthInput(
                        due_date=date(2026, 3, 5),
                        status="executed",
                        executed_amount=Decimal("10000.00"),
                        executed_units=Decimal("292.0000"),
                    ),
                    SipInstallmentHealthInput(
                        due_date=date(2026, 4, 5),
                        status="pending",
                    ),
                ],
            )
        ],
        today_ist=as_of_p10,
    )
    what_if_p10 = what_if_stop(
        monthly_amount=Decimal("10000.00"),
        months_total=12,
        stop_after_months=6,
        annual_return_pct=Decimal("12.00"),
    )
    sip_health_data = {
        "portfolio_id": portfolio_id,
        "as_of": as_of_p10.isoformat(),
        "summary": {
            "total_sips": sip_summary_p10.total_sips,
            "healthy_count": sip_summary_p10.healthy_count,
            "attention_count": sip_summary_p10.attention_count,
            "at_risk_count": sip_summary_p10.at_risk_count,
            "expected_installments": sip_summary_p10.expected_installments,
            "executed": sip_summary_p10.executed,
            "skipped": sip_summary_p10.skipped,
            "pending_delayed": sip_summary_p10.pending_delayed,
            "missed": sip_summary_p10.missed,
            "overall_adherence_pct": (
                str(sip_summary_p10.overall_adherence_pct)
                if sip_summary_p10.overall_adherence_pct is not None
                else None
            ),
        },
        "sips": [
            {
                "sip_id": str(it.sip_id),
                "scheme_code": it.scheme_code,
                "fund_name": it.fund_name,
                "status": it.status,
                "health_label": it.health_label,
                "expected_installments": it.expected_installments,
                "executed": it.executed,
                "skipped": it.skipped,
                "pending_delayed": it.pending_delayed,
                "missed": it.missed,
                "adherence_pct": str(it.adherence_pct) if it.adherence_pct is not None else None,
                "current_streak": it.current_streak,
                "total_invested": str(it.total_invested),
                "units_acquired": str(it.units_acquired),
                "next_due_date": it.next_due_date.isoformat() if it.next_due_date else None,
            }
            for it in sip_items_p10
        ],
        "what_if": {
            "monthly_amount": str(what_if_p10.monthly_amount),
            "months_total": what_if_p10.months_total,
            "stop_after_months": what_if_p10.stop_after_months,
            "annual_return_pct": str(what_if_p10.annual_return_pct),
            "stopped_corpus": str(what_if_p10.stopped_corpus),
            "continuing_corpus": str(what_if_p10.continuing_corpus),
            "difference": str(what_if_p10.difference),
        },
    }

    cmp_p10 = compute_benchmark_comparison(
        txns=[
            BenchmarkTxnInput(txn_date=date(2025, 1, 1), txn_type="buy", amount=Decimal("1000.00")),
            BenchmarkTxnInput(txn_date=date(2025, 7, 1), txn_type="buy", amount=Decimal("1000.00")),
        ],
        benchmark_nav_points=[
            BenchmarkNavPoint(nav_date=date(2025, 1, 1), nav=Decimal("10.00")),
            BenchmarkNavPoint(nav_date=date(2025, 7, 1), nav=Decimal("20.00")),
            BenchmarkNavPoint(nav_date=date(2026, 4, 15), nav=Decimal("25.00")),
        ],
        portfolio_value=Decimal("3600.00"),
        portfolio_xirr=XirrResult(
            rate="0.680000",
            reason=None,
            short_period=False,
            ambiguous=False,
            flows_count=3,
            first_flow_date="2025-01-01",
            last_flow_date="2026-04-15",
            excluded_funds=0,
        ),
        terminal_date=as_of_p10,
    )
    benchmark_comparison_data = {
        "portfolio_id": portfolio_id,
        "benchmark": {
            "scheme_code": 120716,
            "name": "UTI Nifty 50 Index Fund - Direct Growth",
            "amc": "UTI Mutual Fund",
        },
        "as_of": as_of_p10.isoformat(),
        "benchmark_value": str(cmp_p10.benchmark_value),
        "portfolio_value": str(cmp_p10.portfolio_value),
        "difference": str(cmp_p10.difference),
        "benchmark_xirr": {
            "rate": cmp_p10.benchmark_xirr.rate,
            "reason": cmp_p10.benchmark_xirr.reason,
            "short_period": cmp_p10.benchmark_xirr.short_period,
            "ambiguous": cmp_p10.benchmark_xirr.ambiguous,
            "flows_count": cmp_p10.benchmark_xirr.flows_count,
            "first_flow_date": cmp_p10.benchmark_xirr.first_flow_date,
            "last_flow_date": cmp_p10.benchmark_xirr.last_flow_date,
            "excluded_funds": cmp_p10.benchmark_xirr.excluded_funds,
        },
        "portfolio_xirr": {
            "rate": cmp_p10.portfolio_xirr.rate,
            "reason": cmp_p10.portfolio_xirr.reason,
            "short_period": cmp_p10.portfolio_xirr.short_period,
            "ambiguous": cmp_p10.portfolio_xirr.ambiguous,
            "flows_count": cmp_p10.portfolio_xirr.flows_count,
            "first_flow_date": cmp_p10.portfolio_xirr.first_flow_date,
            "last_flow_date": cmp_p10.portfolio_xirr.last_flow_date,
            "excluded_funds": cmp_p10.portfolio_xirr.excluded_funds,
        },
        "xirr_difference": cmp_p10.xirr_difference,
        "benchmark_units": str(cmp_p10.benchmark_units.quantize(Decimal("0.0001"))),
        "terminal_nav": str(cmp_p10.terminal_nav) if cmp_p10.terminal_nav is not None else None,
        "terminal_nav_date": (
            cmp_p10.terminal_nav_date.isoformat() if cmp_p10.terminal_nav_date else None
        ),
        "flags": {
            "benchmark_insufficient_units": cmp_p10.flags.benchmark_insufficient_units,
            "benchmark_history_starts_late": cmp_p10.flags.benchmark_history_starts_late,
            "nav_gap_days": cmp_p10.flags.nav_gap_days,
            "nav_gap_count": cmp_p10.flags.nav_gap_count,
        },
    }

    fund_costs_data = {
        "items": [
            {
                "scheme_code": 122639,
                "fund_name": "Parag Parikh Flexi Cap Fund",
                "asset_class": "equity",
                "expense_ratio_pct": "0.63",
                "updated_at": "2026-04-15T10:00:00Z",
            }
        ],
        "note": COST_DRAG_USER_ENTERED_NOTE,
    }

    drag_p10 = compute_portfolio_cost_drag(
        [
            CostDragPositionInput(
                scheme_code=122639,
                fund_name="Parag Parikh Flexi Cap Fund",
                asset_class="equity",
                current_value=Decimal("100000.00"),
                expense_ratio_pct=Decimal("1.00"),
            )
        ],
        gross_return_pct=Decimal("10.00"),
        years=2,
    )
    cost_drag_data = {
        "portfolio_id": portfolio_id,
        "years": drag_p10.years,
        "gross_return_pct": str(drag_p10.gross_return_pct),
        "total_portfolio_value": str(drag_p10.total_portfolio_value),
        "covered_value": str(drag_p10.covered_value),
        "weighted_avg_ter_pct": (
            str(drag_p10.weighted_avg_ter_pct)
            if drag_p10.weighted_avg_ter_pct is not None
            else None
        ),
        "total_annual_cost_inr": str(drag_p10.total_annual_cost_inr),
        "total_projected_drag_inr": str(drag_p10.total_projected_drag_inr),
        "funds": [
            {
                "scheme_code": r.scheme_code,
                "fund_name": r.fund_name,
                "asset_class": r.asset_class,
                "position_value": str(r.position_value),
                "expense_ratio_pct": (
                    str(r.expense_ratio_pct) if r.expense_ratio_pct is not None else None
                ),
                "annual_cost_inr": str(r.annual_cost_inr)
                if r.annual_cost_inr is not None
                else None,
                "projected_drag_inr": (
                    str(r.projected_drag_inr) if r.projected_drag_inr is not None else None
                ),
                "has_ter": r.has_ter,
            }
            for r in drag_p10.funds
        ],
        "missing_ter_funds": drag_p10.missing_ter_funds,
        "note": COST_DRAG_USER_ENTERED_NOTE,
    }

    mc_assumptions_p10 = derive_default_assumptions({"equity": Decimal("100000.00")})
    mc_p10 = simulate_goal_probability(
        current_value=Decimal("100000.00"),
        monthly_sip=Decimal("10000.00"),
        target_amount=Decimal("250000.00"),
        months=12,
        assumptions=mc_assumptions_p10,
        paths=1000,
        seed=42,
    )
    goal_probability_data = {
        "goal_id": "77777777-7777-7777-7777-777777777771",
        "goal_name": "House Down Payment",
        "target_amount": "250000.00",
        "target_date": "2027-04-15",
        "months": mc_p10.months,
        "current_value": "100000.00",
        "monthly_sip": "10000.00",
        "probability_pct": str(mc_p10.probability_pct),
        "p10": str(mc_p10.p10),
        "p50": str(mc_p10.p50),
        "p90": str(mc_p10.p90),
        "mean": str(mc_p10.mean),
        "deterministic_projected_value": str(mc_p10.deterministic_projected_value),
        "paths": mc_p10.paths,
        "seed": mc_p10.seed,
        "assumptions": {
            "annual_return_pct": str(mc_p10.assumptions.annual_return_pct),
            "annual_vol_pct": str(mc_p10.assumptions.annual_vol_pct),
            "source": mc_p10.assumptions.source,
            "equity_pct": (
                str(mc_p10.assumptions.equity_pct)
                if mc_p10.assumptions.equity_pct is not None
                else None
            ),
            "note": mc_p10.assumptions.note,
        },
        "note": mc_p10.assumptions.note,
    }

    error_benchmark_not_tracked = {
        "code": "BENCHMARK_NOT_TRACKED",
        "message": "Benchmark scheme 120716 is not tracked yet. Track the fund first to populate NAV history.",
        "details": {"scheme_code": 120716},
    }
    error_benchmark_no_history = {
        "code": "BENCHMARK_NO_HISTORY",
        "message": "Benchmark scheme 120716 has no NAV history yet. Please wait for backfill to finish.",
        "details": {"scheme_code": 120716},
    }
    error_cost_input_invalid = {
        "code": "COST_INPUT_INVALID",
        "message": "Expense ratio must be between 0.00% and 5.00% with at most 2 decimal places.",
    }
    error_probability_input_invalid = {
        "code": "PROBABILITY_INPUT_INVALID",
        "message": "Cannot specify both assumptions and mix overrides at the same time.",
    }

    # --- Phase 11: Alerts, Notifications, Channels & Evaluation ---
    alert_rule_id = "88888888-8888-8888-8888-888888888881"
    alert_event_id = "88888888-8888-8888-8888-888888888882"
    alert_notif_id = "88888888-8888-8888-8888-888888888883"
    alert_channel_id = "88888888-8888-8888-8888-888888888884"
    alert_delivery_id = "88888888-8888-8888-8888-888888888885"

    drift_eval_p11 = evaluate_drift_above(
        portfolio_name="Retirement",
        threshold_pct=Decimal("5.00"),
        drift_score=Decimal("10.0000"),
        rebalance_reason=None,
        has_open_event=False,
    )
    alert_rules_list_data = {
        "items": [
            {
                "id": alert_rule_id,
                "rule_type": "DRIFT_ABOVE",
                "portfolio_id": portfolio_id,
                "portfolio_name": "Retirement",
                "goal_id": None,
                "goal_name": None,
                "threshold_pct": "5.00",
                "enabled": True,
                "has_open_event": True,
                "last_evaluated_at": "2026-11-29T01:45:00Z",
                "last_value": drift_eval_p11.last_value,
                "created_at": "2026-11-28T10:00:00Z",
                "updated_at": "2026-11-29T01:45:00Z",
            }
        ],
        "max_rules": 30,
    }
    alert_notifications_list_data = {
        "items": [
            {
                "id": alert_notif_id,
                "event_id": alert_event_id,
                "title": drift_eval_p11.title,
                "body": drift_eval_p11.message,
                "severity": drift_eval_p11.severity,
                "read_at": None,
                "created_at": "2026-11-29T01:45:00Z",
            }
        ],
        "has_more": False,
    }
    alert_unread_count_data = {"unread_count": 1}

    sample_secret_v1 = derive_channel_secret(
        "dev-webhook-signing-key-change-in-production-32chars",
        alert_channel_id,
        1,
    )
    sample_secret_v2 = derive_channel_secret(
        "dev-webhook-signing-key-change-in-production-32chars",
        alert_channel_id,
        2,
    )
    alert_channel_item = {
        "id": alert_channel_id,
        "kind": "webhook",
        "url_host": "hooks.example.com",
        "url": "https://hooks.example.com/foliopilot",
        "secret_version": 1,
        "enabled": True,
        "created_at": "2026-11-28T10:00:00Z",
        "updated_at": "2026-11-28T10:00:00Z",
        "recent_deliveries": [
            {
                "id": alert_delivery_id,
                "status": "sent",
                "attempts": 1,
                "last_status_code": 200,
                "last_error": None,
                "created_at": "2026-11-29T01:45:01Z",
            }
        ],
    }
    alert_channels_list_data = {
        "items": [alert_channel_item],
        "email_configured": False,
        "account_email": "investor@example.com",
        "max_webhooks": 3,
    }
    alert_channel_created_data = {
        "channel": alert_channel_item,
        "signing_secret": sample_secret_v1,
    }
    alert_secret_rotated_data = {
        "channel_id": alert_channel_id,
        "secret_version": 2,
        "signing_secret": sample_secret_v2,
    }
    alert_channel_test_data = {
        "channel_id": alert_channel_id,
        "delivery_id": alert_delivery_id,
        "status": "sent",
        "last_status_code": 200,
        "last_error": None,
    }
    alert_status_data = {
        "email_configured": False,
        "email_enabled": False,
        "webhooks_count": 1,
        "max_webhooks": 3,
        "rules_count": 1,
        "max_rules": 30,
        "unread_count": 1,
        "last_evaluated_at": "2026-11-29T01:45:00Z",
    }
    alert_evaluate_data = {
        "evaluated_rules": 1,
        "opened_events": 1,
        "renotified_events": 0,
        "resolved_events": 0,
        "notifications_created": 1,
        "deliveries_enqueued": 1,
        "skipped_rules": 0,
    }
    error_alert_rule_not_found = {"code": "ALERT_RULE_NOT_FOUND", "message": "Alert rule not found"}
    error_alert_rule_limit = {
        "code": "ALERT_RULE_LIMIT_REACHED",
        "message": "Maximum limit of 30 alert rules reached.",
    }
    error_alert_rule_duplicate = {
        "code": "ALERT_RULE_DUPLICATE",
        "message": "An alert rule of this type already exists for that target.",
    }
    error_alert_rule_invalid = {
        "code": "ALERT_RULE_INVALID",
        "message": "threshold_pct must be between 1.00 and 50.00.",
    }
    error_channel_not_found = {"code": "CHANNEL_NOT_FOUND", "message": "Alert channel not found"}
    error_channel_limit = {
        "code": "CHANNEL_LIMIT_REACHED",
        "message": "Maximum limit of 3 webhook channels reached.",
    }
    error_webhook_url_invalid = {
        "code": "WEBHOOK_URL_INVALID",
        "message": "Webhook URL must use https:// outside development mode.",
        "details": {"reason": "https_required"},
    }
    error_email_not_configured = {
        "code": "EMAIL_NOT_CONFIGURED",
        "message": "Email delivery is not configured on this server.",
    }
    error_notification_not_found = {
        "code": "NOTIFICATION_NOT_FOUND",
        "message": "Notification not found",
    }

    fixtures = {
        "targets.json": targets_data,
        "portfolio-detail.json": portfolio_detail_data,
        "holdings.json": holdings_data,
        "transactions.json": transactions_data,
        "error-insufficient-units.json": error_insufficient_units,
        "error-ledger-inconsistent.json": error_ledger_inconsistent,
        "funds-search.json": funds_search_data,
        "fund-detail.json": fund_detail_data,
        "nav-history.json": nav_history_data,
        "nav-status.json": nav_status_data,
        "track-fund.json": track_fund_data,
        "sip-detail.json": sip_detail_data,
        "sips-list.json": sips_list_data,
        "sip-installments.json": sip_installments_data,
        "sip-preview.json": sip_preview_data,
        "error-sip-invalid-schedule.json": error_sip_invalid_schedule,
        "error-sip-already-paused.json": error_sip_already_paused,
        "error-sip-not-paused.json": error_sip_not_paused,
        "error-sip-already-ended.json": error_sip_already_ended,
        "error-transaction-managed-by-sip.json": error_transaction_managed_by_sip,
        "error-installment-not-skippable.json": error_installment_not_skippable,
        "error-fund-inactive.json": error_fund_inactive,
        "import-summary.json": import_summary_data,
        "import-rows.json": import_rows_data,
        "import-history.json": import_history_data,
        "error-import-file-invalid.json": error_import_file_invalid,
        "error-import-file-too-large.json": error_import_file_too_large,
        "error-import-template-mismatch.json": error_import_template_mismatch,
        "error-import-has-errors.json": error_import_has_errors,
        "error-import-stale.json": error_import_stale,
        "error-import-nothing-to-import.json": error_import_nothing_to_import,
        "error-import-already-committed.json": error_import_already_committed,
        "valuation-response.json": valuation_data,
        "valuation-with-fallback.json": valuation_with_fallback,
        "valuation-with-stale.json": valuation_with_stale,
        "valuation-with-xirr-null.json": valuation_with_xirr_null,
        "valuation-with-ambiguous-xirr.json": valuation_with_ambiguous_xirr,
        "valuation-summary.json": valuation_summary_data,
        "value-series.json": value_series_data,
        "rebalance-response.json": rebalance_data,
        "rebalance-no-targets.json": rebalance_no_targets,
        "rebalance-no-holdings.json": rebalance_no_holdings,
        "rebalance-runs-list.json": rebalance_runs_list,
        "rebalance-run-detail.json": rebalance_run_detail,
        "risk-response.json": risk_data,
        "risk-summary.json": risk_summary_data,
        "risk-with-reason.json": risk_with_reason,
        "goals-list.json": goals_list_data,
        "goal-detail.json": goal_detail_data,
        "goal-preview.json": goal_preview_data,
        "error-rebalance-no-targets.json": error_rebalance_no_targets,
        "error-rebalance-no-holdings.json": error_rebalance_no_holdings,
        "error-goal-invalid-date.json": error_goal_invalid_date,
        "error-goal-limit-reached.json": error_goal_limit_reached,
        "error-goal-not-found.json": error_goal_not_found,
        "assistant-status.json": assistant_status_data,
        "assistant-conversations.json": assistant_conversations_data,
        "assistant-conversation-detail.json": assistant_conversation_detail_data,
        "assistant-usage.json": assistant_usage_data,
        "assistant-parse-goal.json": assistant_parse_goal_data,
        "assistant-sse-stream.json": assistant_sse_stream_data,
        "error-assistant-not-configured.json": error_assistant_not_configured,
        "error-assistant-budget-exceeded.json": error_assistant_budget_exceeded,
        "error-assistant-busy.json": error_assistant_busy,
        "error-conversation-limit-reached.json": error_conversation_limit_reached,
        "error-conversation-not-found.json": error_conversation_not_found,
        "error-conversation-full.json": error_conversation_full,
        "error-goal-parse-failed.json": error_goal_parse_failed,
        "documents-list.json": documents_list_data,
        "document-detail.json": document_detail_data,
        "document-chunks.json": document_chunks_data,
        "document-search-results.json": document_search_results_data,
        "document-search-no-docs.json": document_search_no_docs_data,
        "document-search-no-relevant.json": document_search_no_relevant_data,
        "document-status.json": document_status_data,
        "error-document-not-found.json": error_document_not_found,
        "error-document-file-invalid.json": error_document_file_invalid,
        "error-document-too-large.json": error_document_too_large,
        "error-document-duplicate.json": error_document_duplicate,
        "error-document-limit-reached.json": error_document_limit_reached,
        "error-document-not-ready.json": error_document_not_ready,
        "error-embeddings-not-configured.json": error_embeddings_not_configured,
        "error-embedding-model-changed.json": error_embedding_model_changed,
        "sip-health.json": sip_health_data,
        "benchmark-comparison.json": benchmark_comparison_data,
        "fund-costs.json": fund_costs_data,
        "cost-drag.json": cost_drag_data,
        "goal-probability.json": goal_probability_data,
        "error-benchmark-not-tracked.json": error_benchmark_not_tracked,
        "error-benchmark-no-history.json": error_benchmark_no_history,
        "error-cost-input-invalid.json": error_cost_input_invalid,
        "error-probability-input-invalid.json": error_probability_input_invalid,
        "alert-rules-list.json": alert_rules_list_data,
        "alert-notifications-list.json": alert_notifications_list_data,
        "alert-unread-count.json": alert_unread_count_data,
        "alert-channels-list.json": alert_channels_list_data,
        "alert-channel-created.json": alert_channel_created_data,
        "alert-secret-rotated.json": alert_secret_rotated_data,
        "alert-channel-test.json": alert_channel_test_data,
        "alert-status.json": alert_status_data,
        "alert-evaluate.json": alert_evaluate_data,
        "error-alert-rule-not-found.json": error_alert_rule_not_found,
        "error-alert-rule-limit.json": error_alert_rule_limit,
        "error-alert-rule-duplicate.json": error_alert_rule_duplicate,
        "error-alert-rule-invalid.json": error_alert_rule_invalid,
        "error-channel-not-found.json": error_channel_not_found,
        "error-channel-limit.json": error_channel_limit,
        "error-webhook-url-invalid.json": error_webhook_url_invalid,
        "error-email-not-configured.json": error_email_not_configured,
        "error-notification-not-found.json": error_notification_not_found,
    }

    for filename, content in fixtures.items():
        filepath = FIXTURE_DIR / filename
        with open(filepath, "w", encoding="utf-8") as f:
            json.dump(content, f, indent=2)
            f.write("\n")

    print(f"Generated {len(fixtures)} contract fixtures in {FIXTURE_DIR}")
    return fixtures


if __name__ == "__main__":
    generate_fixtures()

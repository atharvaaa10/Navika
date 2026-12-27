"""Application constants for FolioPilot."""

from datetime import date
from decimal import Decimal

# Auth
PASSWORD_MIN_LENGTH: int = 8
PASSWORD_MAX_LENGTH: int = 128

# Portfolios & Ledger (Phase 3A)
MAX_PORTFOLIOS_PER_USER: int = 20
MAX_TRANSACTIONS_PER_PORTFOLIO: int = 10000
MAX_TARGET_ROWS: int = 5
AMOUNT_TOLERANCE_ABSOLUTE: Decimal = Decimal("1.00")
AMOUNT_TOLERANCE_RELATIVE: Decimal = Decimal("0.002")
LEDGER_DATE_FLOOR: date = date(1990, 1, 1)

# Systematic Investment Plans (SIPs - Phase 3B)
MAX_SIPS_PER_PORTFOLIO: int = 50
SIP_MIN_AMOUNT: Decimal = Decimal("100.00")
SIP_MAX_AMOUNT: Decimal = Decimal("10000000.00")
SIP_DAY_MAX: int = 28
SIP_START_MAX_FUTURE_DAYS: int = 366
MAX_PREVIEW_COUNT: int = 60
MAX_INSTALLMENTS_PER_GENERATION: int = 600

# Celery Beat SIP schedule constants (IST and corresponding UTC)
SIP_BEAT_EVENING_HOUR_IST: int = 22
SIP_BEAT_EVENING_MINUTE_IST: int = 15
SIP_BEAT_EVENING_HOUR_UTC: int = 16
SIP_BEAT_EVENING_MINUTE_UTC: int = 45

SIP_BEAT_MORNING_HOUR_IST: int = 6
SIP_BEAT_MORNING_MINUTE_IST: int = 30
SIP_BEAT_MORNING_HOUR_UTC: int = 1
SIP_BEAT_MORNING_MINUTE_UTC: int = 0

# Excel Import of Transactions (Phase 4)
IMPORT_MAX_FILE_BYTES: int = 2097152
IMPORT_MAX_UNCOMPRESSED_BYTES: int = 20000000
IMPORT_MAX_ZIP_ENTRIES: int = 100
IMPORT_MAX_ROWS: int = 5000
IMPORT_MAX_SCAN_ROWS: int = 20000
IMPORT_PREVIEW_TTL_HOURS: int = 24
IMPORT_UPLOADS_PER_MIN: int = 10
IMPORT_ROWS_PAGE_MAX: int = 500

# Celery Beat Import Preview purge schedule times:
# 04:00 Asia/Kolkata (IST) -> 22:30 UTC
IMPORT_PURGE_BEAT_HOUR_IST: int = 4
IMPORT_PURGE_BEAT_MINUTE_IST: int = 0
IMPORT_PURGE_BEAT_HOUR_UTC: int = 22
IMPORT_PURGE_BEAT_MINUTE_UTC: int = 30

# Valuation, XIRR & Value Series (Phase 5)
DAYS_PER_YEAR: int = 365
XIRR_MIN_DAYS: int = 30
XIRR_SHORT_PERIOD_DAYS: int = 365
XIRR_RATE_MIN: float = -0.9999
XIRR_RATE_MAX: float = 100.0
NAV_STALE_DAYS: int = 7
TOP_HOLDINGS_LIMIT: int = 10
MAX_SERIES_POINTS: int = 400
VALUATION_REQUESTS_PER_MIN: int = 120

# Rebalancing (Phase 6)
DRIFT_DIVISOR: Decimal = Decimal("2")
REBALANCE_MIN_AMOUNT: Decimal = Decimal("500.00")
REBALANCE_MIN_CLASS_DRIFT_PCT: Decimal = Decimal("1.00")
MAX_REBALANCE_RUNS_PER_PORTFOLIO: int = 100

# Risk Score (Phase 6)
RISK_WEIGHT_EQUITY: int = 40
RISK_WEIGHT_SMALL_CAP: int = 25
RISK_WEIGHT_CONCENTRATION: int = 20
RISK_WEIGHT_VOLATILITY: int = 15
assert (
    RISK_WEIGHT_EQUITY + RISK_WEIGHT_SMALL_CAP + RISK_WEIGHT_CONCENTRATION + RISK_WEIGHT_VOLATILITY
    == 100
), "Risk weights must sum to 100"

RISK_AGGRESSIVE_MIN: int = 67
RISK_MODERATE_MIN: int = 34

CONCENTRATION_BANDS: tuple[tuple[Decimal, int], ...] = (
    (Decimal("50.00"), 20),
    (Decimal("35.00"), 13),
    (Decimal("20.00"), 7),
    (Decimal("0.00"), 0),
)

# Goals (Phase 6)
GOAL_ANNUAL_RETURN_PCT: Decimal = Decimal("12")
GOAL_SIP_AT_PERIOD_START: bool = True
GOAL_MAX_YEARS: int = 60
MAX_GOALS_PER_USER: int = 50
GOAL_MAX_LINKS: int = 20
GOAL_MIN_AMOUNT: Decimal = Decimal("1.00")
GOAL_MAX_AMOUNT: Decimal = Decimal("1000000000.00")

# Shared Phase 6 Analytics Limit and Disclaimer
ANALYTICS_REQUESTS_PER_MIN: int = 120
DISCLAIMER: str = (
    "For educational and informational purposes only. "
    "Not investment advice. Projections do not account for taxes, exit loads, or market volatility."
)

# AI Assistant (Phase 7)
ASSISTANT_MAX_MESSAGE_CHARS: int = 2000
ASSISTANT_MAX_TOOL_ITERATIONS: int = 6
ASSISTANT_MAX_OUTPUT_TOKENS: int = 1024
ASSISTANT_HISTORY_MESSAGES: int = 20
ASSISTANT_MAX_CONVERSATIONS_PER_USER: int = 100
MAX_MESSAGES_PER_CONVERSATION: int = 200
ASSISTANT_MESSAGES_PER_MIN: int = 10
GOAL_PARSE_PER_MIN: int = 5
ASSISTANT_DAILY_TOKEN_BUDGET: int = 200000
TOOL_RESULT_MAX_CHARS: int = 12000
ASSISTANT_REQUEST_TIMEOUT_S: float = 60.0
PROMPT_VERSION: int = 2
ASSISTANT_DISCLAIMER: str = (
    "Informational purposes only. Not financial or investment advice. "
    "Figures derived from your recorded transactions and public NAV data."
)
ASSISTANT_STATUS_EXAMPLES: tuple[str, ...] = (
    "What is my portfolio worth?",
    "How risky is my portfolio?",
    "What should I rebalance?",
    "Project my retirement goal",
)

# Document RAG & Retrieval (Phase 8)
DOCUMENT_MAX_BYTES: int = 10485760
DOCUMENT_MAX_PAGES: int = 60
DOCUMENT_MAX_CHUNKS: int = 1500
BROWSER_EMBEDDING_MODEL = "minilm-l6-v2-q8-751bff3-passages"
BROWSER_EMBEDDING_DIMENSIONS = 384
BROWSER_EMBEDDING_BATCH_SIZE = 8
BROWSER_EMBEDDING_PASSAGE_LIMIT = 8
BROWSER_EMBEDDING_MIN_COSINE = 0.40
DOCUMENT_MIN_CHARS_PER_PAGE: int = 40
MAX_DOCUMENTS_PER_USER: int = 50
MAX_CHUNKS_PER_USER: int = 20000
DOCUMENT_UPLOADS_PER_HOUR: int = 20
DOCUMENT_SEARCH_PER_MIN: int = 30
DOCUMENT_TITLE_MAX: int = 120
DOCUMENT_STALE_UPLOAD_HOURS: int = 24
DOCUMENT_PROCESSING_TIMEOUT_MIN: int = 60
CHUNK_TARGET_CHARS: int = 800
CHUNK_MAX_CHARS: int = 1200
CHUNK_OVERLAP_CHARS: int = 100
TABLE_CHUNK_TARGET_CHARS: int = 1200
RETRIEVAL_CANDIDATES: int = 30
RETRIEVAL_RESULT_LIMIT_MAX: int = 8
RRF_K: int = 60
RETRIEVAL_MIN_KEYWORD_OVERLAP: float = 0.30
RETRIEVAL_MIN_COSINE: float = 0.50
PASSAGE_MAX_CHARS: int = 1200

# Celery Beat Document Upload Purge schedule times:
# 04:30 Asia/Kolkata (IST) -> 23:00 UTC previous day
DOCUMENT_PURGE_BEAT_HOUR_IST: int = 4
DOCUMENT_PURGE_BEAT_MINUTE_IST: int = 30
DOCUMENT_PURGE_BEAT_HOUR_UTC: int = 23
DOCUMENT_PURGE_BEAT_MINUTE_UTC: int = 0

# Phase 10 Insights: SIP Health, Cost Drag & Monte Carlo
SIP_PENDING_GRACE_DAYS: int = 7
SIP_AT_RISK_PENDING_DAYS: int = 30
COST_DRAG_MIN_TER_PCT: Decimal = Decimal("0.00")
COST_DRAG_MAX_TER_PCT: Decimal = Decimal("5.00")
COST_DRAG_DEFAULT_YEARS: int = 20
COST_DRAG_MAX_YEARS: int = 40
COST_DRAG_DEFAULT_RETURN_PCT: Decimal = Decimal("12.00")
COST_DRAG_USER_ENTERED_NOTE: str = (
    "Expense ratios are user-entered estimates and are not read from fund documents."
)

MC_PATHS: int = 5000
MC_MAX_PATHS: int = 10000
MC_MAX_MONTHS: int = 720
MC_MAX_WORK_CELLS: int = 2_000_000
MC_ASSET_CLASS_ASSUMPTIONS: dict[str, tuple[Decimal, Decimal]] = {
    "equity": (Decimal("12.00"), Decimal("16.00")),
    "debt": (Decimal("7.00"), Decimal("3.00")),
    "gold": (Decimal("8.00"), Decimal("12.00")),
    "hybrid": (Decimal("10.00"), Decimal("9.00")),
    "other": (Decimal("8.00"), Decimal("10.00")),
}
MC_ILLUSTRATIVE_NOTE: str = "Illustrative assumptions, not a forecast."

# Phase 11 Alerts, Notifications, Webhooks & Email
ALERT_RULE_TYPES: tuple[str, ...] = ("DRIFT_ABOVE", "SIP_DELAYED", "GOAL_OFF_TRACK")
ALERT_SEVERITIES: tuple[str, ...] = ("info", "warning")
ALERT_CHANNEL_KINDS: tuple[str, ...] = ("webhook", "email")
ALERT_DELIVERY_STATUSES: tuple[str, ...] = ("pending", "sent", "failed", "suppressed")

ALERT_DRIFT_THRESHOLD_MIN: Decimal = Decimal("1.00")
ALERT_DRIFT_THRESHOLD_MAX: Decimal = Decimal("50.00")
ALERT_DRIFT_HYSTERESIS: Decimal = Decimal("0.50")
ALERT_RENOTIFY_DAYS: int = 7

MAX_ALERT_RULES_PER_USER: int = 30
MAX_NOTIFICATIONS_PER_USER: int = 500
MAX_WEBHOOKS_PER_USER: int = 3
ALERT_EMAILS_PER_USER_PER_DAY: int = 5
ALERT_NOTIFICATION_TITLE_MAX: int = 120
ALERT_NOTIFICATION_BODY_MAX: int = 500

ALERT_EVALUATE_MANUAL_PER_HOUR: int = 3
ALERT_CHANNEL_TEST_PER_HOUR: int = 5
ALERT_API_REQUESTS_PER_MIN: int = 120

ALERT_DELIVERY_MAX_ATTEMPTS: int = 3
ALERT_RETRY_DELAYS_SECONDS: tuple[int, ...] = (60, 300, 1800)  # 1m, 5m, 30m
WEBHOOK_TIMEOUT_SECONDS: float = 5.0

# Alert Evaluation Beat Schedule:
# Morning (after AMFI morning sync & SIP execution): 07:15 IST -> 01:45 UTC
ALERT_EVAL_MORNING_HOUR_IST: int = 7
ALERT_EVAL_MORNING_MINUTE_IST: int = 15
ALERT_EVAL_MORNING_HOUR_UTC: int = 1
ALERT_EVAL_MORNING_MINUTE_UTC: int = 45
# Evening (after AMFI evening sync & SIP execution): 23:15 IST -> 17:45 UTC
ALERT_EVAL_EVENING_HOUR_IST: int = 23
ALERT_EVAL_EVENING_MINUTE_IST: int = 15
ALERT_EVAL_EVENING_HOUR_UTC: int = 17
ALERT_EVAL_EVENING_MINUTE_UTC: int = 45

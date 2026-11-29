import traceback
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.core.config import get_settings
from app.core.logging import get_logger

logger = get_logger("errors")


class AppError(Exception):
    """Base application exception supporting standard error envelope formatting."""

    def __init__(
        self,
        message: str,
        code: str = "INTERNAL_SERVER_ERROR",
        status_code: int = 500,
        details: Any = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.code = code
        self.status_code = status_code
        self.details = details


class NotFoundError(AppError):
    """Resource not found (HTTP 404)."""

    def __init__(self, message: str = "Resource not found", details: Any = None) -> None:
        super().__init__(message=message, code="NOT_FOUND", status_code=404, details=details)


class FundNotFoundError(AppError):
    """Fund with specified scheme_code not found (HTTP 404)."""

    def __init__(self, message: str = "Fund not found", details: Any = None) -> None:
        super().__init__(
            message=message,
            code="FUND_NOT_FOUND",
            status_code=404,
            details=details,
        )


class ValidationError(AppError):
    """Business rule or input validation error (HTTP 422)."""

    def __init__(self, message: str = "Validation failed", details: Any = None) -> None:
        super().__init__(message=message, code="VALIDATION_ERROR", status_code=422, details=details)


class UnauthorizedError(AppError):
    """Authentication required or failed (HTTP 401)."""

    def __init__(
        self,
        message: str = "Authentication required",
        code: str = "UNAUTHORIZED",
        details: Any = None,
    ) -> None:
        super().__init__(message=message, code=code, status_code=401, details=details)


class ForbiddenError(AppError):
    """Authorization permission denied (HTTP 403)."""

    def __init__(
        self,
        message: str = "Permission denied",
        code: str = "FORBIDDEN",
        details: Any = None,
    ) -> None:
        super().__init__(message=message, code=code, status_code=403, details=details)


class ConflictError(AppError):
    """State conflict, such as duplicate unique key (HTTP 409)."""

    def __init__(
        self,
        message: str = "Resource conflict",
        code: str = "CONFLICT",
        details: Any = None,
    ) -> None:
        super().__init__(message=message, code=code, status_code=409, details=details)


class RateLimitedError(AppError):
    """Rate limit exceeded (HTTP 429)."""

    def __init__(
        self,
        message: str = "Rate limit exceeded. Please try again later.",
        code: str = "RATE_LIMITED",
        details: Any = None,
        retry_after: int | None = None,
    ) -> None:
        super().__init__(message=message, code=code, status_code=429, details=details)
        self.retry_after = retry_after


# --- Portfolio & Ledger Domain Errors (Phase 3A) ---


class PortfolioNotFoundError(NotFoundError):
    """Portfolio not found for current user (HTTP 404)."""

    def __init__(self, message: str = "Portfolio not found", details: Any = None) -> None:
        super().__init__(message=message, details=details)
        self.code = "PORTFOLIO_NOT_FOUND"


class PortfolioNameTakenError(ConflictError):
    """Portfolio name already exists for this user (HTTP 409)."""

    def __init__(
        self, message: str = "A portfolio with this name already exists", details: Any = None
    ) -> None:
        super().__init__(message=message, code="PORTFOLIO_NAME_TAKEN", details=details)


class PortfolioLimitReachedError(ConflictError):
    """User has reached the maximum allowed portfolios (HTTP 409)."""

    def __init__(
        self, message: str = "Maximum number of portfolios reached", details: Any = None
    ) -> None:
        super().__init__(message=message, code="PORTFOLIO_LIMIT_REACHED", details=details)


class TargetsInvalidError(ValidationError):
    """Target asset allocation sum is not 100.00% or contains invalid data (HTTP 422)."""

    def __init__(
        self, message: str = "Target allocations are invalid", details: Any = None
    ) -> None:
        super().__init__(message=message, details=details)
        self.code = "TARGETS_INVALID"


class TransactionNotFoundError(NotFoundError):
    """Transaction not found in portfolio (HTTP 404)."""

    def __init__(self, message: str = "Transaction not found", details: Any = None) -> None:
        super().__init__(message=message, details=details)
        self.code = "TRANSACTION_NOT_FOUND"


class InsufficientUnitsError(ConflictError):
    """Selling more units than available at the transaction date (HTTP 409)."""

    def __init__(
        self, message: str = "Insufficient units available to sell", details: Any = None
    ) -> None:
        super().__init__(message=message, code="INSUFFICIENT_UNITS", details=details)


class LedgerInconsistentError(ConflictError):
    """Ledger mutation violates historical consistency or constraints (HTTP 409)."""

    def __init__(
        self, message: str = "Transaction violates ledger consistency", details: Any = None
    ) -> None:
        super().__init__(message=message, code="LEDGER_INCONSISTENT", details=details)


class AmountMismatchError(ValidationError):
    """Provided amount differs from units * NAV beyond allowable tolerance (HTTP 422)."""

    def __init__(
        self,
        message: str = "Provided amount does not match units * nav within tolerance",
        details: Any = None,
    ) -> None:
        super().__init__(message=message, details=details)
        self.code = "AMOUNT_MISMATCH"


class TransactionLimitReachedError(ConflictError):
    """Maximum number of transactions reached for portfolio (HTTP 409)."""

    def __init__(
        self,
        message: str = "Maximum number of transactions reached for this portfolio",
        details: Any = None,
    ) -> None:
        super().__init__(message=message, code="TRANSACTION_LIMIT_REACHED", details=details)


# Phase 3B: SIP Exceptions
class SipNotFoundError(NotFoundError):
    """SIP not found (HTTP 404)."""

    def __init__(self, message: str = "SIP not found", details: Any = None) -> None:
        super().__init__(message=message, details=details)
        self.code = "SIP_NOT_FOUND"


class SipLimitReachedError(ConflictError):
    """Maximum number of SIPs reached for portfolio (HTTP 409)."""

    def __init__(
        self,
        message: str = "Maximum number of SIPs reached for this portfolio",
        details: Any = None,
    ) -> None:
        super().__init__(message=message, code="SIP_LIMIT_REACHED", details=details)


class SipInvalidScheduleError(ValidationError):
    """Invalid SIP schedule or range containing no due dates (HTTP 422)."""

    def __init__(
        self,
        message: str = "Invalid SIP schedule",
        details: Any = None,
    ) -> None:
        super().__init__(message=message, details=details)
        self.code = "SIP_INVALID_SCHEDULE"


class SipAlreadyPausedError(ConflictError):
    """SIP is already paused (HTTP 409)."""

    def __init__(self, message: str = "SIP is already paused", details: Any = None) -> None:
        super().__init__(message=message, code="SIP_ALREADY_PAUSED", details=details)


class SipNotPausedError(ConflictError):
    """SIP is not paused (HTTP 409)."""

    def __init__(self, message: str = "SIP is not paused", details: Any = None) -> None:
        super().__init__(message=message, code="SIP_NOT_PAUSED", details=details)


class SipAlreadyEndedError(ConflictError):
    """SIP is already ended (HTTP 409)."""

    def __init__(self, message: str = "SIP is already ended", details: Any = None) -> None:
        super().__init__(message=message, code="SIP_ALREADY_ENDED", details=details)


class InstallmentNotFoundError(NotFoundError):
    """Installment not found (HTTP 404)."""

    def __init__(self, message: str = "Installment not found", details: Any = None) -> None:
        super().__init__(message=message, details=details)
        self.code = "INSTALLMENT_NOT_FOUND"


class InstallmentNotSkippableError(ConflictError):
    """Installment cannot be skipped (HTTP 409)."""

    def __init__(self, message: str = "Installment cannot be skipped", details: Any = None) -> None:
        super().__init__(message=message, code="INSTALLMENT_NOT_SKIPPABLE", details=details)


class TransactionManagedBySipError(ConflictError):
    """Transaction is managed by a SIP and cannot be modified directly (HTTP 409)."""

    def __init__(
        self,
        message: str = "Transaction is managed by a SIP and cannot be modified or deleted directly",
        details: Any = None,
    ) -> None:
        super().__init__(message=message, code="TRANSACTION_MANAGED_BY_SIP", details=details)


class FundInactiveError(ConflictError):
    """Fund is inactive and cannot accept new investments (HTTP 409)."""

    def __init__(self, message: str = "Fund is inactive", details: Any = None) -> None:
        super().__init__(message=message, code="FUND_INACTIVE", details=details)


# Excel Import Errors (Phase 4)
class ImportFileInvalidError(ValidationError):
    """Uploaded file failed safety or format validation (HTTP 422)."""

    def __init__(self, message: str = "Invalid import file", details: Any = None) -> None:
        super().__init__(message=message, details=details)
        self.code = "IMPORT_FILE_INVALID"


class ImportFileTooLargeError(AppError):
    """Uploaded file exceeds max size limit (HTTP 413)."""

    def __init__(self, message: str = "Import file too large", details: Any = None) -> None:
        super().__init__(
            message=message, code="IMPORT_FILE_TOO_LARGE", status_code=413, details=details
        )


class ImportTooManyRowsError(ValidationError):
    """File contains more rows than maximum allowed limit (HTTP 422)."""

    def __init__(
        self, message: str = "Import file contains too many rows", details: Any = None
    ) -> None:
        super().__init__(message=message, details=details)
        self.code = "IMPORT_TOO_MANY_ROWS"


class ImportEmptyError(ValidationError):
    """File contains no data rows (HTTP 422)."""

    def __init__(
        self, message: str = "Import file contains no data rows", details: Any = None
    ) -> None:
        super().__init__(message=message, details=details)
        self.code = "IMPORT_EMPTY"


class ImportTemplateMismatchError(ValidationError):
    """Required headers missing from template (HTTP 422)."""

    def __init__(self, message: str = "Import template mismatch", details: Any = None) -> None:
        super().__init__(message=message, details=details)
        self.code = "IMPORT_TEMPLATE_MISMATCH"


class ImportNotFoundError(NotFoundError):
    """Import batch not found (HTTP 404)."""

    def __init__(self, message: str = "Import not found", details: Any = None) -> None:
        super().__init__(message=message, details=details)
        self.code = "IMPORT_NOT_FOUND"


class ImportAlreadyCommittedError(ConflictError):
    """Import is already committed or undone (HTTP 409)."""

    def __init__(self, message: str = "Import is already committed", details: Any = None) -> None:
        super().__init__(message=message, code="IMPORT_ALREADY_COMMITTED", details=details)


class ImportNotCommittedError(ConflictError):
    """Import is not committed (HTTP 409)."""

    def __init__(self, message: str = "Import is not committed", details: Any = None) -> None:
        super().__init__(message=message, code="IMPORT_NOT_COMMITTED", details=details)


class ImportHasErrorsError(ConflictError):
    """Import contains error rows and skip_invalid is false (HTTP 409)."""

    def __init__(self, message: str = "Import has invalid rows", details: Any = None) -> None:
        super().__init__(message=message, code="IMPORT_HAS_ERRORS", details=details)


class ImportStaleError(ConflictError):
    """Import preview plan is stale due to concurrent changes or fingerprint mismatch (HTTP 409)."""

    def __init__(
        self, message: str = "Import preview is stale. Please re-upload.", details: Any = None
    ) -> None:
        super().__init__(message=message, code="IMPORT_STALE", details=details)


class ImportNothingToImportError(ConflictError):
    """Import has zero candidate rows to import (HTTP 409)."""

    def __init__(self, message: str = "No rows to import", details: Any = None) -> None:
        super().__init__(message=message, code="IMPORT_NOTHING_TO_IMPORT", details=details)


# --- Rebalance & Goals Domain Errors (Phase 6) ---


class RebalanceNoTargetsError(ConflictError):
    """Portfolio has no target allocations set (HTTP 409)."""

    def __init__(
        self, message: str = "Portfolio has no target allocations set", details: Any = None
    ) -> None:
        super().__init__(message=message, code="REBALANCE_NO_TARGETS", details=details)


class RebalanceNoHoldingsError(ConflictError):
    """Portfolio has no open holdings to rebalance (HTTP 409)."""

    def __init__(
        self, message: str = "Portfolio has no open holdings", details: Any = None
    ) -> None:
        super().__init__(message=message, code="REBALANCE_NO_HOLDINGS", details=details)


class RebalanceRunNotFoundError(NotFoundError):
    """Rebalance run not found for portfolio (HTTP 404)."""

    def __init__(self, message: str = "Rebalance run not found", details: Any = None) -> None:
        super().__init__(message=message, details=details)
        self.code = "REBALANCE_RUN_NOT_FOUND"


class GoalNotFoundError(NotFoundError):
    """Goal not found (HTTP 404)."""

    def __init__(self, message: str = "Goal not found", details: Any = None) -> None:
        super().__init__(message=message, details=details)
        self.code = "GOAL_NOT_FOUND"


class GoalLimitReachedError(ConflictError):
    """User has reached the maximum allowed goals limit (HTTP 409)."""

    def __init__(
        self, message: str = "Maximum number of goals reached", details: Any = None
    ) -> None:
        super().__init__(message=message, code="GOAL_LIMIT_REACHED", details=details)


class GoalInvalidDateError(ValidationError):
    """Target date is invalid (must be in the future and <= 60 years) (HTTP 422)."""

    def __init__(
        self,
        message: str = "Target date must be in the future and within 60 years",
        details: Any = None,
    ) -> None:
        super().__init__(message=message, details=details)
        self.code = "GOAL_INVALID_DATE"


# --- AI Assistant Domain Errors (Phase 7) ---


class AssistantNotConfiguredError(AppError):
    """LLM provider or model not configured on server (HTTP 503)."""

    def __init__(
        self,
        message: str = "AI Assistant is not configured on this server",
        details: Any = None,
    ) -> None:
        super().__init__(
            message=message, code="ASSISTANT_NOT_CONFIGURED", status_code=503, details=details
        )


class AssistantUnavailableError(AppError):
    """LLM provider error, model error, or timeout (HTTP 502)."""

    def __init__(
        self,
        message: str = "AI Assistant service is temporarily unavailable. Please try again.",
        details: Any = None,
    ) -> None:
        super().__init__(
            message=message, code="ASSISTANT_UNAVAILABLE", status_code=502, details=details
        )


class AssistantBudgetExceededError(RateLimitedError):
    """Daily token quota exceeded for current user (HTTP 429)."""

    def __init__(
        self,
        message: str = "Daily AI assistant token budget exceeded. Quota resets at midnight IST.",
        details: Any = None,
        retry_after: int | None = None,
    ) -> None:
        super().__init__(
            message=message,
            code="ASSISTANT_BUDGET_EXCEEDED",
            details=details,
            retry_after=retry_after,
        )


class AssistantBusyError(ConflictError):
    """Another message is already in-flight for this conversation (HTTP 409)."""

    def __init__(
        self,
        message: str = "Another request is currently in progress for this conversation.",
        details: Any = None,
    ) -> None:
        super().__init__(message=message, code="ASSISTANT_BUSY", details=details)


class ConversationNotFoundError(NotFoundError):
    """Conversation not found or belongs to another user (HTTP 404)."""

    def __init__(
        self,
        message: str = "Conversation not found",
        details: Any = None,
    ) -> None:
        super().__init__(message=message, details=details)
        self.code = "CONVERSATION_NOT_FOUND"


class ConversationLimitReachedError(ConflictError):
    """User has reached the maximum number of active conversations (HTTP 409)."""

    def __init__(
        self,
        message: str = "Maximum number of conversations reached. Please delete old conversations.",
        details: Any = None,
    ) -> None:
        super().__init__(message=message, code="CONVERSATION_LIMIT_REACHED", details=details)


class ConversationFullError(ConflictError):
    """Conversation has reached the maximum number of messages (HTTP 409)."""

    def __init__(
        self,
        message: str = "Conversation message limit reached. Please start a new conversation.",
        details: Any = None,
    ) -> None:
        super().__init__(message=message, code="CONVERSATION_FULL", details=details)


class GoalParseFailedError(ValidationError):
    """Natural-language goal could not be structured into valid goal draft (HTTP 422)."""

    def __init__(
        self,
        message: str = "Unable to parse financial goal from provided text.",
        details: Any = None,
    ) -> None:
        super().__init__(message=message, details=details)
        self.code = "GOAL_PARSE_FAILED"


# --- Document RAG Domain Errors (Phase 8) ---


class DocumentNotFoundError(NotFoundError):
    """Document not found or belongs to another user (HTTP 404)."""

    def __init__(self, message: str = "Document not found", details: Any = None) -> None:
        super().__init__(message=message, details=details)
        self.code = "DOCUMENT_NOT_FOUND"


class DocumentFileInvalidError(ValidationError):
    """Uploaded document failed PDF validation checks (HTTP 422)."""

    def __init__(
        self,
        message: str = "Uploaded document file is invalid",
        details: Any = None,
    ) -> None:
        super().__init__(message=message, details=details)
        self.code = "DOCUMENT_FILE_INVALID"


class DocumentTooLargeError(AppError):
    """Uploaded document exceeds maximum allowed byte size (HTTP 413)."""

    def __init__(
        self,
        message: str = "Document exceeds maximum allowed file size",
        details: Any = None,
    ) -> None:
        super().__init__(
            message=message,
            code="DOCUMENT_TOO_LARGE",
            status_code=413,
            details=details,
        )


class DocumentDuplicateError(ConflictError):
    """Identical document already uploaded by this user (HTTP 409)."""

    def __init__(
        self,
        message: str = "An identical document has already been uploaded",
        details: Any = None,
    ) -> None:
        super().__init__(message=message, code="DOCUMENT_DUPLICATE", details=details)


class DocumentLimitReachedError(ConflictError):
    """User has reached maximum allowed documents or chunks (HTTP 409)."""

    def __init__(
        self,
        message: str = "Document or chunk limit reached for this user",
        details: Any = None,
    ) -> None:
        super().__init__(message=message, code="DOCUMENT_LIMIT_REACHED", details=details)


class DocumentNotReadyError(ConflictError):
    """Requested operation requires document status to be ready (HTTP 409)."""

    def __init__(
        self,
        message: str = "Document is not ready yet",
        details: Any = None,
    ) -> None:
        super().__init__(message=message, code="DOCUMENT_NOT_READY", details=details)


class EmbeddingsNotConfiguredError(AppError):
    """Embedding provider is not configured on the server (HTTP 503)."""

    def __init__(
        self,
        message: str = "Embedding provider is not configured on this server",
        details: Any = None,
    ) -> None:
        super().__init__(
            message=message,
            code="EMBEDDINGS_NOT_CONFIGURED",
            status_code=503,
            details=details,
        )


class EmbeddingModelChangedError(ConflictError):
    """Configured embedding model differs from existing embedded chunks (HTTP 409)."""

    def __init__(
        self,
        message: str = "Configured embedding model differs from existing chunks. Run 'make reembed'.",
        details: Any = None,
    ) -> None:
        super().__init__(message=message, code="EMBEDDING_MODEL_CHANGED", details=details)


class BenchmarkNotTrackedError(ConflictError):
    """Benchmark fund is not tracked for NAV history (HTTP 409)."""

    def __init__(
        self,
        message: str = "Benchmark fund is not tracked. Track this fund to backfill NAV history first.",
        details: Any = None,
    ) -> None:
        super().__init__(message=message, code="BENCHMARK_NOT_TRACKED", details=details)


class BenchmarkNoHistoryError(ConflictError):
    """Benchmark fund has no NAV history rows covering the requested range (HTTP 409)."""

    def __init__(
        self,
        message: str = "Benchmark fund has no NAV history available in range.",
        details: Any = None,
    ) -> None:
        super().__init__(message=message, code="BENCHMARK_NO_HISTORY", details=details)


class CostInputInvalidError(ValidationError):
    """Invalid user expense ratio or cost drag input (HTTP 422)."""

    def __init__(
        self,
        message: str = "Invalid cost input",
        details: Any = None,
    ) -> None:
        super().__init__(message=message, details=details)
        self.code = "COST_INPUT_INVALID"


class ProbabilityInputInvalidError(ValidationError):
    """Invalid Monte Carlo probability simulation parameter (HTTP 422)."""

    def __init__(
        self,
        message: str = "Invalid goal probability input",
        details: Any = None,
    ) -> None:
        super().__init__(message=message, details=details)
        self.code = "PROBABILITY_INPUT_INVALID"


# --- Alerts, Notifications, Webhooks & Email Domain Errors (Phase 11) ---


class AlertRuleNotFoundError(NotFoundError):
    """Alert rule does not exist or belongs to another user (HTTP 404)."""

    def __init__(
        self,
        message: str = "Alert rule not found",
        details: Any = None,
    ) -> None:
        super().__init__(message=message, details=details)
        self.code = "ALERT_RULE_NOT_FOUND"


class AlertRuleLimitReachedError(ConflictError):
    """Maximum number of alert rules reached for user (HTTP 409)."""

    def __init__(
        self,
        message: str = "Maximum alert rule limit reached",
        details: Any = None,
    ) -> None:
        super().__init__(message=message, details=details)
        self.code = "ALERT_RULE_LIMIT_REACHED"


class AlertRuleDuplicateError(ConflictError):
    """An alert rule with the same type and target already exists (HTTP 409)."""

    def __init__(
        self,
        message: str = "Duplicate alert rule for target",
        details: Any = None,
    ) -> None:
        super().__init__(message=message, details=details)
        self.code = "ALERT_RULE_DUPLICATE"


class AlertRuleInvalidError(ValidationError):
    """Invalid alert rule parameters (HTTP 422)."""

    def __init__(
        self,
        message: str = "Invalid alert rule specification",
        details: Any = None,
    ) -> None:
        super().__init__(message=message, details=details)
        self.code = "ALERT_RULE_INVALID"


class ChannelNotFoundError(NotFoundError):
    """Alert delivery channel not found or belongs to another user (HTTP 404)."""

    def __init__(
        self,
        message: str = "Alert channel not found",
        details: Any = None,
    ) -> None:
        super().__init__(message=message, details=details)
        self.code = "CHANNEL_NOT_FOUND"


class ChannelLimitReachedError(ConflictError):
    """Maximum webhook/channel limit reached for user (HTTP 409)."""

    def __init__(
        self,
        message: str = "Maximum alert channel limit reached",
        details: Any = None,
    ) -> None:
        super().__init__(message=message, details=details)
        self.code = "CHANNEL_LIMIT_REACHED"


class WebhookUrlInvalidError(ValidationError):
    """Webhook URL failed format, scheme, port, or SSRF validation (HTTP 422)."""

    def __init__(
        self,
        message: str = "Invalid or unsafe webhook URL",
        details: Any = None,
    ) -> None:
        super().__init__(message=message, details=details)
        self.code = "WEBHOOK_URL_INVALID"


class EmailNotConfiguredError(AppError):
    """SMTP email delivery is not configured on this server (HTTP 503)."""

    def __init__(
        self,
        message: str = "Email delivery is not configured on this server.",
        details: Any = None,
    ) -> None:
        super().__init__(
            message=message,
            code="EMAIL_NOT_CONFIGURED",
            status_code=503,
            details=details,
        )


class NotificationNotFoundError(NotFoundError):
    """Notification does not exist or belongs to another user (HTTP 404)."""

    def __init__(
        self,
        message: str = "Notification not found",
        details: Any = None,
    ) -> None:
        super().__init__(message=message, details=details)
        self.code = "NOTIFICATION_NOT_FOUND"


def register_error_handlers(app: FastAPI) -> None:
    """Register custom exception handlers on the FastAPI application."""

    @app.exception_handler(AppError)
    async def handle_app_error(_request: Request, exc: AppError) -> JSONResponse:
        headers: dict[str, str] = {}
        if isinstance(exc, RateLimitedError) and exc.retry_after is not None:
            headers["Retry-After"] = str(exc.retry_after)
        return JSONResponse(
            status_code=exc.status_code,
            headers=headers if headers else None,
            content={
                "success": False,
                "error": {
                    "code": exc.code,
                    "message": exc.message,
                    "details": exc.details,
                },
            },
        )

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(
        _request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        from fastapi.encoders import jsonable_encoder

        return JSONResponse(
            status_code=422,
            content={
                "success": False,
                "error": {
                    "code": "VALIDATION_ERROR",
                    "message": "Request validation failed",
                    "details": jsonable_encoder(exc.errors()),
                },
            },
        )

    @app.exception_handler(StarletteHTTPException)
    async def handle_http_exception(_request: Request, exc: StarletteHTTPException) -> JSONResponse:
        code_map = {
            404: "NOT_FOUND",
            401: "UNAUTHORIZED",
            403: "FORBIDDEN",
            405: "METHOD_NOT_ALLOWED",
            409: "CONFLICT",
            413: "IMPORT_FILE_TOO_LARGE",
            422: "VALIDATION_ERROR",
            429: "RATE_LIMITED",
            503: "SERVICE_UNAVAILABLE",
        }
        code = code_map.get(exc.status_code, f"HTTP_{exc.status_code}")
        return JSONResponse(
            status_code=exc.status_code,
            content={
                "success": False,
                "error": {
                    "code": code,
                    "message": str(exc.detail),
                    "details": None,
                },
            },
        )

    @app.exception_handler(Exception)
    async def handle_unhandled_exception(_request: Request, exc: Exception) -> JSONResponse:
        settings = get_settings()
        logger.exception("unhandled_internal_error", error=str(exc))

        if settings.ENVIRONMENT == "production":
            message = "Internal server error"
            details = None
        else:
            message = str(exc)
            details = traceback.format_exc()

        return JSONResponse(
            status_code=500,
            content={
                "success": False,
                "error": {
                    "code": "INTERNAL_SERVER_ERROR",
                    "message": message,
                    "details": details,
                },
            },
        )

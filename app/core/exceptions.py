"""Application-wide exception hierarchy for DukaanLedger."""

from typing import Any


class DukaanLedgerError(Exception):
    """Base exception for all DukaanLedger application errors."""

    def __init__(
        self,
        message: str,
        *,
        code: str = "DUKAAN_ERROR",
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.code = code
        self.details = details or {}


class ConfigurationError(DukaanLedgerError):
    """Raised when required application configuration is missing or invalid."""

    def __init__(self, message: str, *, details: dict[str, Any] | None = None) -> None:
        super().__init__(message, code="CONFIGURATION_ERROR", details=details)


class ValidationError(DukaanLedgerError):
    """Raised when domain or input validation fails."""

    def __init__(self, message: str, *, details: dict[str, Any] | None = None) -> None:
        super().__init__(message, code="VALIDATION_ERROR", details=details)


class ExternalServiceError(DukaanLedgerError):
    """Base exception for external provider integration failures."""

    def __init__(
        self,
        message: str,
        *,
        code: str = "EXTERNAL_SERVICE_ERROR",
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message, code=code, details=details)


class TelegramIntegrationError(ExternalServiceError):
    """Raised when Telegram Bot API operations fail or are unconfigured."""

    def __init__(self, message: str, *, details: dict[str, Any] | None = None) -> None:
        super().__init__(message, code="TELEGRAM_INTEGRATION_ERROR", details=details)


class GeminiIntegrationError(ExternalServiceError):
    """Raised when Gemini API / Live API operations fail or are unconfigured."""

    def __init__(self, message: str, *, details: dict[str, Any] | None = None) -> None:
        super().__init__(message, code="GEMINI_INTEGRATION_ERROR", details=details)


class DatabaseError(ExternalServiceError):
    """Raised when database connection or persistence operations fail."""

    def __init__(self, message: str, *, details: dict[str, Any] | None = None) -> None:
        super().__init__(message, code="DATABASE_ERROR", details=details)


class ConfirmationRequiredError(DukaanLedgerError):
    """Raised when attempting to commit a transaction without explicit confirmation."""

    def __init__(self, message: str, *, details: dict[str, Any] | None = None) -> None:
        super().__init__(message, code="CONFIRMATION_REQUIRED", details=details)


class EntityNotFoundError(DukaanLedgerError):
    """Raised when a requested domain entity cannot be found."""

    def __init__(self, message: str, *, details: dict[str, Any] | None = None) -> None:
        super().__init__(message, code="ENTITY_NOT_FOUND", details=details)


class WorkflowError(DukaanLedgerError):
    """Raised when workflow orchestration encounters an unexpected state."""

    def __init__(self, message: str, *, details: dict[str, Any] | None = None) -> None:
        super().__init__(message, code="WORKFLOW_ERROR", details=details)


class AudioProcessingError(DukaanLedgerError):
    """Raised when audio validation or FFmpeg transcoding fails."""

    def __init__(self, message: str, *, details: dict[str, Any] | None = None) -> None:
        super().__init__(message, code="AUDIO_PROCESSING_ERROR", details=details)


class AmbiguousEntityError(DukaanLedgerError):
    """Raised when multiple matching entities require user clarification."""

    def __init__(self, message: str, *, details: dict[str, Any] | None = None) -> None:
        super().__init__(message, code="AMBIGUOUS_ENTITY", details=details)


class DuplicateUpdateError(DukaanLedgerError):
    """Raised when an idempotent operation or update has already been processed."""

    def __init__(self, message: str, *, details: dict[str, Any] | None = None) -> None:
        super().__init__(message, code="DUPLICATE_UPDATE", details=details)


class ConfirmationExpiredError(DukaanLedgerError):
    """Raised when attempting to confirm an expired or stale pending action."""

    def __init__(self, message: str, *, details: dict[str, Any] | None = None) -> None:
        super().__init__(message, code="CONFIRMATION_EXPIRED", details=details)


class RateLimitExceededError(DukaanLedgerError):
    """Raised when a chat exceeds configured request rate limits."""

    def __init__(self, message: str, *, details: dict[str, Any] | None = None) -> None:
        super().__init__(message, code="RATE_LIMIT_EXCEEDED", details=details)

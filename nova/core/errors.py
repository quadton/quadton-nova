"""Typed errors shared by every NOVA subsystem."""

from __future__ import annotations


class NovaError(Exception):
    """Base class for every error NOVA raises on purpose."""

    code = "nova_error"
    http_status = 500

    def __init__(self, message: str, *, detail: dict | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.detail = detail or {}

    def to_dict(self) -> dict:
        return {"code": self.code, "message": self.message, "detail": self.detail}


class ConfigError(NovaError):
    code = "config_error"


class NotFoundError(NovaError):
    code = "not_found"
    http_status = 404


class ValidationError(NovaError):
    code = "validation_error"
    http_status = 422


class ProviderError(NovaError):
    """An AI provider failed. `retryable` guides the fallback chain."""

    code = "provider_error"
    http_status = 502

    def __init__(self, message: str, *, provider: str = "", retryable: bool = True) -> None:
        super().__init__(message, detail={"provider": provider, "retryable": retryable})
        self.provider = provider
        self.retryable = retryable


class NoProviderError(ProviderError):
    code = "no_provider"

    def __init__(self, message: str) -> None:
        super().__init__(message, provider="", retryable=False)


class ToolError(NovaError):
    code = "tool_error"
    http_status = 400


class PermissionDenied(NovaError):
    code = "permission_denied"
    http_status = 403


class ApprovalRequired(NovaError):
    code = "approval_required"
    http_status = 409


class ApprovalTimeout(ApprovalRequired):
    code = "approval_timeout"


class UnsupportedCapability(NovaError):
    """The current platform cannot do this. Never silently pretend it can."""

    code = "unsupported_capability"
    http_status = 501


class SandboxError(ToolError):
    code = "sandbox_error"


class CancelledError(NovaError):
    code = "cancelled"
    http_status = 409


class BudgetExceeded(NovaError):
    code = "budget_exceeded"
    http_status = 429

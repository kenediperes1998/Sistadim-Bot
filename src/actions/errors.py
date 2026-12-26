# /home/nitesane98/Documents/Sistadim-ERP/src/actions/errors.py
from __future__ import annotations

from typing import Any


class ActionError(Exception):
    """Base exception for action execution errors."""

    def __init__(
        self,
        message: str,
        *,
        code: str = "ACTION_ERROR",
        field: str | None = None,
    ):
        super().__init__(message)
        self.message = message
        self.code = code
        self.field = field


class UnsupportedActionError(ActionError):
    """Action is not registered in the Action Registry."""

    def __init__(self, action: str):
        super().__init__(
            f"Action '{action}' tidak didukung.",
            code="UNSUPPORTED_ACTION",
        )
        self.action = action


class ActionValidationError(ActionError):
    """Action parameters failed validation."""

    def __init__(
        self,
        message: str,
        *,
        field: str | None = None,
        errors: list[dict[str, Any]] | None = None,
    ):
        super().__init__(message, code="VALIDATION_ERROR", field=field)
        self.errors = errors or []


class AuthorizationError(ActionError):
    """Authentication failed or user not found."""

    def __init__(self, message: str = "Autentikasi gagal atau user tidak ditemukan."):
        super().__init__(message, code="UNAUTHORIZED")


class PermissionDeniedError(ActionError):
    """User authenticated but lacks required permission."""

    def __init__(
        self,
        message: str = "Akses ditolak: permission tidak mencukupi.",
        *,
        permission: str | None = None,
        scope: dict[str, str] | None = None,
    ):
        super().__init__(message, code="FORBIDDEN")
        self.permission = permission
        self.scope = scope


class ScopeViolationError(ActionError):
    """User lacks required scope for the action."""

    def __init__(
        self,
        message: str = "Akses ditolak: scope tidak valid.",
        *,
        scope_type: str | None = None,
        scope_key: str | None = None,
        scope_value: str | None = None,
    ):
        super().__init__(message, code="SCOPE_VIOLATION")
        self.scope_type = scope_type
        self.scope_key = scope_key
        self.scope_value = scope_value


class EntityNotFoundError(ActionError):
    """Referenced entity does not exist."""

    def __init__(
        self,
        message: str = "Entity tidak ditemukan.",
        *,
        entity_type: str | None = None,
        entity_id: str | None = None,
    ):
        super().__init__(message, code="NOT_FOUND")
        self.entity_type = entity_type
        self.entity_id = entity_id


class AmbiguousEntityError(ActionError):
    """Multiple entities match; clarification needed."""

    def __init__(
        self,
        message: str = "Entitas ambigu: ditemukan beberapa kandidat.",
        *,
        entity_type: str | None = None,
        candidates: list[dict[str, Any]] | None = None,
    ):
        super().__init__(message, code="AMBIGUOUS_ENTITY")
        self.entity_type = entity_type
        self.candidates = candidates or []


class ConfirmationRequiredError(ActionError):
    """Mutation action requires confirmation before execution."""

    def __init__(
        self,
        message: str = "Konfirmasi diperlukan sebelum eksekusi.",
        *,
        confirmation_token: str | None = None,
        expires_at: str | None = None,
        summary: str | None = None,
        parameters: dict[str, Any] | None = None,
    ):
        super().__init__(message, code="CONFIRMATION_REQUIRED")
        self.confirmation_token = confirmation_token
        self.expires_at = expires_at
        self.summary = summary
        self.parameters = parameters or {}


class IdempotencyConflictError(ActionError):
    """Request with same request_id already processed or in progress."""

    def __init__(
        self,
        message: str = "Request duplikat: request_id sudah diproses.",
        *,
        existing_status: str | None = None,
        existing_response: str | None = None,
    ):
        super().__init__(message, code="IDEMPOTENCY_CONFLICT")
        self.existing_status = existing_status
        self.existing_response = existing_response


class BusinessRuleError(ActionError):
    """Business validation failed."""

    def __init__(self, message: str, *, code: str = "BUSINESS_RULE_VIOLATION"):
        super().__init__(message, code=code)


class GatewayError(ActionError):
    """Downstream service (Apps Script) unavailable."""

    def __init__(self, message: str = "Gateway tidak tersedia."):
        super().__init__(message, code="GATEWAY_ERROR")


class ConfirmationTokenInvalidError(ActionError):
    """Confirmation token invalid, expired, or already used."""

    def __init__(self, message: str = "Token konfirmasi tidak valid atau kadaluarsa."):
        super().__init__(message, code="CONFIRMATION_TOKEN_INVALID")


__all__ = [
    "ActionError",
    "UnsupportedActionError",
    "ActionValidationError",
    "AuthorizationError",
    "PermissionDeniedError",
    "ScopeViolationError",
    "EntityNotFoundError",
    "AmbiguousEntityError",
    "ConfirmationRequiredError",
    "IdempotencyConflictError",
    "BusinessRuleError",
    "GatewayError",
    "ConfirmationTokenInvalidError",
]
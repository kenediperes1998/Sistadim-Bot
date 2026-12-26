# /home/nitesane98/Documents/Sistadim-ERP/src/actions/responses.py
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Literal
from pydantic import BaseModel, ConfigDict, Field


ActionStatus = Literal[
    "SUCCESS",
    "CLARIFICATION_REQUIRED",
    "CONFIRMATION_REQUIRED",
    "VALIDATION_ERROR",
    "AMBIGUOUS_ENTITY",
    "FORBIDDEN",
    "NOT_FOUND",
    "CONFLICT",
    "FAILED",
]


class ClarificationDetail(BaseModel):
    model_config = ConfigDict(extra="forbid")

    field: str
    message: str
    candidates: list[str] | None = None


class ConfirmationDetail(BaseModel):
    model_config = ConfigDict(extra="forbid")

    confirmation_token: str
    expires_at: str
    action: str
    summary: str
    parameters: dict[str, Any]


class ValidationErrorDetail(BaseModel):
    model_config = ConfigDict(extra="forbid")

    field: str
    message: str
    code: str


class AmbiguousEntityDetail(BaseModel):
    model_config = ConfigDict(extra="forbid")

    entity_type: str
    candidates: list[dict[str, Any]]
    message: str


class ErrorDetail(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: str
    message: str
    field: str | None = None


class ActionResponse(BaseModel):
    """Canonical response from Action Gateway to OpenClaw."""

    model_config = ConfigDict(extra="forbid")

    status: ActionStatus
    request_id: str
    conversation_id: str
    action: str
    timestamp: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    data: dict[str, Any] | None = None
    clarification: ClarificationDetail | None = None
    confirmation: ConfirmationDetail | None = None
    validation_errors: list[ValidationErrorDetail] | None = None
    ambiguous_entity: AmbiguousEntityDetail | None = None
    error: ErrorDetail | None = None

    @classmethod
    def success(
        cls,
        *,
        request_id: str,
        conversation_id: str,
        action: str,
        data: dict[str, Any] | None = None,
    ) -> ActionResponse:
        return cls(
            status="SUCCESS",
            request_id=request_id,
            conversation_id=conversation_id,
            action=action,
            data=data,
        )

    @classmethod
    def with_clarification(
        cls,
        *,
        request_id: str,
        conversation_id: str,
        action: str,
        field: str,
        message: str,
        candidates: list[str] | None = None,
    ) -> ActionResponse:
        return cls(
            status="CLARIFICATION_REQUIRED",
            request_id=request_id,
            conversation_id=conversation_id,
            action=action,
            clarification=ClarificationDetail(
                field=field, message=message, candidates=candidates
            ),
        )

    @classmethod
    def with_confirmation(
        cls,
        *,
        request_id: str,
        conversation_id: str,
        action: str,
        confirmation_token: str,
        expires_at: str,
        summary: str,
        parameters: dict[str, Any],
    ) -> ActionResponse:
        return cls(
            status="CONFIRMATION_REQUIRED",
            request_id=request_id,
            conversation_id=conversation_id,
            action=action,
            confirmation=ConfirmationDetail(
                confirmation_token=confirmation_token,
                expires_at=expires_at,
                action=action,
                summary=summary,
                parameters=parameters,
            ),
        )

    @classmethod
    def validation_error(
        cls,
        *,
        request_id: str,
        conversation_id: str,
        action: str,
        errors: list[ValidationErrorDetail],
    ) -> ActionResponse:
        return cls(
            status="VALIDATION_ERROR",
            request_id=request_id,
            conversation_id=conversation_id,
            action=action,
            validation_errors=errors,
        )

    @classmethod
    def with_ambiguous_entity(
        cls,
        *,
        request_id: str,
        conversation_id: str,
        action: str,
        entity_type: str,
        candidates: list[dict[str, Any]],
        message: str,
    ) -> ActionResponse:
        return cls(
            status="AMBIGUOUS_ENTITY",
            request_id=request_id,
            conversation_id=conversation_id,
            action=action,
            ambiguous_entity=AmbiguousEntityDetail(
                entity_type=entity_type, candidates=candidates, message=message
            ),
        )

    @classmethod
    def forbidden(
        cls,
        *,
        request_id: str,
        conversation_id: str,
        action: str,
        message: str = "Akses ditolak: permission tidak mencukupi.",
    ) -> ActionResponse:
        return cls(
            status="FORBIDDEN",
            request_id=request_id,
            conversation_id=conversation_id,
            action=action,
            error=ErrorDetail(code="FORBIDDEN", message=message),
        )

    @classmethod
    def not_found(
        cls,
        *,
        request_id: str,
        conversation_id: str,
        action: str,
        message: str = "Resource tidak ditemukan.",
    ) -> ActionResponse:
        return cls(
            status="NOT_FOUND",
            request_id=request_id,
            conversation_id=conversation_id,
            action=action,
            error=ErrorDetail(code="NOT_FOUND", message=message),
        )

    @classmethod
    def conflict(
        cls,
        *,
        request_id: str,
        conversation_id: str,
        action: str,
        message: str = "Konflik: resource sudah ada atau transisi tidak valid.",
    ) -> ActionResponse:
        return cls(
            status="CONFLICT",
            request_id=request_id,
            conversation_id=conversation_id,
            action=action,
            error=ErrorDetail(code="CONFLICT", message=message),
        )

    @classmethod
    def failed(
        cls,
        *,
        request_id: str,
        conversation_id: str,
        action: str,
        message: str = "Eksekusi gagal.",
        code: str = "FAILED",
    ) -> ActionResponse:
        return cls(
            status="FAILED",
            request_id=request_id,
            conversation_id=conversation_id,
            action=action,
            error=ErrorDetail(code=code, message=message),
        )


__all__ = [
    "ActionStatus",
    "ActionResponse",
    "ClarificationDetail",
    "ConfirmationDetail",
    "ValidationErrorDetail",
    "AmbiguousEntityDetail",
    "ErrorDetail",
]
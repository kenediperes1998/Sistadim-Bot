# /home/nitesane98/Documents/Sistadim-ERP/src/actions/executor.py
"""Deterministic Action Executor.

Pipeline eksekusi (urutan WAJIB dipertahankan untuk keamanan):
    1. Idempotency gate (cek request_id sudah diproses? -> replay/conflict)
    2. Resolve action dari registry (TANPA dynamic import / eval / exec)
    3. Validasi parameter via Pydantic model typed per action
    4. Authorisasi: permission + scope berbasis RBAC existing (Spreadsheet A)
    5. Confirmation gate untuk mutation yang membutuhkan konfirmasi
    6. Eksekusi handler (hanya lewat service yang sudah ada; tidak pernah
       bare-metal Apps Script write)
    7. Audit log (persistent/fallback via src.whatsapp.request_log)
    8. Canonical ActionResponse

Catatan: FastAPI = Deterministic Action Gateway. OpenClaw hanya mengusulkan
action; seluruh keputusan eksekusi, auth, dan audit berada di sini.
"""

from __future__ import annotations

import hashlib
import logging
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any

from pydantic import BaseModel

from src.actions.context import ExecutionContext
from src.actions.errors import (
    ActionError,
    ActionValidationError,
    AuthorizationError,
    BusinessRuleError,
    ConfirmationRequiredError,
    EntityNotFoundError,
    GatewayError,
    IdempotencyConflictError,
    PermissionDeniedError,
    UnsupportedActionError,
)
from src.actions.registry import ActionDefinition, ActionRegistry
from src.actions.responses import ActionResponse, ValidationErrorDetail
from src.actions.schemas import OpenClawActionRequest
from src.actions.tokens import ConfirmationStore
from src.auth.access import AccessManager

logger = logging.getLogger(__name__)

_CONFIRMATION_TTL_SECONDS = 600


class ActionExecutor:
    """Executes OpenClaw action proposals with full deterministic pipeline."""

    def __init__(
        self,
        registry: ActionRegistry,
        access_manager: AccessManager | None = None,
        confirmation_store: ConfirmationStore | None = None,
    ):
        self.registry = registry
        if access_manager is None:
            from src.auth.runtime import access_manager as canonical_access

            access_manager = canonical_access
        self.access_manager = access_manager
        self.confirmation_store = confirmation_store or ConfirmationStore()

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    async def execute(
        self,
        request: OpenClawActionRequest,
        user_id: str,
        *,
        channel: str | None = None,
    ) -> ActionResponse:
        context = ExecutionContext.create(
            request_id=request.request_id,
            conversation_id=request.conversation_id,
            user_id=user_id,
            channel=channel or request.channel,
        )

        # 1. Idempotency gate
        existing = self._idempotency_previous(request.request_id)
        if existing is not None:
            return self._from_existing(existing, context)

        # 2. Resolve action
        definition = self.registry.get(request.action)
        if definition is None:
            return ActionResponse.failed(
                request_id=request.request_id,
                conversation_id=request.conversation_id,
                action=request.action,
                message=f"Action '{request.action}' tidak dikenal.",
                code="UNSUPPORTED_ACTION",
            )

        # 3. Validate parameters (typed model)
        validated = self._validate_params(definition, request)
        if isinstance(validated, ActionResponse):
            self._audit_final(context, definition, request, validated.status)
            return validated

        # 4. Authorize (permission + scope extant)
        auth_error = self._authorize(context, definition)
        if auth_error is not None:
            self._audit_final(context, definition, request, auth_error.status)
            return auth_error

        # 5. Confirmation gate (only for mutation actions needing it)
        if definition.mutation and definition.requires_confirmation:
            confirmation = self._require_confirmation(
                context, definition, request, validated
            )
            self._audit_final(
                context, definition, request, "CONFIRMATION_REQUIRED"
            )
            return confirmation

        # 6. Execute handler
        try:
            data = await definition.handler(
                context=context, params=validated
            )
        except ActionError as exc:
            self._audit_final(context, definition, request, "FAILED")
            return self._action_error_to_response(exc, context, definition)
        except Exception as exc:
            logger.exception(
                "Action '%s' unexpected request_id=%s: %s",
                definition.name, request.request_id, exc,
            )
            self._audit_final(context, definition, request, "FAILED")
            return ActionResponse.failed(
                request_id=context.request_id,
                conversation_id=context.conversation_id,
                action=definition.name,
                message="Eksekusi gagal (unexpected error).",
                code="INTERNAL_ERROR",
            )

        self._audit_final(context, definition, request, "SUCCESS")
        return ActionResponse.success(
            request_id=context.request_id,
            conversation_id=context.conversation_id,
            action=definition.name,
            data=data,
        )

    async def confirm(
        self,
        *,
        token: str,
        request: OpenClawActionRequest,
        user_id: str,
    ) -> ActionResponse:
        record = self.confirmation_store.pop(token)
        if record is None:
            return ActionResponse.failed(
                request_id=request.request_id,
                conversation_id=request.conversation_id,
                action=request.action,
                message="Token konfirmasi tidak valid atau sudah kadaluarsa.",
                code="CONFIRMATION_TOKEN_INVALID",
            )
        if record.get("user_id") != user_id:
            return ActionResponse.forbidden(
                request_id=request.request_id,
                conversation_id=request.conversation_id,
                action=request.action,
                message="Token konfirmasi milik user lain.",
            )

        action = str(record.get("action") or "").strip()
        conversation_id = str(record.get("conversation_id") or request.conversation_id)
        parameters = record.get("parameters") or {}
        context = ExecutionContext.create(
            request_id=request.request_id,
            conversation_id=conversation_id,
            user_id=user_id,
            channel=request.channel,
        )
        definition = self.registry.get(action)
        if definition is None:
            return ActionResponse.failed(
                request_id=context.request_id,
                conversation_id=context.conversation_id,
                action=action,
                message=f"Action '{action}' tidak dikenal.",
                code="UNSUPPORTED_ACTION",
            )

        try:
            params = definition.params_model.model_validate(parameters)
            data = await definition.handler(context=context, params=params)
        except ActionError as exc:
            self._audit_final(context, definition, request, "FAILED")
            return self._action_error_to_response(exc, context, definition)
        except Exception as exc:
            logger.exception(
                "Confirm action '%s' unexpected request_id=%s: %s",
                definition.name, request.request_id, exc,
            )
            self._audit_final(context, definition, request, "FAILED")
            return ActionResponse.failed(
                request_id=context.request_id,
                conversation_id=context.conversation_id,
                action=definition.name,
                message="Konfirmasi eksekusi gagal (unexpected error).",
                code="INTERNAL_ERROR",
            )

        self._audit_final(context, definition, request, "SUCCESS")
        return ActionResponse.success(
            request_id=context.request_id,
            conversation_id=context.conversation_id,
            action=definition.name,
            data=data,
        )

    def catalog(
        self,
        user_id: str,
        permission_codes: list[str] | None = None,
    ) -> list[dict[str, Any]]:
        """Return tool metadata (safe, no internal details) for OpenClaw."""
        if permission_codes is None:
            authorization = getattr(self.access_manager, "authorization", None)
            try:
                permission_codes = (
                    authorization.permission_codes(user_id)
                    if authorization is not None
                    else []
                )
            except Exception:
                permission_codes = []
        actions = self.registry.filter_by_permission(permission_codes or [])
        return [
            {
                "name": action.name,
                "description": action.description,
                "parameters_schema": self._schema_dict(action),
                "mutation": action.mutation,
                "requires_confirmation": action.requires_confirmation,
                "permission": action.permission,
            }
            for action in actions
        ]

    # ------------------------------------------------------------------
    # Internal pipeline helpers
    # ------------------------------------------------------------------

    def _validate_params(
        self,
        definition: ActionDefinition,
        request: OpenClawActionRequest,
    ) -> BaseModel | ActionResponse:
        model = definition.params_model
        try:
            return model.model_validate(request.parameters or {})
        except Exception as exc:
            errors = self._pydantic_errors(exc)
            return ActionResponse.validation_error(
                request_id=request.request_id,
                conversation_id=request.conversation_id,
                action=definition.name,
                errors=errors,
            )

    def _authorize(
        self,
        context: ExecutionContext,
        definition: ActionDefinition,
    ) -> ActionResponse | None:
        if not definition.permission:
            return None
        try:
            self.access_manager.require(context.user_id, definition.permission)
        except PermissionError as exc:
            logger.warning(
                "Permission ditolak user=%s action=%s: %s",
                context.user_id, definition.name, exc,
            )
            return ActionResponse.forbidden(
                request_id=context.request_id,
                conversation_id=context.conversation_id,
                action=definition.name,
                message="Akses ditolak: permission tidak mencukupi.",
            )
        return None

    def _require_confirmation(
        self,
        context: ExecutionContext,
        definition: ActionDefinition,
        request: OpenClawActionRequest,
        validated_params: BaseModel,
    ) -> ActionResponse:
        token = hashlib.sha256(
            (
                f"{context.request_id}:{context.user_id}:{definition.name}:"
                f"{secrets.token_urlsafe(24)}"
            ).encode("utf-8")
        ).hexdigest()
        expires_at = (
            datetime.now(timezone.utc) + timedelta(seconds=_CONFIRMATION_TTL_SECONDS)
        ).isoformat()

        params_dict = validated_params.model_dump()
        summary = f"{definition.description or definition.name}: {params_dict}"
        self.confirmation_store.put(
            token,
            user_id=context.user_id,
            action=definition.name,
            parameters=params_dict,
            summary=summary,
            conversation_id=context.conversation_id,
        )
        return ActionResponse.with_confirmation(
            request_id=context.request_id,
            conversation_id=context.conversation_id,
            action=definition.name,
            confirmation_token=token,
            expires_at=expires_at,
            summary=summary,
            parameters=params_dict,
        )

    def _action_error_to_response(
        self,
        exc: ActionError,
        context: ExecutionContext,
        definition: ActionDefinition,
    ) -> ActionResponse:
        return ActionResponse.failed(
            request_id=context.request_id,
            conversation_id=context.conversation_id,
            action=definition.name,
            message=exc.message,
            code=exc.code,
        )

    # ------------------------------------------------------------------
    # Idempotency + audit
    # ------------------------------------------------------------------

    def _idempotency_previous(self, request_id: str) -> dict[str, Any] | None:
        """Check persistent dB_request for a prior row for this request_id."""
        try:
            from src.whatsapp.request_log import find_request

            row = find_request(request_id)
        except Exception as exc:
            logger.warning(
                "Idempotency lookup gagal request_id=%s: %s", request_id, exc
            )
            return None
        if not row:
            return None
        return row

    def _from_existing(
        self, row: dict[str, Any], context: ExecutionContext
    ) -> ActionResponse:
        status = str(row.get("status") or "").strip().upper()
        response_text = row.get("response_text") or ""
        action = str(row.get("action") or "") or "unknown"
        if status == "SUCCESS":
            return ActionResponse.success(
                request_id=context.request_id,
                conversation_id=context.conversation_id,
                action=action,
                data={"replayed": True, "response": response_text},
            )
        if status == "REJECTED":
            return ActionResponse.forbidden(
                request_id=context.request_id,
                conversation_id=context.conversation_id,
                action=action,
                message="Request sebelumnya ditolak.",
            )
        return ActionResponse.failed(
            request_id=context.request_id,
            conversation_id=context.conversation_id,
            action=action,
            message=f"Request sudah diproses dengan status {status}.",
            code="IDEMPOTENCY_CONFLICT",
        )

    def _audit_final(
        self,
        context: ExecutionContext,
        definition: ActionDefinition | None,
        request: OpenClawActionRequest,
        status: str,
    ) -> None:
        """Fire-and-forget audit; never raise on the OpenClaw execution path."""
        try:
            from src.whatsapp.request_log import enqueue_request_final

            enqueue_request_final(
                request_id=context.request_id,
                sender_phone=context.user_id,
                user_id=context.user_id,
                module="openclaw_actions",
                action=(definition.name if definition else request.action),
                status=status,
                text=request.original_text or "",
                response_text="",
                error="" if status == "SUCCESS" else f"status={status}",
            )
        except Exception as exc:
            logger.warning(
                "Audit final gagal request_id=%s: %s",
                context.request_id, exc,
            )

    @staticmethod
    def _pydantic_errors(exc: Exception) -> list[ValidationErrorDetail]:
        errors: list[ValidationErrorDetail] = []
        try:
            from pydantic import ValidationError

            if isinstance(exc, ValidationError):
                for err in exc.errors():
                    loc = err.get("loc") or ("body",)
                    path = ".".join(
                        str(part) for part in loc if part != "body"
                    )
                    errors.append(
                        ValidationErrorDetail(
                            field=path or "body",
                            message=err.get("msg") or "validasi gagal",
                            code=str(err.get("type") or "validation_error"),
                        )
                    )
        except Exception:
            errors.append(
                ValidationErrorDetail(
                    field="body",
                    message="Validasi parameter gagal.",
                    code="validation_error",
                )
            )
        return errors

    @staticmethod
    def _schema_dict(definition: ActionDefinition) -> dict[str, Any]:
        try:
            return definition.params_model.model_json_schema()
        except Exception:
            return {"type": "object"}


__all__ = ["ActionExecutor"]
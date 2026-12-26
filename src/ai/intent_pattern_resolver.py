from __future__ import annotations

import logging
from typing import Any, Optional

from src.services import query_filter as qf

logger = logging.getLogger(__name__)

class IntentPatternResolver:
    FIELDS = (
        "frequency", "is_correct", "updated_at", "created_at",
        "intent", "phrase",
    )
    OPERATIONS = {"CREATE", "READ", "UPDATE", "DELETE"}

    def __init__(self, repository=None):
        del repository

    def resolve(self, text: str) -> Optional[dict[str, Any]]:
        normalized = " ".join(str(text or "").strip().lower().split())
        if not normalized:
            return None
        from src.services.intent_registry import get_registry
        match = get_registry().resolve_pattern(normalized)
        if match is None:
            return None
        parameter, parameter_type = qf.find_parameter(text)
        return {
            "intent": match["intent"],
            "operation": match.get("operation") or "READ",
            "entity": match.get("entity") or "",
            "action": match.get("action") or "",
            "confidence": round(float(match.get("confidence") or 0.0), 4),
            "operation_source": "PATTERN",
            "parameter": parameter,
            "parameter_type": parameter_type,
        }

    def record_if_new(
        self, *, phrase: str, intent: str,
        operation: str = "READ", entity: str = "",
        action: str = "", confidence: float = 1.0,
        operation_source: str = "AI",
    ) -> dict[str, Any] | None:
        from src.services.intent_registry import get_registry
        return get_registry().record_pattern(
            phrase=phrase, intent=intent, operation=operation,
            entity=entity, action=action, confidence=confidence,
            operation_source=operation_source,
        )

    def record_command(
        self, phrase: str, intent: str, operation: str,
        entity: str = "", action: str = "",
        confidence: float = 1.0, operation_source: str = "AI",
    ) -> Optional[dict[str, Any]]:
        """Alias lama — tetap dipertahankan; delegasi ke `record_if_new`."""
        return self.record_if_new(
            phrase=phrase, intent=intent, operation=operation,
            entity=entity, action=action,
            confidence=confidence, operation_source=operation_source,
        )

    @staticmethod
    def _extract_parameter(text: str) -> tuple[Optional[str], Optional[str]]:
        return qf.find_parameter(text)


__all__ = ["IntentPatternResolver"]
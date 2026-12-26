# /home/nitesane98/Documents/Sistadim-ERP/src/actions/registry.py
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Awaitable

from pydantic import BaseModel


@dataclass(frozen=True)
class ActionDefinition:
    """Immutable definition of an executable action.

    Attributes:
        name: Canonical action name (e.g., "sales.report", "production.create").
        permission: Permission code required (e.g., "penjualan.read", "produksi.create").
        params_model: Pydantic model for typed parameter validation.
        handler: Async callable that executes the business logic.
        mutation: True if action mutates ERP state.
        requires_confirmation: True if mutation requires explicit confirmation.
        scope_required: Optional scope type/key for object-level authorization.
        description: Human-readable description for OpenClaw tool catalog.
    """

    name: str
    permission: str
    params_model: type[BaseModel]
    handler: Callable[..., Awaitable[dict[str, Any]]]
    mutation: bool
    requires_confirmation: bool
    scope_required: bool = False
    scope_type: str | None = None
    scope_key: str | None = None
    description: str = ""


class ActionRegistry:
    """Single authority for all executable actions.

    Registration is explicit; no dynamic import, eval, or arbitrary function
    execution based on LLM output.
    """

    def __init__(self) -> None:
        self._actions: dict[str, ActionDefinition] = {}

    def register(self, definition: ActionDefinition) -> None:
        key = definition.name.lower()
        if key in self._actions:
            raise ValueError(f"Action '{key}' sudah terdaftar.")
        self._actions[key] = definition

    def get(self, name: str) -> ActionDefinition | None:
        return self._actions.get(name.lower())

    def all(self) -> list[ActionDefinition]:
        return list(self._actions.values())

    def names(self) -> list[str]:
        return list(self._actions.keys())

    def filter_by_permission(self, permission_codes: list[str]) -> list[ActionDefinition]:
        """Filter actions by user's permission codes (for tool catalog)."""
        permitted = set(permission_codes)
        return [
            action
            for action in self._actions.values()
            if action.permission in permitted
        ]


_registry: ActionRegistry | None = None


def get_registry() -> ActionRegistry:
    global _registry
    if _registry is None:
        _registry = ActionRegistry()
    return _registry


def register_action(definition: ActionDefinition) -> None:
    get_registry().register(definition)


__all__ = [
    "ActionDefinition",
    "ActionRegistry",
    "get_registry",
    "register_action",
]
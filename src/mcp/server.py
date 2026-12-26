"""MCP JSON-RPC 2.0 handler — facade di atas ActionRegistry/ActionExecutor.

Kontrak:
    handler.handle(payload, user_id=...) -> dict | None

Metode yang didukung (subset MCP 2024-11-05):
    initialize, notifications/initialized, ping, tools/list, tools/call

Batas cakupan (C.1/C.4):
    - Reuse `ActionRegistry` + `ActionExecutor` yang sudah ada.
    - Hanya action `mutation=False` yang diekspos (read-only).
    - Action tanpa `permission` (mis. `whoami`) tetap diekspos
      (konsisten dengan `ActionExecutor._authorize`).
"""
from __future__ import annotations

import json
import logging
import threading
from typing import Any

from src.actions.executor import ActionExecutor
from src.actions.registry import ActionDefinition, ActionRegistry
from src.actions.registry_setup import registry as _default_registry
from src.actions.schemas import OpenClawActionRequest
from src.auth.runtime import access_manager

logger = logging.getLogger(__name__)

_PROTOCOL_VERSION = "2024-11-05"
_SERVER_NAME = "sistadim-erp"
_SERVER_VERSION = "1.0.0"

# JSON-RPC error codes (spec).
_ERR_INVALID_REQUEST = -32600
_ERR_METHOD_NOT_FOUND = -32601
_ERR_INTERNAL = -32603


def _to_mcp_name(action_name: str) -> str:
    """`sales.report` → `sales_report` (MCP name constraint)."""
    return str(action_name or "").replace(".", "_")


def _from_mcp_name(mcp_name: str, registry: ActionRegistry | None = None) -> str | None:
    """`sales_report` → `sales.report` (lookup via registry)."""
    target = str(mcp_name or "").strip()
    if not target:
        return None
    reg = registry or _default_registry
    for action in reg.all():
        if _to_mcp_name(action.name) == target:
            return action.name
    return None


def _format_result(payload: dict[str, Any]) -> str:
    return json.dumps(payload, ensure_ascii=False, indent=2, default=str)


class MCPHandler:
    def __init__(
        self,
        registry: ActionRegistry | None = None,
        executor: ActionExecutor | None = None,
    ):
        self.registry = registry or _default_registry
        self.executor = executor or ActionExecutor(
            registry=self.registry,
            access_manager=access_manager,
        )

    # ------------------------------------------------------------------
    # Public entry
    # ------------------------------------------------------------------
    async def handle(
        self,
        payload: Any,
        *,
        user_id: str,
    ) -> dict[str, Any] | None:
        if not isinstance(payload, dict):
            return self._error(None, _ERR_INVALID_REQUEST, "Invalid Request")

        if payload.get("jsonrpc") != "2.0":
            return self._error(
                payload.get("id"), _ERR_INVALID_REQUEST,
                "jsonrpc harus '2.0'",
            )

        req_id = payload.get("id")
        method = str(payload.get("method") or "")
        params = payload.get("params") or {}

        if method == "initialize":
            return self._ok(req_id, {
                "protocolVersion": _PROTOCOL_VERSION,
                "capabilities": {"tools": {}},
                "serverInfo": {
                    "name": _SERVER_NAME,
                    "version": _SERVER_VERSION,
                },
            })

        if method == "notifications/initialized":
            # Notification: no response (route returns 204).
            return None

        if method == "ping":
            return self._ok(req_id, {})

        if method == "tools/list":
            return self._ok(req_id, {"tools": self._list_tools(user_id)})

        if method == "tools/call":
            return await self._call_tool(req_id, params, user_id=user_id)

        return self._error(
            req_id, _ERR_METHOD_NOT_FOUND,
            f"Method not supported: {method!r}",
        )

    # ------------------------------------------------------------------
    # tools/list
    # ------------------------------------------------------------------
    def _list_tools(self, user_id: str) -> list[dict[str, Any]]:
        try:
            permissions = list(
                access_manager.authorization.permission_codes(user_id) or []
            )
        except Exception as exc:  # noqa: BLE001
            logger.warning(
                "MCP tools/list: permission_codes gagal user=%s: %s",
                user_id, exc,
            )
            permissions = []
        permitted = set(permissions)

        tools: list[dict[str, Any]] = []
        for action in self.registry.all():
            if action.mutation:
                continue
            # Action tanpa permission (mis. whoami) tetap diekspos —
            # konsisten dengan ActionExecutor._authorize yang skip.
            if action.permission and action.permission not in permitted:
                continue
            tools.append({
                "name": _to_mcp_name(action.name),
                "description": action.description or action.name,
                "inputSchema": self._schema(action),
            })
        return tools

    @staticmethod
    def _schema(action: ActionDefinition) -> dict[str, Any]:
        try:
            schema = action.params_model.model_json_schema()
            schema.setdefault("type", "object")
            schema.pop("title", None)
            return schema
        except Exception:
            return {"type": "object", "properties": {}}

    # ------------------------------------------------------------------
    # tools/call
    # ------------------------------------------------------------------
    async def _call_tool(
        self,
        req_id: Any,
        params: dict[str, Any],
        *,
        user_id: str,
    ) -> dict[str, Any]:
        mcp_name = str(params.get("name") or "").strip()
        arguments = dict(params.get("arguments") or {})
        action_name = _from_mcp_name(mcp_name, self.registry)
        if action_name is None:
            return self._ok(req_id, {
                "content": [{
                    "type": "text",
                    "text": f"Tool tidak dikenal: {mcp_name!r}",
                }],
                "isError": True,
            })

        request = OpenClawActionRequest(
            request_id=f"mcp-{req_id}",
            conversation_id="mcp",
            channel="web",
            action=action_name,
            parameters=arguments,
        )
        try:
            response = await self.executor.execute(request, user_id=user_id)
        except Exception as exc:  # noqa: BLE001
            logger.exception("MCP tools/call gagal action=%s", action_name)
            return self._ok(req_id, {
                "content": [{"type": "text", "text": f"Error: {exc}"}],
                "isError": True,
            })

        payload = response.model_dump()
        text = _format_result(payload)
        return self._ok(req_id, {
            "content": [{"type": "text", "text": text}],
            "isError": response.status != "SUCCESS",
            "structuredContent": payload,
        })

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------
    @staticmethod
    def _ok(req_id: Any, result: Any) -> dict[str, Any]:
        return {"jsonrpc": "2.0", "id": req_id, "result": result}

    @staticmethod
    def _error(req_id: Any, code: int, message: str) -> dict[str, Any]:
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "error": {"code": code, "message": message},
        }


_singleton: MCPHandler | None = None
_singleton_lock = threading.Lock()


def get_mcp_handler() -> MCPHandler:
    global _singleton
    if _singleton is None:
        with _singleton_lock:
            if _singleton is None:
                _singleton = MCPHandler()
    return _singleton


__all__ = [
    "MCPHandler",
    "get_mcp_handler",
    "_to_mcp_name",
    "_from_mcp_name",
]
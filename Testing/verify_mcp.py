#!/usr/bin/env python3
"""Verifikasi integrasi MCP (berbasis Python, bukan SQL).

Cakupan:
    1. Keberadaan file baru.
    2. Import `MCPHandler` & router.
    3. Konversi nama tool (dot ↔ underscore).
    4. Protokol JSON-RPC (initialize, ping, notifications, tools/list,
       unknown method, invalid jsonrpc).

Tidak memerlukan DB atau server berjalan untuk sebagian besar cek.
`tools/list` dijalankan dengan `user_id` sintetis — hanya memvalidasi
format respons, bukan isi permission.
"""
from __future__ import annotations

import asyncio
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def _check(label: str, cond: bool, detail: str = "") -> bool:
    mark = "OK  " if cond else "FAIL"
    print(f"[{mark}] {label}" + (f" — {detail}" if detail else ""))
    return cond


def verify_files_exist() -> bool:
    files = [
        "src/mcp/__init__.py",
        "src/mcp/server.py",
        "api/routes/mcp.py",
        "scripts/mcp_stdio.py",
    ]
    ok = True
    for f in files:
        ok &= _check(f"file ada: {f}", (ROOT / f).is_file())
    return ok


def verify_imports() -> bool:
    ok = True
    try:
        from src.mcp import MCPHandler, get_mcp_handler  # noqa: F401
        ok &= _check("import src.mcp.MCPHandler", True)
    except Exception as exc:
        ok &= _check("import src.mcp.MCPHandler", False, str(exc))
    try:
        from api.routes.mcp import router  # noqa: F401
        ok &= _check("import api.routes.mcp.router", True)
    except Exception as exc:
        ok &= _check("import api.routes.mcp.router", False, str(exc))
    return ok


def verify_name_mapping() -> bool:
    try:
        from src.mcp.server import _from_mcp_name, _to_mcp_name
    except Exception as exc:
        _check("import name mapping", False, str(exc))
        return False
    ok = True
    ok &= _check(
        "_to_mcp_name('sales.report') == 'sales_report'",
        _to_mcp_name("sales.report") == "sales_report",
    )
    ok &= _check(
        "_from_mcp_name('sales_report') == 'sales.report'",
        _from_mcp_name("sales_report") == "sales.report",
    )
    ok &= _check(
        "_from_mcp_name('__unknown__') is None",
        _from_mcp_name("__unknown__") is None,
    )
    return ok


async def _verify_protocol_async() -> bool:
    from src.mcp.server import MCPHandler

    try:
        handler = MCPHandler()
    except Exception as exc:
        _check("instantiationsi MCPHandler", False, str(exc))
        return False
    _check("instantiationsi MCPHandler", True)

    ok = True
    fake_user = "__verify_mcp__"

    # 1. initialize
    resp = await handler.handle(
        {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}},
        user_id=fake_user,
    )
    ok &= _check("initialize: jsonrpc=2.0", resp.get("jsonrpc") == "2.0")
    ok &= _check("initialize: id=1", resp.get("id") == 1)
    result = resp.get("result") or {}
    ok &= _check(
        "initialize: protocolVersion ada",
        "protocolVersion" in result,
        str(result.get("protocolVersion", "")),
    )
    ok &= _check(
        "initialize: capabilities.tools",
        "tools" in (result.get("capabilities") or {}),
    )

    # 2. ping
    resp = await handler.handle(
        {"jsonrpc": "2.0", "id": 2, "method": "ping"},
        user_id=fake_user,
    )
    ok &= _check("ping: result={}", resp.get("result") == {})

    # 3. notifications/initialized → None
    resp = await handler.handle(
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        user_id=fake_user,
    )
    ok &= _check("notification: returns None", resp is None)

    # 4. tools/list — format array (user fake → mungkin kosong)
    resp = await handler.handle(
        {"jsonrpc": "2.0", "id": 4, "method": "tools/list"},
        user_id=fake_user,
    )
    result = resp.get("result") or {}
    tools = result.get("tools")
    ok &= _check(
        "tools/list: tools adalah list",
        isinstance(tools, list),
        f"count={len(tools) if isinstance(tools, list) else '?'}",
    )

    # 5. unknown method
    resp = await handler.handle(
        {"jsonrpc": "2.0", "id": 5, "method": "unknown/method"},
        user_id=fake_user,
    )
    ok &= _check(
        "unknown method: code=-32601",
        (resp.get("error") or {}).get("code") == -32601,
    )

    # 6. invalid jsonrpc
    resp = await handler.handle(
        {"jsonrpc": "1.0", "id": 6, "method": "ping"},
        user_id=fake_user,
    )
    ok &= _check(
        "invalid jsonrpc: code=-32600",
        (resp.get("error") or {}).get("code") == -32600,
    )

    return ok


def verify_protocol() -> bool:
    try:
        return asyncio.run(_verify_protocol_async())
    except Exception as exc:
        _check("protokol async", False, str(exc))
        return False


def main() -> int:
    print("=" * 60)
    print("VERIFIKASI MCP (Model Context Protocol)")
    print("=" * 60)
    print()

    checks: list[tuple[str, bool]] = [
        ("Files", verify_files_exist()),
        ("Imports", verify_imports()),
        ("Name mapping", verify_name_mapping()),
        ("Protocol", verify_protocol()),
    ]

    print()
    print("=" * 60)
    failed = [name for name, ok in checks if not ok]
    if failed:
        print(f"FAILED: {failed}")
        return 1
    print("SEMUA VERIFIKASI LULUS.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
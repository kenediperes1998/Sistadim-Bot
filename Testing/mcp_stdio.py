#!/usr/bin/env python3
"""Stdio proxy MCP → FastAPI `/mcp` (HTTP JSON-RPC).

Dipakai oleh Claude Desktop / Claude Code yang hanya mendukung stdio
transport. Skrip ini meneruskan newline-delimited JSON-RPC dari stdin
ke `POST /mcp`, lalu mencetak respons ke stdout.

Env yang dibaca:
    MCP_API_URL          (default: http://127.0.0.1:8000/mcp)
    MCP_SERVICE_SECRET   (= OPENCLAW_SHARED_SECRET)
    MCP_JWT              (Bearer JWT dari POST /auth/login)

Contoh Claude Desktop config
(~/.config/claude/claude_desktop_config.json):
    {
      "mcpServers": {
        "sistadim-erp": {
          "command": "python3",
          "args": ["/abs/path/Sistadim-ERP/scripts/mcp_stdio.py"],
          "env": {
            "MCP_API_URL": "http://127.0.0.1:8000/mcp",
            "MCP_SERVICE_SECRET": "<OPENCLAW_SHARED_SECRET>",
            "MCP_JWT": "<JWT_FROM_/auth/login>"
          }
        }
      }
    }
"""
from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.request


def _post(payload: dict, url: str, headers: dict[str, str]) -> dict | None:
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(
        url, data=data, headers=headers, method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            if resp.status == 204:
                return None
            raw = resp.read().decode("utf-8", errors="replace")
            if not raw:
                return None
            return json.loads(raw)
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        return {
            "jsonrpc": "2.0",
            "id": payload.get("id"),
            "error": {
                "code": -32603,
                "message": f"HTTP {exc.code}: {detail[:300]}",
            },
        }
    except Exception as exc:
        return {
            "jsonrpc": "2.0",
            "id": payload.get("id"),
            "error": {"code": -32603, "message": str(exc)},
        }


def main() -> int:
    url = os.getenv("MCP_API_URL", "http://127.0.0.1:8000/mcp").strip()
    secret = os.getenv("MCP_SERVICE_SECRET", "").strip()
    jwt = os.getenv("MCP_JWT", "").strip()

    missing = [
        name for name, val in
        (("MCP_SERVICE_SECRET", secret), ("MCP_JWT", jwt))
        if not val
    ]
    if missing:
        print(
            f"[mcp_stdio] env wajib tidak di-set: {', '.join(missing)}",
            file=sys.stderr,
        )
        return 2

    headers = {
        "Content-Type": "application/json",
        "Accept": "application/json",
        "X-Service-Secret": secret,
        "Authorization": f"Bearer {jwt}",
    }

    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            request = json.loads(line)
        except json.JSONDecodeError as exc:
            print(
                json.dumps({
                    "jsonrpc": "2.0",
                    "id": None,
                    "error": {"code": -32700, "message": str(exc)},
                }),
                flush=True,
            )
            continue

        response = _post(request, url, headers)
        if response is not None:
            print(json.dumps(response, ensure_ascii=False), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
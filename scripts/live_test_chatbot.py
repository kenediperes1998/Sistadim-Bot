#!/usr/bin/env python3
"""Live terminal testing untuk chatbot Sistadim-ERP (dengan Claude).

Memakai WhatsAppCommandHandler.handle() langsung — entry point yang
sama dengan webhook (/whatsapp/webhook). Tidak memanggil HTTP/OpenWA.

Kredensial uji (user_admin.txt):
    username : admin123
    password : 123456
    nomor_wa : 6281584090969

Mode penggunaan:
    # One-shot.
    python -m scripts.live_test_chatbot "saya mau laporan invoice jatuh tempo kemaren"

    # One-shot dengan trace layer (claude_tool / scenario_db / nlu / rule / assistant).
    python -m scripts.live_test_chatbot --trace "saya mau laporan invoice jatuh tempo kemaren"

    # Probe Claude langsung (tanpa dispatch) — dump tool_uses + text mentah.
    python -m scripts.live_test_chatbot --probe "saya mau laporan invoice jatuh tempo kemaren"

    # Interactive REPL.
    python -m scripts.live_test_chatbot

    # Demo / batch.
    python -m scripts.live_test_chatbot --demo
    python -m scripts.live_test_chatbot --batch skenario.txt

Perintah REPL: /help · /quit · /reset · /login wa · /login pw · /whoami · /cancel
"""
from __future__ import annotations

import argparse
import sys
from functools import wraps
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Callable

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.auth.runtime import (                                    # noqa: E402
    access_manager,
    auth_service,
    session_manager,
)
from src.services.user_service import UserService                 # noqa: E402
from src.whatsapp.command_handler import WhatsAppCommandHandler   # noqa: E402


DEFAULT_USERNAME = "admin123"
DEFAULT_PASSWORD = "123456"
DEFAULT_WA = "6281584090969"


# ======================================================================
# Pre-flight: konfirmasi Claude benar-benar aktif (bukan fallback silent).
# ======================================================================
def _preflight_claude() -> dict[str, Any]:
    try:
        from src.config.settings import settings
        key = str(getattr(settings, "claude_api_key", "") or "").strip()
        return {
            "key_set": bool(key),
            "key_prefix": (key[:7] + "…") if key else "",
            "model": str(getattr(settings, "claude_model", "?")),
            "timeout": getattr(settings, "claude_timeout", "?"),
            "max_tokens": getattr(settings, "claude_max_tokens", "?"),
            "primary_nlu": bool(
                getattr(settings, "claude_primary_nlu_enabled", True),
            ),
            "assistant": bool(
                getattr(settings, "claude_assistant_enabled", True),
            ),
        }
    except Exception as exc:  # noqa: BLE001
        return {"key_set": False, "error": f"{type(exc).__name__}: {exc}"}


def _print_preflight(pre: dict[str, Any]) -> None:
    print("─" * 60)
    if pre.get("key_set"):
        print(
            f"CLAUDE        : AKTIF · key={pre['key_prefix']} · "
            f"model={pre['model']}",
        )
        print(
            f"               : timeout={pre['timeout']}s · "
            f"max_tokens={pre['max_tokens']} · "
            f"primary_nlu={pre['primary_nlu']} · "
            f"assistant={pre['assistant']}",
        )
    else:
        print(
            "CLAUDE        : TIDAK AKTIF — "
            "script akan fallback ke rule/NLU-lokal.",
        )
        if pre.get("error"):
            print(f"               : {pre['error']}")
    print("─" * 60)


# ======================================================================
# Login helper
# ======================================================================
def _login_password(username: str, password: str, sender: str):
    result = auth_service.login(username, password, sender=sender)
    return result["session"], result["user"]


def _login_wa(nomor_whatsapp: str):
    result = auth_service.login_by_whatsapp(
        nomor_whatsapp=nomor_whatsapp, sender=nomor_whatsapp,
    )
    return result["session"], result["user"]


def _revoke_current(sender: str) -> None:
    session = session_manager.get_by_sender(sender)
    if session is not None:
        session_manager.revoke(session.session_id)


# ======================================================================
# Handler
# ======================================================================
def _build_handler() -> WhatsAppCommandHandler:
    return WhatsAppCommandHandler(
        repository=None,
        user_service=UserService(),
        access_manager=access_manager,
        session_manager=session_manager,
    )


def _send(handler: WhatsAppCommandHandler, sender: str, text: str) -> dict:
    command = SimpleNamespace(
        sender=sender,
        raw_text=text,
        command=text,
        user_id=None,      # handler resolve dari session
    )
    return handler.handle(command) or {"status": "EMPTY", "message": ""}


def _format_result(result: dict) -> str:
    status = str(result.get("status") or "?")
    message = str(result.get("message") or "").strip()
    lines = [f"[{status}]"]
    if message:
        lines.append(message)
    return "\n".join(lines)

def _install_trace(handler: WhatsAppCommandHandler) -> None:
    orig_tool = handler._try_claude_tool_use
    orig_scenario = handler._dispatch_chat_scenario
    orig_nlu = handler._execute_nlu_result
    orig_rule = handler._execute_rule_intent

    def _trace_dict(name: str, fn: Callable) -> Callable:
        @wraps(fn)
        def wrapped(*args, **kwargs):
            try:
                result = fn(*args, **kwargs)
            except Exception as exc:  # noqa: BLE001
                print(
                    f"[TRACE] {name} → EXCEPTION "
                    f"{type(exc).__name__}: {exc}",
                )
                raise
            if result is None:
                tag = "→ None (fallthrough)"
            elif isinstance(result, dict):
                tag = f"→ status={result.get('status')!r}"
            else:
                tag = f"→ {type(result).__name__}"
            print(f"[TRACE] {name} {tag}")
            return result
        return wrapped

    def _trace_nlu(fn: Callable) -> Callable:
        @wraps(fn)
        def wrapped(*args, **kwargs):
            nlu_result = args[3] if len(args) > 3 else kwargs.get("result")
            layer = getattr(nlu_result, "layer", "?")
            intent = getattr(nlu_result, "intent", None)
            conf = float(getattr(nlu_result, "confidence", 0) or 0)
            print(
                f"[TRACE] nlu_result pre-check: layer={layer} "
                f"intent={intent!r} conf={conf:.2f}",
            )
            return fn(*args, **kwargs)
        return wrapped

    handler._try_claude_tool_use = _trace_dict(
        "claude_tool_use", orig_tool,
    )
    handler._dispatch_chat_scenario = _trace_dict(
        "scenario_db", orig_scenario,
    )
    handler._execute_nlu_result = _trace_nlu(orig_nlu)
    handler._execute_rule_intent = _trace_dict(
        "rule_intent", orig_rule,
    )


# ======================================================================
# Probe: kirim pesan langsung ke Claude, dump tool_uses + text.
# Tidak menyentuh handler / session — murni diagnosa API.
# ======================================================================
def _probe_claude(message: str) -> int:
    try:
        from src.ai.claude_client import ClaudeClient
        from src.ai.tools import TOOL_DEFINITIONS
    except Exception as exc:  # noqa: BLE001
        print(f"[PROBE] import gagal: {exc}", file=sys.stderr)
        return 2

    try:
        client = ClaudeClient()
    except Exception as exc:  # noqa: BLE001
        print(f"[PROBE] client gagal: {exc}", file=sys.stderr)
        return 2

    system_prompt = (
        "Anda adalah asisten AI Sistadim-ERP. Pilih satu tool bila "
        "cocok. Bila di luar domain, isi `assistant_reply` sebagai "
        "balasan teks; jangan panggil tool."
    )
    try:
        resp = client.generate_with_tools(
            message, TOOL_DEFINITIONS,
            system=system_prompt, max_tokens=1024,
        )
    except Exception as exc:  # noqa: BLE001
        print(f"[PROBE] panggilan gagal: {exc}", file=sys.stderr)
        return 2

    print("[PROBE] input    :", message)
    print("[PROBE] stop     :", resp.get("stop_reason"))
    text = resp.get("text")
    print("[PROBE] text     :", (text[:200] + "…") if text and len(text) > 200 else text)
    tool_uses = resp.get("tool_uses") or []
    print(f"[PROBE] tools    : {len(tool_uses)} tool_use")
    for tu in tool_uses:
        print(
            f"[PROBE]   name={tu.get('name')!r} "
            f"input={tu.get('input')!r}",
        )
    return 0


# ======================================================================
# REPL
# ======================================================================
_HELP = (
    "Perintah REPL:\n"
    "  /help          bantuan ini\n"
    "  /quit          keluar\n"
    "  /reset         revoke session & login ulang\n"
    "  /login wa      login ulang via nomor WhatsApp\n"
    "  /login pw      login ulang via username+password\n"
    "  /whoami        identitas session\n"
    "  /cancel        kirim 'batal' (batalkan wizard)\n"
    "\n"
    "Selain itu, ketik pesan seperti di WhatsApp."
)


def _handle_slash(
    line: str, handler: WhatsAppCommandHandler, sender: str,
    creds: dict[str, str],
) -> tuple[bool, str | None]:
    cmd = line.strip().lower()

    if cmd == "/quit":
        _revoke_current(sender)
        print("Session revoked. Bye.")
        sys.exit(0)
    if cmd == "/help":
        print(_HELP)
        return True, None
    if cmd == "/reset":
        _revoke_current(sender)
        try:
            session, _ = _login_password(
                creds["username"], creds["password"], sender,
            )
            print(f"Login ulang OK. session_id={session.session_id}")
        except Exception as exc:  # noqa: BLE001
            print(f"Login ulang GAGAL: {exc}")
        return True, None
    if cmd == "/login wa":
        _revoke_current(sender)
        try:
            session, _ = _login_wa(creds["nomor_whatsapp"])
            print(f"Login (WA) OK. session_id={session.session_id}")
        except Exception as exc:  # noqa: BLE001
            print(f"Login (WA) GAGAL: {exc}")
        return True, None
    if cmd == "/login pw":
        _revoke_current(sender)
        try:
            session, _ = _login_password(
                creds["username"], creds["password"], sender,
            )
            print(f"Login (pw) OK. session_id={session.session_id}")
        except Exception as exc:  # noqa: BLE001
            print(f"Login (pw) GAGAL: {exc}")
        return True, None
    if cmd == "/whoami":
        session = session_manager.get_by_sender(sender)
        if session is None:
            print("Tidak ada session aktif.")
        else:
            print(
                f"user_id={session.user_id}\n"
                f"username={session.username}\n"
                f"role_id={session.role_id}\n"
                f"expires_at={session.expires_at.isoformat()}",
            )
        return True, None
    if cmd == "/cancel":
        result = _send(handler, sender, "batal")
        print(_format_result(result))
        return True, None
    return False, None


def _repl(
    handler: WhatsAppCommandHandler,
    sender: str,
    creds: dict[str, str],
) -> None:
    print("=" * 60)
    print("SISTADIM-ERP · Live Terminal Test")
    print(f"sender  : {sender}")
    print(f"user    : {creds['username']}")
    print("ketik /help untuk bantuan · /quit untuk keluar")
    print("=" * 60)

    while True:
        try:
            line = input("\n> ").rstrip("\n")
        except EOFError:
            print()
            return
        if not line.strip():
            continue

        if line.startswith("/"):
            handled, _ = _handle_slash(line, handler, sender, creds)
            if handled:
                continue
            print(f"Perintah tidak dikenal: {line}. Coba /help.")
            continue

        try:
            result = _send(handler, sender, line)
        except Exception as exc:  # noqa: BLE001
            print(f"[EXCEPTION] {type(exc).__name__}: {exc}")
            continue
        print(_format_result(result))


# ======================================================================
# Batch / demo / one-shot
# ======================================================================
def _one_shot(
    handler: WhatsAppCommandHandler, sender: str, message: str,
) -> int:
    print(f">>> {message}")
    try:
        result = _send(handler, sender, message)
    except Exception as exc:  # noqa: BLE001
        print(f"[EXCEPTION] {type(exc).__name__}: {exc}")
        return 1
    print(_format_result(result))
    return 0


def _batch(
    handler: WhatsAppCommandHandler, sender: str,
    path: Path, creds: dict[str, str],
) -> int:
    if not path.is_file():
        print(f"File tidak ditemukan: {path}", file=sys.stderr)
        return 2
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("/"):
            handled, _ = _handle_slash(line, handler, sender, creds)
            if handled:
                continue
        print(f"\n>>> {line}")
        try:
            result = _send(handler, sender, line)
        except Exception as exc:  # noqa: BLE001
            print(f"[EXCEPTION] {type(exc).__name__}: {exc}")
            continue
        print(_format_result(result))
    return 0


_DEMO_SCRIPT: tuple[str, ...] = (
    "help",
    "menu",
    "1",
    "0",
    "2",
    "laporan penjualan",
    "saya mau laporan invoice jatuh tempo kemaren",
    "piutang semua agen",
    "laporan agen",
    "1",
    "logout",
)


def _demo(
    handler: WhatsAppCommandHandler, sender: str, creds: dict[str, str],
) -> None:
    for step in _DEMO_SCRIPT:
        print(f"\n>>> {step}")
        try:
            result = _send(handler, sender, step)
        except Exception as exc:  # noqa: BLE001
            print(f"[EXCEPTION] {type(exc).__name__}: {exc}")
            continue
        print(_format_result(result))
        if step == "logout":
            return


# ======================================================================
# Main
# ======================================================================
def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Live terminal test untuk chatbot Sistadim-ERP.",
    )
    parser.add_argument("message", nargs="?", default=None)
    parser.add_argument("--batch", metavar="FILE", default=None)
    parser.add_argument("--demo", action="store_true")
    parser.add_argument(
        "--trace", action="store_true",
        help="Tampilkan layer yang menangani tiap pesan "
             "(claude_tool / scenario_db / nlu / rule).",
    )
    parser.add_argument(
        "--probe", action="store_true",
        help="Panggil Claude langsung dengan pesan; "
             "dump tool_uses + text. Tidak menyentuh handler.",
    )
    parser.add_argument("--username", default=DEFAULT_USERNAME)
    parser.add_argument("--password", default=DEFAULT_PASSWORD)
    parser.add_argument("--nomor-wa", default=DEFAULT_WA)
    parser.add_argument(
        "--login", choices=["pw", "wa"], default="pw",
        help="Mode login awal (default: pw).",
    )
    args = parser.parse_args(argv if argv is not None else sys.argv[1:])

    # Pre-flight
    pre = _preflight_claude()
    _print_preflight(pre)

    # Mode probe: tidak perlu login.
    if args.probe:
        if not args.message:
            print(
                "[PROBE] butuh pesan. Contoh:\n"
                '  python -m scripts.live_test_chatbot --probe '
                '"saya mau laporan invoice jatuh tempo kemaren"',
                file=sys.stderr,
            )
            return 2
        return _probe_claude(args.message)

    if args.trace and not pre.get("key_set"):
        print(
            "[WARN] --trace aktif tetapi CLAUDE_API_KEY kosong: "
            "claude_tool_use akan skip (fallthrough), bukan error.",
        )

    creds = {
        "username": args.username,
        "password": args.password,
        "nomor_whatsapp": args.nomor_wa,
    }
    sender = creds["nomor_whatsapp"]

    # Login
    try:
        if args.login == "wa":
            session, _ = _login_wa(sender)
        else:
            session, _ = _login_password(
                creds["username"], creds["password"], sender,
            )
    except PermissionError as exc:
        print(f"[LOGIN GAGAL] {exc}", file=sys.stderr)
        return 2
    except Exception as exc:  # noqa: BLE001
        print(
            f"[LOGIN GAGAL] {type(exc).__name__}: {exc}",
            file=sys.stderr,
        )
        return 2

    print(
        f"[LOGIN OK] user_id={session.user_id} "
        f"username={session.username} role_id={session.role_id}",
    )

    handler = _build_handler()
    if args.trace:
        _install_trace(handler)

    try:
        if args.message:
            return _one_shot(handler, sender, args.message)
        if args.demo:
            _demo(handler, sender, creds)
            return 0
        if args.batch:
            return _batch(handler, sender, Path(args.batch), creds)
        _repl(handler, sender, creds)
        return 0
    finally:
        _revoke_current(sender)


if __name__ == "__main__":
    raise SystemExit(main())
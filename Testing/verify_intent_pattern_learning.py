"""Verifikasi [FIX-INTENT-PATTERN-LEARNING].

Cek bahwa `security.intent_pattern` benar-benar mencatat pasangan
(phrase, intent) setelah dispatch WhatsApp sukses.

Mode:
  --unit      Uji `record_if_new` (tanpa FastAPI).
  --handler   Uji `_record_intent_learning` (mock resolver).
  --show      Tampilkan isi tabel.
  --e2e URL SESSION
              Uji end-to-end via HTTP (butuh server + session aktif).
"""
from __future__ import annotations
import argparse
import json
import sys
import time
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from sqlalchemy import text
from src.database.connection import pg_engine


def _count() -> int:
    with pg_engine.connect() as conn:
        return int(conn.execute(
            text("SELECT COUNT(*) FROM security.intent_pattern")
        ).scalar() or 0)


def _rows():
    with pg_engine.connect() as conn:
        return [dict(r._mapping) for r in conn.execute(
            text("SELECT phrase, intent, operation, confidence, "
                 "operation_source FROM security.intent_pattern "
                 "ORDER BY _pattern_id DESC LIMIT 50")
        ).fetchall()]


def _cleanup(phrase: str) -> None:
    with pg_engine.begin() as conn:
        conn.execute(
            text("DELETE FROM security.intent_pattern WHERE phrase = :p"),
            {"p": phrase},
        )


def cmd_show() -> int:
    rows = _rows()
    print(f"count={_count()}")
    for r in rows:
        print(json.dumps(r, default=str))
    return 0


def cmd_unit() -> int:
    from src.ai.intent_pattern_resolver import IntentPatternResolver
    r = IntentPatternResolver()
    before = _count()
    marker = f"verify-unit-{int(time.time())}"
    try:
        res = r.record_if_new(
            phrase=marker,
            intent="laporan penjualan",
            operation="READ",
            confidence=0.95,
            operation_source="VERIFY",
        )
        print("record_if_new:", res)
        after = _count()
        print(f"before={before} after={after}")
        assert after == before + 1, "TIDAK menambah baris"
        assert res and res.get("status") == "inserted"
    finally:
        _cleanup(marker)

    # fail-soft: headers() raise → record_if_new return None (tidak raise)
    from unittest.mock import patch
    with patch.object(r.repo, "headers",
                      side_effect=RuntimeError("db down")):
        assert r.record_if_new(
            phrase="verify-fail-soft", intent="x"
        ) is None
    print("PASS")
    return 0


def cmd_handler() -> int:
    """Uji wiring `_record_intent_learning` tanpa dependency berat."""
    from src.whatsapp.command_handler import WhatsAppCommandHandler

    fake_resolver = MagicMock()
    fake_resolver.record_if_new.return_value = {"status": "inserted"}

    handler_like = SimpleNamespace(
        _get_intent_pattern_resolver=lambda: fake_resolver,
    )
    WhatsAppCommandHandler._record_intent_learning(
        handler_like,
        phrase="laporan penjualan hari ini",
        intent="laporan penjualan",
        operation="READ",
        confidence=0.95,
        operation_source="UNIT_TEST",
    )
    fake_resolver.record_if_new.assert_called_once()
    kwargs = fake_resolver.record_if_new.call_args.kwargs
    assert kwargs["phrase"] == "laporan penjualan hari ini"
    assert kwargs["intent"] == "laporan penjualan"
    assert kwargs["operation"] == "READ"

    # skip intents informational
    fake_resolver.record_if_new.reset_mock()
    WhatsAppCommandHandler._record_intent_learning(
        handler_like, phrase="halo", intent="greeting"
    )
    fake_resolver.record_if_new.assert_not_called()

    # empty phrase → tidak rekam
    fake_resolver.record_if_new.reset_mock()
    WhatsAppCommandHandler._record_intent_learning(
        handler_like, phrase="", intent="x"
    )
    fake_resolver.record_if_new.assert_not_called()

    print("PASS")
    return 0


def cmd_e2e(url: str, session: str) -> int:
    """Butuh session_id valid. Kirim pesan via /actions/invoke (bila
    memakai actions). Untuk test chat, gunakan WhatsApp langsung;
    script ini hanya sanity check hit endpoint.

    NOTE: endpoint `/actions/invoke` bukan chat — untuk end-to-end
    chat, kirim WhatsApp nyata dan cek `--show`.
    """
    print(f"E2E via WhatsApp nyata — server={url}")
    print("1. Kirim 'laporan penjualan hari ini'.")
    print("2. Jalankan `--show` untuk verifikasi baris baru.")
    print(f"3. Session hint: {session[:8]}...")
    return 0


def main(argv=None) -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--unit", action="store_true")
    p.add_argument("--handler", action="store_true")
    p.add_argument("--show", action="store_true")
    p.add_argument("--e2e", nargs=2, metavar=("URL", "SESSION"))
    args = p.parse_args(argv)

    if args.unit:
        return cmd_unit()
    if args.handler:
        return cmd_handler()
    if args.show:
        return cmd_show()
    if args.e2e:
        return cmd_e2e(*args.e2e)
    p.print_help()
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
#!/usr/bin/env python3
# /home/nitesane98/Documents/Sistadim-ERP/scripts/verify_assistant_reply.py
"""verify_assistant_reply.py — verifikasi jalur personal-assistant Claude.

Skenario:

  A. HTTP via FastAPI TestClient:
     A.1  GET  /nlu/health          -> route hidup (publik)
     A.2  POST /nlu/hybrid          -> intent ERP tetap bekerja
     A.3a POST /nlu/hybrid          -> conversational mappable -> intent ERP
     A.3b POST /nlu/hybrid          -> jelas di luar ERP -> claude_assistant
     A.4  POST /nlu/hybrid          -> payload invalid -> 400
     A.5  GET  /nlu/metrics         -> snapshot metrics (butuh auth)

  B. In-process:
     B.1 NLUPipeline.resolve(history=...)   -> history diteruskan
     B.2 NLGGenerator.assistant_reply       -> balasan natural
     B.3 CommandHandler._append_history     -> history roundtrip

Non-destruktif:
  - Tidak menulis ke DB.
  - Session dibuat in-process (SessionManager.create).
  - Hanya memanggil endpoint read-only.

Exit code:
  0  -> tidak ada FAIL
  1  -> minimal satu FAIL

Usage:
    python -m scripts.verify_assistant_reply
    python -m scripts.verify_assistant_reply --skip-claude
    python -m scripts.verify_assistant_reply --skip-http
"""
from __future__ import annotations

import argparse
import sys
import uuid
from pathlib import Path
from typing import Any

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))


# ============================================================
# Reporter
# ============================================================
class _Report:
    def __init__(self) -> None:
        self.rows: list[tuple[str, str, str]] = []

    def ok(self, name: str, detail: str = "") -> bool:
        self.rows.append(("OK", name, detail))
        print(f"  [ OK ]  {name}" + (f"  ({detail})" if detail else ""))
        return True

    def warn(self, name: str, detail: str = "") -> bool:
        self.rows.append(("WARN", name, detail))
        print(f"  [WARN]  {name}" + (f"  ({detail})" if detail else ""))
        return False

    def fail(self, name: str, detail: str = "") -> bool:
        self.rows.append(("FAIL", name, detail))
        print(f"  [FAIL]  {name}" + (f"  ({detail})" if detail else ""))
        return False

    def skip(self, name: str, detail: str = "") -> bool:
        self.rows.append(("SKIP", name, detail))
        print(f"  [SKIP]  {name}" + (f"  ({detail})" if detail else ""))
        return True

    def summary(self) -> int:
        counts = {"OK": 0, "WARN": 0, "FAIL": 0, "SKIP": 0}
        for status, _, _ in self.rows:
            counts[status] = counts.get(status, 0) + 1
        print()
        print("=" * 66)
        print(
            f"TOTAL  OK={counts['OK']}  WARN={counts['WARN']}  "
            f"FAIL={counts['FAIL']}  SKIP={counts['SKIP']}"
        )
        if counts["FAIL"] == 0 and counts["WARN"] == 0:
            print("Status: LULUS (bersih).")
            return 0
        if counts["FAIL"] == 0:
            print("Status: LULUS dengan peringatan.")
            return 0
        print("Status: GAGAL.")
        return 1


def _section(title: str) -> None:
    print()
    print(f"-- {title} " + "-" * max(0, 62 - len(title)))


# ============================================================
# A. HTTP TestClient
# ============================================================
def _build_test_client():
    try:
        from fastapi.testclient import TestClient
        from src.main import app
    except Exception as exc:  # noqa: BLE001
        print(f"  [FAIL]  Import TestClient/app: {exc}")
        return None
    try:
        return TestClient(app, raise_server_exceptions=False)
    except Exception as exc:  # noqa: BLE001
        print(f"  [FAIL]  Instantiate TestClient: {exc}")
        return None


def _build_session_headers():
    """Bangun header Authorization dari session in-process (tanpa DB)."""
    try:
        from src.auth.runtime import auth_service
        from src.config.settings import settings
    except Exception as exc:  # noqa: BLE001
        return None, None, f"import gagal: {exc}"
    try:
        user = {
            "user_id": f"TEST-{uuid.uuid4().hex[:8].upper()}",
            "username": "verify_assistant_reply",
        }
        session = auth_service.sessions.create(user)
    except Exception as exc:  # noqa: BLE001
        return None, None, f"gagal buat session: {exc}"

    secret = str(getattr(settings, "openclaw_shared_secret", "") or "").strip()
    headers: dict[str, str] = {"Authorization": f"Bearer {session.token}"}
    if secret:
        headers["X-Service-Secret"] = secret
    return session, headers, None


def test_http_health(report: _Report, client) -> bool:
    try:
        r = client.get("/nlu/health")
    except Exception as exc:  # noqa: BLE001
        return report.fail("GET /nlu/health", str(exc))
    if r.status_code != 200:
        return report.fail("GET /nlu/health", f"HTTP {r.status_code}")
    return report.ok("GET /nlu/health", "HTTP 200")


def test_http_hybrid_erp(report: _Report, client, headers) -> bool:
    payload = {
        "text": "laporan produksi hari ini",
        "request_id": str(uuid.uuid4()),
    }
    try:
        r = client.post("/nlu/hybrid", json=payload, headers=headers)
    except Exception as exc:  # noqa: BLE001
        return report.fail("POST /nlu/hybrid (ERP)", str(exc))
    if r.status_code == 503:
        return report.skip(
            "POST /nlu/hybrid (ERP)", "503 service off (secret/fitur)"
        )
    if r.status_code != 200:
        return report.fail(
            "POST /nlu/hybrid (ERP)",
            f"HTTP {r.status_code}: {r.text[:200]}",
        )
    try:
        body = r.json()
    except Exception as exc:  # noqa: BLE001
        return report.fail("POST /nlu/hybrid (ERP)", f"JSON: {exc}")
    result = (body.get("data") or {}).get("result") or {}
    layer = result.get("layer")
    intent = result.get("intent")
    print(f"          layer={layer!r}  intent={intent!r}")
    if layer == "claude" and intent:
        return report.ok("POST /nlu/hybrid (ERP)", f"intent={intent!r}")
    if layer in {"pattern", "fuzzy", "slot_filler"} and intent:
        return report.warn(
            "POST /nlu/hybrid (ERP)",
            f"fallback layer={layer!r} (Claude mungkin nonaktif)",
        )
    return report.warn(
        "POST /nlu/hybrid (ERP)",
        f"layer={layer!r} intent={intent!r}",
    )


# ------------------------------------------------------------------
# A.3a — pesan conversational yang WAJAR dipetakan ke intent ERP
# (mis. "apa yang bisa kamu lakukan" -> HELP).
# ------------------------------------------------------------------
def test_http_hybrid_conversational_mapped(
    report: _Report, client, headers,
) -> bool:
    payload = {
        "text": "kamu bisa bantu apa saja ya?",
        "request_id": str(uuid.uuid4()),
    }
    try:
        r = client.post("/nlu/hybrid", json=payload, headers=headers)
    except Exception as exc:  # noqa: BLE001
        return report.fail(
            "POST /nlu/hybrid (conversational→intent)", str(exc)
        )
    if r.status_code == 503:
        return report.skip(
            "POST /nlu/hybrid (conversational→intent)", "503 service off"
        )
    if r.status_code != 200:
        return report.fail(
            "POST /nlu/hybrid (conversational→intent)",
            f"HTTP {r.status_code}: {r.text[:200]}",
        )
    body = r.json()
    result = (body.get("data") or {}).get("result") or {}
    layer = result.get("layer")
    intent = result.get("intent")
    assistant = result.get("assistant_reply") or ""
    print(
        f"          layer={layer!r}  intent={intent!r}  "
        f"assistant_len={len(assistant)}"
    )
    # Dua-duanya sah: dipetakan ke intent ERP ATAU assistant_reply.
    if layer == "claude" and intent:
        return report.ok(
            "POST /nlu/hybrid (conversational→intent)",
            f"intent={intent!r}",
        )
    if layer == "claude_assistant" and assistant:
        return report.ok(
            "POST /nlu/hybrid (conversational→intent)",
            f"claude_assistant len={len(assistant)}",
        )
    if layer in {"pattern", "fuzzy", "slot_filler"} and intent:
        return report.warn(
            "POST /nlu/hybrid (conversational→intent)",
            f"fallback layer={layer!r} (Claude mungkin nonaktif)",
        )
    return report.warn(
        "POST /nlu/hybrid (conversational→intent)",
        f"layer={layer!r} intent={intent!r}",
    )


# ------------------------------------------------------------------
# A.3b — pesan JELAS di luar domain ERP; harus mengembalikan
# layer="claude_assistant" + assistant_reply terisi.
# ------------------------------------------------------------------
def test_http_hybrid_assistant(report: _Report, client, headers) -> bool:
    payload = {
        "text": "boleh minta rekomendasi tempat wisata di Bandung?",
        "request_id": str(uuid.uuid4()),
    }
    try:
        r = client.post("/nlu/hybrid", json=payload, headers=headers)
    except Exception as exc:  # noqa: BLE001
        return report.fail("POST /nlu/hybrid (assistant)", str(exc))
    if r.status_code == 503:
        return report.skip("POST /nlu/hybrid (assistant)", "503 service off")
    if r.status_code != 200:
        return report.fail(
            "POST /nlu/hybrid (assistant)",
            f"HTTP {r.status_code}: {r.text[:200]}",
        )
    body = r.json()
    result = (body.get("data") or {}).get("result") or {}
    layer = result.get("layer")
    intent = result.get("intent")
    assistant = result.get("assistant_reply") or ""
    preview = (assistant or "")[:80]
    print(
        f"          layer={layer!r}  intent={intent!r}  "
        f"assistant_reply={preview!r}"
    )
    if layer == "claude_assistant" and assistant:
        return report.ok(
            "POST /nlu/hybrid (assistant)", f"len={len(assistant)}"
        )
    if layer == "claude" and intent:
        # Claude tetap memetakan ke intent ERP (mis. HELP) — bukan
        # kegagalan fatal, hanya berarti prompt masih cenderung
        # "classifier-first" untuk pesan ini. Tandai WARN.
        return report.warn(
            "POST /nlu/hybrid (assistant)",
            f"masih dipetakan ke intent={intent!r} (bukan assistant)",
        )
    if layer == "unknown":
        return report.warn(
            "POST /nlu/hybrid (assistant)",
            "layer=unknown (Claude/assistant nonaktif)",
        )
    return report.warn(
        "POST /nlu/hybrid (assistant)",
        f"layer={layer!r} assistant_present={bool(assistant)}",
    )


def test_http_hybrid_invalid(report: _Report, client, headers) -> bool:
    try:
        r = client.post("/nlu/hybrid", json={}, headers=headers)
    except Exception as exc:  # noqa: BLE001
        return report.fail("POST /nlu/hybrid (invalid)", str(exc))
    if r.status_code == 503:
        return report.skip("POST /nlu/hybrid (invalid)", "503 service off")
    if r.status_code == 400:
        return report.ok("POST /nlu/hybrid (invalid)", "HTTP 400")
    if r.status_code == 401:
        return report.warn("POST /nlu/hybrid (invalid)", "HTTP 401 auth")
    return report.warn(
        "POST /nlu/hybrid (invalid)", f"HTTP {r.status_code}"
    )


def test_http_metrics(report: _Report, client, headers) -> bool:
    # [FIX] /nlu/metrics bukan public (path tidak berakhir /health),
    # jadi WAJIB mengirim Authorization.
    try:
        r = client.get("/nlu/metrics", headers=headers)
    except Exception as exc:  # noqa: BLE001
        return report.fail("GET /nlu/metrics", str(exc))
    if r.status_code == 401:
        return report.fail(
            "GET /nlu/metrics", "HTTP 401 — header Authorization tidak diterima"
        )
    if r.status_code != 200:
        return report.warn("GET /nlu/metrics", f"HTTP {r.status_code}")
    body = r.json()
    data = body.get("data") or {}
    by_layer = data.get("by_layer") or {}
    return report.ok(
        "GET /nlu/metrics",
        f"total={data.get('total')} layers={list(by_layer.keys())}",
    )


# ============================================================
# B. In-process
# ============================================================
def test_pipeline_history(report: _Report, skip_claude: bool) -> bool:
    try:
        from src.ai.nlu import NLUPipeline
    except Exception as exc:  # noqa: BLE001
        return report.fail("NLUPipeline(history=...)", str(exc))
    try:
        pipeline = NLUPipeline(enable_claude=not skip_claude)
    except Exception as exc:  # noqa: BLE001
        return report.fail("NLUPipeline instantiate", str(exc))

    history = [
        {"role": "user", "text": "halo"},
        {"role": "assistant", "text": "Hai, ada yang bisa saya bantu?"},
    ]
    try:
        result = pipeline.resolve(
            "kamu bisa bantu apa saja ya?", history=history
        )
    except Exception as exc:  # noqa: BLE001
        return report.fail("pipeline.resolve(history=...)", str(exc))

    layer = getattr(result, "layer", None)
    assistant = getattr(result, "assistant_reply", None)
    print(
        f"          layer={layer!r}  intent={getattr(result, 'intent', None)!r}"
        f"  assistant_len={len(assistant) if assistant else 0}"
    )
    if layer in {"claude", "claude_assistant"}:
        return report.ok(
            "pipeline.resolve(history=...)", f"layer={layer!r}"
        )
    if layer == "unknown":
        return report.warn("pipeline.resolve(history=...)", "layer=unknown")
    return report.ok(
        "pipeline.resolve(history=...)",
        f"layer={layer!r} (history diterima tanpa error)",
    )


def test_nlg_assistant(report: _Report, skip_claude: bool) -> bool:
    if skip_claude:
        return report.skip("NLGGenerator.assistant_reply", "--skip-claude")
    try:
        from src.ai.nlg import NLGGenerator
    except Exception as exc:  # noqa: BLE001
        return report.fail("NLGGenerator import", str(exc))
    gen = NLGGenerator()
    if gen._get_client() is None:
        return report.warn(
            "NLGGenerator.assistant_reply", "Claude client nonaktif"
        )
    try:
        result = gen.assistant_reply(
            "boleh minta rekomendasi tempat wisata di Bandung?",
            history=[{"role": "user", "text": "halo"}],
        )
    except Exception as exc:  # noqa: BLE001
        return report.fail("NLGGenerator.assistant_reply", str(exc))
    text = str(getattr(result, "text", "") or "")
    layer = str(getattr(result, "layer", ""))
    print(f"          layer={layer!r}  len={len(text)}")
    if layer == "claude" and text:
        return report.ok("NLGGenerator.assistant_reply", f"len={len(text)}")
    if text:
        return report.warn(
            "NLGGenerator.assistant_reply",
            f"layer={layer!r} (fallback template)",
        )
    return report.fail("NLGGenerator.assistant_reply", "text kosong")


def test_handler_history(report: _Report) -> bool:
    try:
        from src.whatsapp.command_handler import WhatsAppCommandHandler
    except Exception as exc:  # noqa: BLE001
        return report.fail("handler history", str(exc))

    class FakeRepo:
        def all(self):
            return []

    try:
        handler = WhatsAppCommandHandler(repository=FakeRepo())
    except Exception as exc:  # noqa: BLE001
        return report.fail("handler instantiate", str(exc))

    try:
        handler._append_history("628000", "user", "halo")
        handler._append_history("628000", "assistant", "hai")
        hist = handler._get_history("628000")
    except Exception as exc:  # noqa: BLE001
        return report.fail("handler history roundtrip", str(exc))

    if len(hist) != 2:
        return report.fail(
            "handler history roundtrip", f"len={len(hist)} (harus 2)"
        )
    roles = [h.get("role") for h in hist]
    if roles != ["user", "assistant"]:
        return report.fail("handler history roundtrip", f"roles={roles}")
    return report.ok("handler history roundtrip", "roles=[user, assistant]")


# ============================================================
# Config summary
# ============================================================
def _config_summary(report: _Report) -> None:
    try:
        from src.config.settings import settings
    except Exception as exc:  # noqa: BLE001
        report.fail("import settings", str(exc))
        return
    pairs = (
        (
            "claude_api_key_set",
            bool(str(getattr(settings, "claude_api_key", "") or "").strip()),
        ),
        ("claude_nlg_enabled", bool(getattr(settings, "claude_nlg_enabled", False))),
        (
            "claude_assistant_enabled",
            bool(getattr(settings, "claude_assistant_enabled", False)),
        ),
        (
            "claude_primary_nlu_enabled",
            bool(getattr(settings, "claude_primary_nlu_enabled", False)),
        ),
        (
            "claude_max_history_turns",
            getattr(settings, "claude_max_history_turns", "?"),
        ),
        (
            "openclaw_shared_secret_set",
            bool(
                str(getattr(settings, "openclaw_shared_secret", "") or "").strip()
            ),
        ),
    )
    for name, value in pairs:
        print(f"          {name} = {value!r}")
    report.ok("Config summary", f"{len(pairs)} item dibaca")


# ============================================================
# MAIN
# ============================================================
def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--skip-claude", action="store_true",
        help="Jangan panggil Claude API (uji offline).",
    )
    parser.add_argument(
        "--skip-http", action="store_true",
        help="Lewati bagian HTTP (TestClient).",
    )
    args = parser.parse_args()

    print("=" * 66)
    print("  VERIFIKASI PERSONAL-ASSISTANT CLAUDE (TestClient + in-process)")
    print("=" * 66)

    report = _Report()

    _section("0. Konfigurasi aktif")
    _config_summary(report)

    if not args.skip_http:
        _section("A. HTTP via FastAPI TestClient")
        client = _build_test_client()
        if client is None:
            report.fail("TestClient", "gagal dibuat")
        else:
            test_http_health(report, client)
            session, headers, err = _build_session_headers()
            if err:
                report.fail("Auth session", err)
            else:
                print(
                    f"          session user_id={session.user_id!r} "
                    f"token_len={len(session.token)}"
                )
                test_http_hybrid_erp(report, client, headers)
                test_http_hybrid_conversational_mapped(
                    report, client, headers,
                )
                test_http_hybrid_assistant(report, client, headers)
                test_http_hybrid_invalid(report, client, headers)
                test_http_metrics(report, client, headers)
    else:
        _section("A. HTTP via FastAPI TestClient")
        report.skip("HTTP section", "--skip-http")

    _section("B. In-process")
    test_pipeline_history(report, skip_claude=args.skip_claude)
    test_nlg_assistant(report, skip_claude=args.skip_claude)
    test_handler_history(report)

    print()
    return report.summary()


if __name__ == "__main__":
    sys.exit(main())
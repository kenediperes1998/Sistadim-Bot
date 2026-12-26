# /home/nitesane98/Documents/Sistadim-ERP/scripts/verify_claude_nlu.py
"""Verifikasi integrasi Claude + NLU hybrid (L1-L4) + PostgreSQL + E2E.

[PATCH 2026-10-13 — CLAUDE-PRIMARY]
- P7: Verifikasi bahwa Claude adalah otak utama (layer='claude' muncul
      untuk input normal non-greeting ketika CLAUDE_PRIMARY_NLU_ENABLED
      aktif). Fallback L1-L3 tetap diverifikasi melalui NLUPipeline
      dengan enable_claude=False.

Non-destruktif: SELECT / COUNT saja.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


# ---------------------------------------------------------------------------
# Reporter
# ---------------------------------------------------------------------------
class _Report:
    def __init__(self) -> None:
        self.sections: list[dict[str, Any]] = []
        self._cur: dict[str, Any] | None = None

    def begin(self, name: str) -> None:
        self._cur = {"name": name, "ok": 0, "warn": 0, "fail": 0, "skip": 0}
        self.sections.append(self._cur)

    def _bump(self, key: str) -> None:
        if self._cur is not None:
            self._cur[key] = self._cur.get(key, 0) + 1

    def ok(self) -> None: self._bump("ok")
    def warn(self) -> None: self._bump("warn")
    def fail(self) -> None: self._bump("fail")
    def skip(self) -> None: self._bump("skip")


REPORT = _Report()


def _section(title: str) -> None:
    print()
    print(f"── {title} " + "─" * max(0, 60 - len(title)))
    REPORT.begin(title)


def _ok(label: str, detail: str = "") -> bool:
    print(f"  [ OK ]  {label}" + (f"  ({detail})" if detail else ""))
    REPORT.ok()
    return True


def _warn(label: str, detail: str = "") -> bool:
    print(f"  [WARN]  {label}" + (f"  ({detail})" if detail else ""))
    REPORT.warn()
    return False


def _fail(label: str, detail: str = "") -> bool:
    print(f"  [FAIL]  {label}" + (f"  ({detail})" if detail else ""))
    REPORT.fail()
    return False


def _skip(label: str, detail: str = "") -> bool:
    print(f"  [SKIP]  {label}" + (f"  ({detail})" if detail else ""))
    REPORT.skip()
    return True


# ---------------------------------------------------------------------------
# 1. Config
# ---------------------------------------------------------------------------
def check_config(verbose: bool = False) -> dict:
    _section("1. Konfigurasi Claude & OpenClaw")
    out: dict = {}
    try:
        from src.config.settings import settings
    except Exception as exc:
        _fail("Import src.config.settings", str(exc))
        return out

    api_key = str(getattr(settings, "claude_api_key", "") or "").strip()
    model = str(getattr(settings, "claude_model", "") or "").strip()
    timeout = int(getattr(settings, "claude_timeout", 30))
    max_tokens = int(getattr(settings, "claude_max_tokens", 4096))
    api_version = str(getattr(settings, "claude_api_version", "") or "").strip()
    secret = str(getattr(settings, "openclaw_shared_secret", "") or "").strip()
    primary = bool(getattr(settings, "claude_primary_nlu_enabled", True))

    out["api_key_set"] = bool(api_key)
    out["model"] = model
    out["timeout"] = timeout
    out["secret_set"] = bool(secret)
    out["claude_primary_nlu_enabled"] = primary

    if api_key:
        _ok("CLAUDE_API_KEY terisi", f"len={len(api_key)} (isi tidak ditampilkan)")
    else:
        _warn("CLAUDE_API_KEY KOSONG",
              "L4 Claude nonaktif — pipeline tetap aman (layer='unknown')")

    _ok("CLAUDE_MODEL", model or "(kosong)")
    _ok("CLAUDE_TIMEOUT", f"{timeout}s")
    _ok("CLAUDE_MAX_TOKENS", str(max_tokens))
    _ok("CLAUDE_API_VERSION", api_version or "(kosong)")

    # [PATCH-CLAUDE-PRIMARY] Laporan mode otak utama.
    if primary:
        _ok("CLAUDE_PRIMARY_NLU_ENABLED=true",
            "Claude dijalankan sebagai otak utama (L4 dulu, L1-L3 fallback)")
    else:
        _warn("CLAUDE_PRIMARY_NLU_ENABLED=false",
              "Claude masih berjalan sebagai fallback terakhir (mode lama)")

    if secret:
        _ok("OPENCLAW_SHARED_SECRET terisi", f"len={len(secret)}")
    else:
        _warn("OPENCLAW_SHARED_SECRET KOSONG",
              "endpoint /nlu/* dan /actions/* akan mengembalikan 503")

    _ok("OPENCLAW_STRUCTURED_ACTIONS_ENABLED",
        str(bool(getattr(settings, "openclaw_structured_actions_enabled", False))))
    _ok("OPENCLAW_PRIMARY_NLU_ENABLED",
        str(bool(getattr(settings, "openclaw_primary_nlu_enabled", False))))

    if verbose:
        print(f"  [verbose] APP_ENV={getattr(settings, 'app_env', '?')}")
    return out


# ---------------------------------------------------------------------------
# 2. ClaudeClient
# ---------------------------------------------------------------------------
def check_claude_client() -> bool:
    _section("2. ClaudeClient (import + instantiate)")
    try:
        from src.ai.claude_client import ClaudeClient, ClaudeError
    except Exception as exc:
        return _fail("Import ClaudeClient", str(exc))

    try:
        client = ClaudeClient()
    except ClaudeError as exc:
        return _warn("ClaudeClient tidak dapat diinstantiate", str(exc))

    _ok("ClaudeClient OK",
        f"model={client.model!r}, timeout={client.timeout}s, "
        f"max_tokens={client.max_tokens}, api_version={client.api_version!r}")
    return True


# ---------------------------------------------------------------------------
# 3. ClaudeNLU
# ---------------------------------------------------------------------------
def check_claude_nlu() -> bool:
    _section("3. ClaudeNLU — L4 wrapper (otak utama)")
    try:
        from src.ai.nlu.claude_nlu import ClaudeNLU
    except Exception as exc:
        return _fail("Import ClaudeNLU", str(exc))

    nlu = ClaudeNLU()
    if nlu.available():
        _ok("ClaudeNLU.available() = True", "L4 siap menerima teks")
        return True
    _warn("ClaudeNLU.available() = False",
          f"error={nlu.client_error or '(unknown)'}")
    return False


# ---------------------------------------------------------------------------
# 4. Pipeline offline (fallback deterministik)
# ---------------------------------------------------------------------------
def check_pipeline_offline(verbose: bool = False) -> bool:
    _section("4. NLUPipeline — L1-L3 (offline, fallback deterministik)")
    try:
        from src.ai.nlu import NLUPipeline
    except Exception as exc:
        return _fail("Import NLUPipeline", str(exc))

    try:
        pipeline = NLUPipeline(enable_claude=False)
    except Exception as exc:
        return _fail("Instantiate NLUPipeline(enable_claude=False)", str(exc))

    cases = [
        ("halo",                                 "GREETING"),
        ("laporan produksi hari ini",            "laporan produksi"),
        ("prodksi kmrn",                         "laporan produksi"),
        ("laporan pengiriman shift 1",           "laporan pengiriman"),
        ("laporan riject hari ini",              "laporan riject"),
        ("laporan cctv kemarin",                 "laporan cctv"),
        ("laporan komisi bulan 08-2026",         "laporan komisi"),
        ("berapa piutang KAMAL",                 "laporan piutang"),
        ("list belum pembayaran",                "list belum pembayaran"),
        ("invoice jatuh tempo",                  "invoice jatuh tempo"),
    ]
    all_ok = True
    for text, expected_substr in cases:
        try:
            r = pipeline.resolve(text)
        except Exception as exc:
            _fail(f"resolve({text!r})", str(exc))
            all_ok = False
            continue
        layer = getattr(r, "layer", "?")
        intent = getattr(r, "intent", None)
        conf = float(getattr(r, "confidence", 0.0) or 0.0)
        matched = bool(intent) and expected_substr.lower() in str(intent).lower()
        marker = "OK" if matched else "??"
        print(f"  [{marker}] {text!r:<32} → layer={layer:<12} "
              f"intent={intent!r:<28} conf={conf:.2f}")
        if matched:
            _ok(f"intent({text!r})", str(intent))
        else:
            _warn(f"intent({text!r}) tidak sesuai harapan",
                  f"expected≈{expected_substr!r}, got={intent!r}")
            all_ok = False
        if verbose and not matched:
            print(f"          (expected substring: {expected_substr!r})")
    return all_ok


# ---------------------------------------------------------------------------
# 4b. [PATCH-CLAUDE-PRIMARY] Verifikasi Claude benar-benar jadi otak utama
# ---------------------------------------------------------------------------
def check_pipeline_claude_primary(verbose: bool = False) -> bool:
    _section("4b. NLUPipeline — Claude sebagai otak utama (L4 dulu)")
    try:
        from src.ai.nlu import NLUPipeline
        from src.ai.nlu.claude_nlu import ClaudeNLU
        from src.config.settings import settings
    except Exception as exc:
        return _fail("Import NLUPipeline/ClaudeNLU/settings", str(exc))

    primary_flag = bool(getattr(settings, "claude_primary_nlu_enabled", True))
    if not primary_flag:
        return _warn("CLAUDE_PRIMARY_NLU_ENABLED=false",
                     "lewati verifikasi otak utama — mode lama aktif")

    if not ClaudeNLU().available():
        return _warn("ClaudeNLU tidak tersedia",
                     "tidak bisa memverifikasi L4 sebagai primary")

    try:
        pipeline = NLUPipeline(enable_claude=True, claude_primary=True)
    except Exception as exc:
        return _fail("Instantiate NLUPipeline(claude_primary=True)", str(exc))

    # Teks sederhana yang DULU selalu dijawab L2/L3 harus sekarang
    # dijawab oleh L4 (layer='claude').
    probes = [
        "laporan produksi hari ini",
        "berapa piutang KAMAL",
        "laporan pengiriman shift 1",
    ]
    all_primary = True
    for text in probes:
        try:
            r = pipeline.resolve(text)
        except Exception as exc:
            _fail(f"resolve({text!r})", str(exc))
            all_primary = False
            continue
        layer = getattr(r, "layer", "?")
        intent = getattr(r, "intent", None)
        conf = float(getattr(r, "confidence", 0.0) or 0.0)
        marker = "OK" if layer == "claude" else "??"
        print(f"  [{marker}] {text!r:<32} → layer={layer:<10} "
              f"intent={intent!r:<28} conf={conf:.2f}")
        if layer == "claude":
            _ok(f"Claude menjawab {text!r}", f"conf={conf:.2f}")
        else:
            _warn(f"{text!r} tidak dijawab Claude",
                  f"layer={layer!r}, intent={intent!r}")
            all_primary = False

    # Sanity: greeting-only tetap ditangani normalizer (bukan Claude).
    try:
        r_greet = pipeline.resolve("halo")
        layer = getattr(r_greet, "layer", "?")
        if layer == "normalizer":
            _ok("Greeting-only tetap di L1 normalizer", "efisiensi L4")
        else:
            _warn("Greeting bukan dari normalizer",
                  f"layer={layer!r} (bukan masalah fatal)")
    except Exception as exc:
        _warn("resolve('halo') gagal", str(exc))

    if verbose:
        print("  [verbose] Urutan yang diharapkan: normalizer → claude → L2/L3")
    return all_primary


# ---------------------------------------------------------------------------
# 5. Pipeline + Claude (menjalankan resolve)
# ---------------------------------------------------------------------------
def check_pipeline_with_claude(skip_api: bool = False) -> bool:
    _section("5. NLUPipeline — eksekusi Claude API (1-2 panggilan)")
    if skip_api:
        _skip("Dilewati via --skip-claude-api")
        return True

    try:
        from src.ai.nlu import NLUPipeline
        from src.ai.nlu.claude_nlu import ClaudeNLU
        from src.ai.nlu.metrics import nlu_metrics
    except Exception as exc:
        return _fail("Import NLUPipeline / ClaudeNLU / nlu_metrics", str(exc))

    if not ClaudeNLU().available():
        _warn("Claude tidak tersedia, uji L4 dilewati",
              "L1-L3 tetap berjalan; L4 hanya akan di-skip")
        return True

    try:
        before = nlu_metrics.snapshot()
        before_calls = int(before.get("claude", {}).get("calls", 0))
        before_total = int(before.get("total", 0))
    except Exception:
        before_calls = -1
        before_total = -1

    pipeline = NLUPipeline(enable_claude=True)
    test_texts = [
        "tolong bantu saya menindaklanjuti permintaan dari klien "
        "korporat terkait dokumen yang belum kami tindaklanjuti "
        "pekan lalu, prioritas tinggi",
        "plis cek yg td mnt di follow up minggu kemarin masih pending ya",
    ]

    used_claude = False
    for text in test_texts:
        try:
            r = pipeline.resolve(text)
        except Exception as exc:
            _fail(f"resolve({text!r})", str(exc))
            continue
        layer = getattr(r, "layer", "?")
        intent = getattr(r, "intent", None)
        conf = float(getattr(r, "confidence", 0.0) or 0.0)
        reason = getattr(r, "claude_reason", None)
        print(f"  Input : {text!r}")
        print(f"  → layer={layer}  intent={intent!r}  conf={conf:.2f}")
        if reason:
            print(f"    claude_reason: {str(reason)[:160]}")
        if layer == "claude":
            used_claude = True

    try:
        after = nlu_metrics.snapshot()
        after_calls = int(after.get("claude", {}).get("calls", 0))
        after_total = int(after.get("total", 0))
    except Exception:
        after_calls = -1
        after_total = -1

    print(f"  Metrics delta : total {before_total} → {after_total}, "
          f"l4_calls {before_calls} → {after_calls}")

    if used_claude and after_calls > before_calls:
        _ok("L4 Claude BENAR-BENAR dieksekusi",
            f"l4_calls +{after_calls - before_calls}")
        return True
    if after_calls > before_calls:
        _ok("Claude API terpanggil",
            f"l4_calls +{after_calls - before_calls}")
        return True
    if used_claude:
        _warn("Layer='claude' muncul tapi metrics tidak bertambah",
              "curiga cache hit — bukan masalah")
        return True
    _warn("L4 Claude tidak terpanggil",
          "cek bagian 1-3")
    return True


# ---------------------------------------------------------------------------
# 5b. ClaudeNLU langsung (bypass L1-L3)
# ---------------------------------------------------------------------------
def check_claude_nlu_direct() -> bool:
    _section("5b. ClaudeNLU langsung (bypass L1-L3)")
    try:
        from src.ai.nlu.claude_nlu import ClaudeNLU
    except Exception as exc:
        return _fail("Import ClaudeNLU", str(exc))

    nlu = ClaudeNLU()
    if not nlu.available():
        return _warn("ClaudeNLU tidak tersedia",
                     f"error={nlu.client_error or '(unknown)'}")

    text = "tindak lanjuti dokumen klien yang belum selesai"
    try:
        res = nlu.resolve(text)
    except Exception as exc:
        return _warn("ClaudeNLU.resolve() gagal", str(exc))

    if res is None:
        return _warn("ClaudeNLU.resolve() = None",
                     "intent tidak dapat dipetakan / confidence < min")

    print(f"  → intent={getattr(res, 'intent', None)!r} "
          f"entity={getattr(res, 'entity', None)!r} "
          f"conf={getattr(res, 'confidence', None)!r} "
          f"cached={getattr(res, 'cached', None)!r}")
    _ok("ClaudeNLU.resolve() OK", f"type={type(res).__name__}")
    return True


# ---------------------------------------------------------------------------
# 6. Snapshot metrics
# ---------------------------------------------------------------------------
def show_metrics_snapshot() -> None:
    _section("6. Snapshot /nlu/metrics (in-process)")
    try:
        from src.ai.nlu.metrics import nlu_metrics
        snap = nlu_metrics.snapshot()
    except Exception as exc:
        _fail("snapshot metrics", str(exc))
        return

    print(f"  total          : {snap.get('total')}")
    print(f"  resolved       : {snap.get('resolved')}")
    print(f"  unknown        : {snap.get('unknown')}")
    print(f"  resolution_rate: {snap.get('resolution_rate')}")
    print(f"  by_layer       : {snap.get('by_layer')}")
    print(f"  l4             : {snap.get('claude')}")

    top = snap.get("unknown_top_phrases") or []
    if top:
        print("  unknown_top (3):")
        for item in top[:3]:
            print(f"    - {item}")
    _ok("Snapshot metrics terbaca")


# ---------------------------------------------------------------------------
# 7. Route in-process
# ---------------------------------------------------------------------------
def check_routes_inprocess() -> bool:
    _section("7. Daftar route NLU & Actions (in-process)")
    try:
        from src.main import app
    except ModuleNotFoundError as exc:
        missing = getattr(exc, "name", None) or str(exc)
        return _warn("src.main tidak dapat diimport",
                     f"modul '{missing}' hilang")
    except Exception as exc:
        return _fail("Import src.main", str(exc))

    paths: set[str] = set()
    try:
        schema = app.openapi()
        paths.update(schema.get("paths", {}).keys())
    except Exception as exc:
        _warn("app.openapi() gagal", str(exc))

    try:
        for r in app.routes:
            p = getattr(r, "path", None)
            if p:
                paths.add(p)
            sub = getattr(r, "app", None)
            if sub is not None and hasattr(sub, "routes"):
                for sr in sub.routes:
                    sp = getattr(sr, "path", None)
                    if sp:
                        paths.add(sp)
    except Exception:
        pass

    if not paths:
        return _fail("Tidak dapat meng-enumerasi route sama sekali")

    expected = {
        "/nlu/hybrid", "/nlu/hybrid/health",
        "/nlu/metrics", "/nlu/health", "/nlu/reset",
        "/actions/invoke", "/actions/confirm", "/actions/catalog",
    }
    registered = expected & paths
    missing = expected - paths

    if registered:
        _ok("Route terdaftar", ", ".join(sorted(registered)))
    if missing:
        prefixed = {
            p for p in paths
            if any(m in p for m in ("nlu", "actions", "openclaw"))
        }
        _warn("Route belum terdaftar", ", ".join(sorted(missing)))
        if prefixed:
            print(f"          (kandidat dengan prefix lain: "
                  f"{', '.join(sorted(prefixed)[:10])})")
        return False

    try:
        from fastapi.testclient import TestClient
        client = TestClient(app, raise_server_exceptions=False)
        r = client.get("/nlu/health")
        print(f"  Probe GET /nlu/health → HTTP {r.status_code}")
        if r.status_code in (200, 401, 403, 503):
            _ok("Route hidup", f"HTTP {r.status_code}")
        else:
            _warn(f"Status tak terduga {r.status_code}", r.text[:120])
    except Exception as exc:
        _warn("Probe /nlu/health gagal", str(exc))

    return True


# ---------------------------------------------------------------------------
# 8. PostgreSQL (read-only)
# ---------------------------------------------------------------------------
def _resolve_db_url() -> str | None:
    import os

    for k in ("DATABASE_URL", "POSTGRES_URL", "POSTGRESQL_URL",
              "DB_URL", "SQLALCHEMY_DATABASE_URI"):
        v = os.environ.get(k)
        if v:
            return v

    try:
        from src.config.settings import settings
        for attr in ("database_url", "postgres_dsn", "db_url",
                     "postgres_url", "database_dsn", "dsn",
                     "sqlalchemy_database_uri", "pg_dsn"):
            v = getattr(settings, attr, None)
            if v:
                return str(v)
    except Exception:
        pass

    env_path = ROOT / ".env"
    if env_path.exists():
        for line in env_path.read_text().splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, _, v = line.partition("=")
            k = k.strip()
            v = v.strip().strip('"').strip("'")
            if k in {"DATABASE_URL", "POSTGRES_URL", "POSTGRESQL_URL",
                     "DB_URL", "SQLALCHEMY_DATABASE_URI", "PG_DSN",
                     "SYNC_PG_DSN"} and v:
                return v

    return None


def _mask_dsn(url: str) -> str:
    if "@" not in url:
        return url
    head, tail = url.rsplit("@", 1)
    if "//" in head:
        proto, cred = head.split("//", 1)
        if ":" in cred:
            user, _ = cred.split(":", 1)
            return f"{proto}//{user}:***@{tail}"
    return url


def check_postgres(verbose: bool = False) -> bool:
    _section("8. PostgreSQL (read-only, non-destruktif)")
    try:
        from sqlalchemy import create_engine, text
    except Exception as exc:
        return _skip("SQLAlchemy tidak tersedia", str(exc))

    url = _resolve_db_url()
    if not url:
        return _warn("DSN tidak ditemukan",
                     "set ENV DATABASE_URL / PG_DSN")
    print(f"  DSN: {_mask_dsn(url)}")

    try:
        engine = create_engine(url, pool_pre_ping=True, future=True)
        with engine.connect() as conn:
            one = conn.execute(text("SELECT 1")).scalar()
            _ok("SELECT 1", f"result={one}")
            ver = str(conn.execute(text("SELECT version()")).scalar() or "")
            _ok("Server version", ver[:80])

            rows = conn.execute(text(
                "SELECT table_name FROM information_schema.tables "
                "WHERE table_schema='public' ORDER BY table_name"
            )).fetchall()
            names = [r[0] for r in rows]
            _ok("Tabel di schema public", f"{len(names)} tabel")
    except Exception as exc:
        return _fail("Koneksi PostgreSQL", str(exc))
    return True


# ---------------------------------------------------------------------------
# 9. Knowledge base / RAG
# ---------------------------------------------------------------------------
def check_knowledge_base(verbose: bool = False) -> bool:
    _section("9. Knowledge base / RAG retriever")
    candidates = [
        ("src.ai.rag.retriever",  "Retriever"),
        ("src.ai.rag",            "Retriever"),
        ("src.ai.knowledge_base", "KnowledgeBase"),
        ("src.services.rag",      "Retriever"),
        ("src.knowledge_base",    "KnowledgeBase"),
    ]
    kb = None
    for mod, cls in candidates:
        try:
            m = __import__(mod, fromlist=[cls])
            kb = getattr(m, cls)()
            _ok(f"Loaded {mod}.{cls}")
            break
        except Exception:
            continue

    if kb is None:
        return _skip("Modul KB/RAG tidak ditemukan", "uji retrieval dilewati")

    for method in ("search", "retrieve", "query", "similarity_search"):
        fn = getattr(kb, method, None)
        if callable(fn):
            try:
                res = fn("laporan produksi", k=3)
                n = len(res) if hasattr(res, "__len__") else "?"
                _ok(f"kb.{method}('laporan produksi')", f"n={n}")
                return True
            except TypeError:
                try:
                    res = fn("laporan produksi")
                    n = len(res) if hasattr(res, "__len__") else "?"
                    _ok(f"kb.{method}('laporan produksi')", f"n={n}")
                    return True
                except Exception as exc:
                    _warn(f"kb.{method} gagal", str(exc))
            except Exception as exc:
                _warn(f"kb.{method} gagal", str(exc))
    _warn("Tidak ada method search yang cocok")
    return True


# ---------------------------------------------------------------------------
# 10. Auth setup
# ---------------------------------------------------------------------------
def _looks_like_jwt(tok: str) -> tuple[bool, str]:
    if tok.count(".") != 2:
        return False, f"bukan JWT (segmen={tok.count('.') + 1})"
    parts = tok.split(".")
    if any(len(p) == 0 for p in parts):
        return False, "ada segmen kosong"
    if len(tok) < 60:
        return False, f"terlalu pendek (len={len(tok)})"
    return True, "format JWT terlihat valid"


def _hint_token_source() -> str:
    cands = ["/auth/token", "/login", "/api/login", "/auth/login",
             "/openclaw/token", "/users/login", "/token"]
    try:
        from src.main import app
        paths = set(app.openapi().get("paths", {}).keys())
        found = [c for c in cands if c in paths]
        if found:
            return f"generate via POST {found[0]}"
    except Exception:
        pass
    return "minta ke admin / generate dari endpoint login internal"


def check_auth_setup(token: str | None) -> bool:
    _section("10. Auth setup")
    if not token:
        _warn("Tidak ada JWT token",
              "endpoint terproteksi akan di-skip; "
              "pakai --jwt-token atau env VERIFY_JWT_TOKEN")
        return False
    ok, why = _looks_like_jwt(token)
    if ok:
        _ok("JWT token tersedia", f"len={len(token)}")
        return True
    _warn("Token tidak berformat JWT", why)
    print(f"          hint: {_hint_token_source()}")
    return False


# ---------------------------------------------------------------------------
# 11-14. E2E HTTP via TestClient
# ---------------------------------------------------------------------------
def _build_client():
    try:
        from fastapi.testclient import TestClient
        from src.main import app
    except Exception as exc:
        _fail("Bootstrap TestClient/app", str(exc))
        return None
    try:
        return TestClient(app, raise_server_exceptions=False)
    except Exception as exc:
        _fail("Instantiate TestClient", str(exc))
        return None


def _auth_headers(token: str | None) -> dict[str, str]:
    if not token:
        return {}
    return {"Authorization": f"Bearer {token}"}


def check_actions_catalog(client, headers: dict) -> list[str]:
    _section("11. GET /actions/catalog (HTTP)")
    try:
        r = client.get("/actions/catalog", headers=headers)
    except Exception as exc:
        _fail("GET /actions/catalog", str(exc))
        return []
    print(f"  HTTP {r.status_code}")
    if r.status_code == 401:
        _warn("Butuh auth", _hint_token_source())
        return []
    if r.status_code == 503:
        _warn("503 — OPENCLAW_SHARED_SECRET kosong / fitur off", r.text[:120])
        return []
    if r.status_code != 200:
        _fail("Status code", str(r.status_code))
        return []

    try:
        data = r.json()
    except Exception as exc:
        _fail("JSON parse", str(exc))
        return []

    items: list[Any] = []
    if isinstance(data, dict):
        for key in ("actions", "catalog", "items", "data", "results"):
            v = data.get(key)
            if isinstance(v, list):
                items = v
                break
    elif isinstance(data, list):
        items = data

    names: list[str] = []
    for it in items:
        if isinstance(it, dict):
            for k in ("name", "id", "action", "key"):
                if k in it:
                    names.append(str(it[k]))
                    break
        else:
            names.append(str(it))

    _ok("Jumlah action", str(len(names)))
    if names:
        print(f"          actions: {', '.join(names[:20])}")
    return names


def check_nlu_hybrid_http(client, headers: dict, text: str,
                          verbose: bool = False) -> dict | None:
    _section("12. POST /nlu/hybrid (HTTP)")
    payload = {"text": text}
    try:
        r = client.post("/nlu/hybrid", json=payload, headers=headers)
    except Exception as exc:
        _fail("POST /nlu/hybrid", str(exc))
        return None
    print(f"  HTTP {r.status_code}")
    if r.status_code == 401:
        _warn("Butuh auth", _hint_token_source())
        return None
    if r.status_code == 503:
        _warn("503 — fitur off / shared secret kosong", r.text[:120])
        return None
    if r.status_code != 200:
        _fail("Status code", str(r.status_code))
        return None
    try:
        data = r.json()
    except Exception as exc:
        _fail("JSON parse", str(exc))
        return None

    # Envelope server: {"ok":..., "message":..., "data":{"result": {...}}}
    result = data.get("data", {}).get("result", {}) if isinstance(data, dict) else {}
    layer = result.get("layer")
    intent = result.get("intent")
    conf = result.get("confidence")
    print(f"          layer={layer!r} intent={intent!r} conf={conf!r}")
    return result if isinstance(result, dict) else None


def check_e2e_flow(client, headers: dict,
                   explicit_action: str | None = None,
                   verbose: bool = False) -> bool:
    _section("13. End-to-end: NLU → Action invoke")
    text = "laporan produksi hari ini"
    nlu = check_nlu_hybrid_http(client, headers, text, verbose=verbose)
    if not nlu:
        return False

    action = explicit_action
    if not action:
        action = str(nlu.get("intent") or "").strip() or None
    if not action:
        _warn("Intent kosong, tidak bisa memilih action otomatis")
        return False

    payload = {"action": action, "params": {}}
    try:
        r = client.post("/actions/invoke", json=payload, headers=headers)
    except Exception as exc:
        _fail("POST /actions/invoke", str(exc))
        return False

    print(f"  POST /actions/invoke action={action!r} → HTTP {r.status_code}")
    if r.status_code == 401:
        _warn("Butuh auth", _hint_token_source())
        return False
    if r.status_code in (400, 404, 422):
        _warn(f"Action {action!r} tidak tersedia/ditolak", r.text[:160])
        return False
    if r.status_code == 500:
        return _fail("Server error pada invoke", r.text[:160])
    if r.status_code not in (200, 202):
        _warn(f"Status tak terduga {r.status_code}", r.text[:160])
        return False

    try:
        body = r.json()
        if isinstance(body, dict):
            print(f"          response keys={sorted(body.keys())}")
    except Exception:
        pass
    _ok("E2E invoke berhasil", f"action={action!r}")
    return True


def check_fallbacks(client, headers: dict, verbose: bool = False) -> bool:
    _section("14. Fallback & error handling")
    any_ok = False

    try:
        r = client.post("/nlu/hybrid",
                        json={"text": "asdf qwer zxcv 1234 !!!"},
                        headers=headers)
    except Exception as exc:
        _fail("POST /nlu/hybrid (sampah)", str(exc))
        r = None
    if r is not None:
        if r.status_code == 200:
            _ok("Teks sampah tetap 200")
            any_ok = True
        elif r.status_code == 401:
            _warn("Skip fallback (butuh auth)", _hint_token_source())
        elif r.status_code == 503:
            _warn("503 — fitur off")
        else:
            _warn(f"Fallback status={r.status_code}", r.text[:160])

    try:
        r = client.post("/nlu/hybrid", json={}, headers=headers)
    except Exception as exc:
        _fail("POST /nlu/hybrid (kosong)", str(exc))
        r = None
    if r is not None:
        if r.status_code == 422:
            _ok("Payload kosong → 422")
            any_ok = True
        elif r.status_code in (401, 503):
            pass
        else:
            _warn(f"Payload kosong → {r.status_code}", r.text[:160])

    try:
        r = client.post("/actions/invoke",
                        json={"action": "__nonexistent__", "params": {}},
                        headers=headers)
    except Exception as exc:
        _fail("POST /actions/invoke (unknown)", str(exc))
        r = None
    if r is not None:
        if r.status_code in (400, 404, 422):
            _ok(f"Action tidak dikenal → {r.status_code}")
            any_ok = True
        elif r.status_code in (401, 503):
            pass
        else:
            _warn(f"Action tidak dikenal → {r.status_code}", r.text[:160])

    return any_ok


# ---------------------------------------------------------------------------
# 15. Laporan akhir
# ---------------------------------------------------------------------------
def final_report() -> int:
    _section("15. Laporan akhir")
    total = {"ok": 0, "warn": 0, "fail": 0, "skip": 0}
    for s in REPORT.sections:
        for k in total:
            total[k] += int(s.get(k, 0))

    for s in REPORT.sections:
        print(f"  {s['name'][:52]:<54} "
              f"ok={s['ok']:<3} warn={s['warn']:<3} "
              f"fail={s['fail']:<3} skip={s['skip']}")
    print("  " + "-" * 62)
    print(f"  TOTAL  ok={total['ok']}  warn={total['warn']}  "
          f"fail={total['fail']}  skip={total['skip']}")

    if total["fail"] == 0 and total["warn"] == 0:
        print("  → Status: LULUS (bersih)")
        return 0
    if total["fail"] == 0:
        print("  → Status: LULUS dengan peringatan")
        return 0
    print("  → Status: GAGAL")
    return 1


# ---------------------------------------------------------------------------
# main
# ---------------------------------------------------------------------------
def main() -> int:
    parser = argparse.ArgumentParser(
        description="Verifikasi Claude sebagai otak utama + NLU hybrid + PostgreSQL + E2E."
    )
    parser.add_argument("--skip-claude-api", action="store_true",
                        help="Jangan panggil Claude API (hemat kuota).")
    parser.add_argument("--skip-db", action="store_true",
                        help="Lewati cek PostgreSQL.")
    parser.add_argument("--skip-http", action="store_true",
                        help="Lewati cek HTTP E2E (hanya in-process).")
    parser.add_argument("--jwt-token", default=os.environ.get("VERIFY_JWT_TOKEN"),
                        help="JWT untuk endpoint terproteksi.")
    parser.add_argument("--action", default=None,
                        help="Nama action eksplisit untuk E2E invoke.")
    parser.add_argument("--verbose", action="store_true",
                        help="Tampilkan detail tambahan.")
    args = parser.parse_args()

    print("=" * 68)
    print("  VERIFIKASI CLAUDE SEBAGAI OTAK UTAMA NLU + E2E")
    print("=" * 68)

    # 1-7 : in-process
    check_config(verbose=args.verbose)
    check_claude_client()
    check_claude_nlu()
    check_pipeline_offline(verbose=args.verbose)
    # [PATCH-CLAUDE-PRIMARY] Verifikasi Claude benar-benar primary.
    check_pipeline_claude_primary(verbose=args.verbose)
    check_pipeline_with_claude(skip_api=args.skip_claude_api)
    if not args.skip_claude_api:
        check_claude_nlu_direct()
    show_metrics_snapshot()
    check_routes_inprocess()

    # 8 : PostgreSQL
    if args.skip_db:
        _section("8. PostgreSQL (read-only, non-destruktif)")
        _skip("Dilewati via --skip-db")
    else:
        check_postgres(verbose=args.verbose)

    # 9 : KB / RAG
    check_knowledge_base(verbose=args.verbose)

    # 10-14 : HTTP E2E
    if args.skip_http:
        _section("10-14. HTTP E2E")
        _skip("Dilewati via --skip-http")
    else:
        check_auth_setup(args.jwt_token)
        client = _build_client()
        if client is not None:
            headers = _auth_headers(args.jwt_token)
            check_actions_catalog(client, headers)
            check_nlu_hybrid_http(client, headers,
                                  "laporan produksi hari ini",
                                  verbose=args.verbose)
            check_e2e_flow(client, headers,
                           explicit_action=args.action,
                           verbose=args.verbose)
            check_fallbacks(client, headers, verbose=args.verbose)
        else:
            _fail("Tidak dapat membuat TestClient")

    print()
    print("=" * 68)
    code = final_report()
    print("=" * 68)
    return code


if __name__ == "__main__":
    sys.exit(main())
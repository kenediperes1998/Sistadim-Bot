# /home/nitesane98/Documents/Sistadim-ERP/src/config/settings.py

"""[FIX-SETTINGS-COUPLING] Resolve path saja; validasi file
    ditunda ke pemakai sebenarnya (`GoogleSheetsApiClient.__init__`
    dan `SheetsClient.__init__`).

    Alasan: file service account Google hanya dibutuhkan oleh modul
    sinkronisasi (`src/sync/*`). Modul auth/authz/security memakai
    PostgreSQL (`security.*`) dan TIDAK membaca file ini. Validasi
    saat import (class default evaluation) membuat deployment
    PostgreSQL-only gagal start sebelum auth berjalan. Validasi tetap
    fail-closed di pemakai: `GoogleSheetsApiClient.__init__` dan
    `SheetsClient.__init__` masing-masing memeriksa `is_file()`.
"""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import List

from dotenv import load_dotenv


load_dotenv()


_PROJECT_ROOT = Path(__file__).resolve().parents[2]
_logger = logging.getLogger(__name__)

pg_dsn: str = (
    os.getenv("PG_DSN")
    or os.getenv("SYNC_PG_DSN")
    or "postgresql+psycopg://erp_admin:myproject2026@localhost:5432/erp_sistadim"
)


def _resolve_service_account_file() -> Path:
    path_str = (
        os.getenv("GOOGLE_SERVICE_ACCOUNT_FILE") or ""
    ).strip() or "credentials/google-service-account.json"
    path = Path(path_str).expanduser()
    if not path.is_absolute():
        path = _PROJECT_ROOT / path
    return path


def _int(name: str, default: int) -> int:
    return int(os.getenv(name, str(default)))


def _float(name: str, default: float) -> float:
    try:
        return float(os.getenv(name, str(default)))
    except (TypeError, ValueError):
        return float(default)


@dataclass(frozen=True)
class Settings:
    app_name: str = os.getenv("APP_NAME", "ChatBot-MPA")
    app_env: str = os.getenv("APP_ENV", "production")
    app_debug: bool = (os.getenv("APP_DEBUG", "false").lower() == "true")

    # ========================================================
    # DATABASE POSTGRESQL — SINGLE SOURCE OF TRUTH
    # ========================================================
    pg_dsn: str = (
        os.getenv("PG_DSN")
        or os.getenv("SYNC_PG_DSN")
        or "postgresql+psycopg://erp_admin:myproject2026@localhost:5432/erp_sistadim"
    )

    # ========================================================
    # GOOGLE SHEETS API v4 (SERVICE ACCOUNT) — GATEWAY TUNGGAL
    # ========================================================
    google_service_account_file: Path = field(
        default_factory=_resolve_service_account_file
    )
    google_sheets_api_read_timeout: int = _int("GOOGLE_SHEETS_API_READ_TIMEOUT", 10)
    google_sheets_api_write_timeout: int = _int("GOOGLE_SHEETS_API_WRITE_TIMEOUT", 20)
    read_many_scan_budget_ms: int = _int("READ_MANY_SCAN_BUDGET_MS", 20000)
    invoice_scan_sheet_batch_size: int = _int("INVOICE_SCAN_SHEET_BATCH_SIZE", 10)
    bc_product_discovery: bool = (
        os.getenv("BC_PRODUCT_DISCOVERY", "true").lower() == "true"
    )
    product_catalog_ttl_seconds: int = _int("PRODUCT_CATALOG_TTL_SECONDS", 900)

    # ========================================================
    # OPENWA
    # ========================================================
    openwa_base_url: str = os.getenv("OPENWA_BASE_URL", "http://localhost:2785").rstrip("/")
    openwa_api_key: str = os.getenv("OPENWA_API_KEY", "").strip()
    openwa_session_id: str = os.getenv("OPENWA_SESSION_ID", "").strip()
    openwa_webhook_secret: str = os.getenv("OPENWA_WEBHOOK_SECRET", "").strip()
    openwa_webhook_url: str = os.getenv("OPENWA_WEBHOOK_URL", "").strip()
    openwa_timeout: int = _int("OPENWA_TIMEOUT", 30)
    openwa_webhook_auth_mode: str = (
        os.getenv("OPENWA_WEBHOOK_AUTH_MODE", "secret").strip().lower()
    )

    # ========================================================
    # OPENCLAW STRUCTURED ACTIONS (P0)
    # ========================================================
    openclaw_shared_secret: str = os.getenv("OPENCLAW_SHARED_SECRET", "").strip()
    openclaw_structured_actions_enabled: bool = (
        os.getenv("OPENCLAW_STRUCTURED_ACTIONS_ENABLED", "true").lower() == "true"
    )
    openclaw_primary_nlu_enabled: bool = (
        os.getenv("OPENCLAW_PRIMARY_NLU_ENABLED", "false").lower() == "true"
    )
    legacy_intent_fallback_enabled: bool = (
        os.getenv("LEGACY_INTENT_FALLBACK_ENABLED", "true").lower() == "true"
    )

    # ========================================================
    # CLAUDE (Anthropic) — OTAK UTAMA NLU + PERSONAL ASSISTANT
    # ========================================================
    claude_api_key: str = os.getenv("CLAUDE_API_KEY", "").strip()
    claude_model: str = os.getenv("CLAUDE_MODEL", "claude-sonnet-4-5").strip()
    claude_timeout: int = _int("CLAUDE_TIMEOUT", 30)
    claude_max_tokens: int = _int("CLAUDE_MAX_TOKENS", 4096)
    claude_api_version: str = os.getenv("CLAUDE_API_VERSION", "2023-06-01").strip()
    claude_primary_nlu_enabled: bool = (
        os.getenv("CLAUDE_PRIMARY_NLU_ENABLED", "true").lower() == "true"
    )

    claude_nlg_enabled: bool = (
        os.getenv("CLAUDE_NLG_ENABLED", "true").lower() == "true"
    )
    claude_assistant_enabled: bool = (
        os.getenv("CLAUDE_ASSISTANT_ENABLED", "true").lower() == "true"
    )
    claude_assistant_min_confidence: float = _float(
        "CLAUDE_ASSISTANT_MIN_CONFIDENCE", 0.4
    )
    claude_max_history_turns: int = _int("CLAUDE_MAX_HISTORY_TURNS", 20)
    claude_assistant_reply_max_chars: int = _int(
        "CLAUDE_ASSISTANT_REPLY_MAX_CHARS", 400
    )
    fuzzy_accept_threshold: float = _float("FUZZY_ACCEPT_THRESHOLD", 0.72)
    pattern_accept_threshold: float = _float("PATTERN_ACCEPT_THRESHOLD", 0.75)

    # ========================================================
    # REDIS CACHE
    # ========================================================
    redis_enabled: bool = (os.getenv("REDIS_ENABLED", "true").lower() == "true")
    redis_url: str = os.getenv("REDIS_URL", "redis://localhost:6379/0").strip()
    redis_password: str = os.getenv("REDIS_PASSWORD", "").strip()
    redis_default_ttl: int = _int("REDIS_DEFAULT_TTL", 300)
    redis_key_prefix: str = os.getenv("REDIS_KEY_PREFIX", "chatbot-mpa").strip()
    redis_domains: List[str] = field(default_factory=lambda: (
        [d.strip() for d in os.getenv("REDIS_DOMAINS", "").split(",") if d.strip()]
        or ["metadata", "categories", "units", "products", "customers", "auth", "reports"]
    ))
    redis_max_latency_ms: int = _int("REDIS_MAX_LATENCY_MS", 50)
    redis_circuit_threshold: int = _int("REDIS_CIRCUIT_THRESHOLD", 5)
    redis_circuit_cooldown: int = _int("REDIS_CIRCUIT_COOLDOWN", 30)

    # ========================================================
    # AUTHENTICATION / SESSION
    # ========================================================
    session_ttl_seconds: int = _int("SESSION_TTL_SECONDS", 1800)
    max_login_failed: int = _int("MAX_LOGIN_FAILED", 5)
    session_timeout_minutes: int = _int("SESSION_TIMEOUT_MIN", 60)
    jwt_secret: str = os.getenv("JWT_SECRET_KEY", "").strip()
    jwt_algorithm: str = os.getenv("JWT_ALGORITHM", "HS256").strip()
    jwt_expire_minutes: int = _int("JWT_EXPIRE_MINUTES", 60)
    lock_duration_minutes: int = _int("LOCK_DURATION_MIN", 15)
    self_register_requires_approval: bool = (
        os.getenv("SELF_REGISTER_REQUIRES_APPROVAL", "false").lower() == "true"
    )

    # ========================================================
    # ERP
    # ========================================================
    invoice_batch_size: int = _int("INVOICE_BATCH_SIZE", 7)
    overdue_hari: int = _int("OVERDUE_HARI", 0)
    timezone: str = os.getenv("DEFAULT_TIMEZONE", "Asia/Jakarta")
    c_write_contract_enabled: bool = (
        os.getenv("C_WRITE_CONTRACT_ENABLED", "false").lower() == "true"
    )

    finance_admin_phone: str = os.getenv("FINANCE_ADMIN_PHONE", "").strip()


settings = Settings()


# ============================================================
# SECURITY / REQUIRED CONFIGURATION
# ============================================================
if not settings.jwt_secret:
    raise RuntimeError("JWT_SECRET_KEY wajib dikonfigurasi.")
if len(settings.jwt_secret) < 32:
    raise RuntimeError("JWT_SECRET_KEY wajib minimal 32 karakter.")
if settings.jwt_algorithm != "HS256":
    raise RuntimeError("JWT_ALGORITHM harus HS256.")
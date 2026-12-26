# /home/nitesane98/Documents/Sistadim-ERP/src/sync/config.py
"""Konfigurasi sync engine Sheets ⇄ PostgreSQL."""
from __future__ import annotations

from pathlib import Path
from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parents[2] / ".env")

import os
from dataclasses import dataclass, field
from pathlib import Path

EXCLUDED_FROM_SHEET: frozenset[str] = frozenset({
    "_sync_updated_at", "_sync_hash", "_sync_origin",
})

# [FIX P0-04] posisi ke-2 = None (kolom TANGGAL duplikat di sheet).
POSITIONAL_MAPPING: dict[tuple[str, str], list[str | None]] = {
    ("transaksi", "piutang"): [
        "tanggal",             # 1
        None,                  # 2 (duplikat TANGGAL)
        "agen",                # 3
        "sub_agen",            # 4
        "kristal",             # 5
        "serut",               # 6
        "harga",               # 7
        "jumlah",              # 8
        "penerbitan_invoice",  # 9
        "jatuh tempo",         # 10
        "piutang_per_invoice", # 11
        "piutang berjalan",    # 12
        "catatan",             # 13
        "create_by",           # 14
        "create_at",           # 15
        "update_by",           # 16
        "update_at",           # 17
    ],
    ("transaksi", "invoice"): [
        "tanggal",          # 1
        None,               # 2 (duplikat TANGGAL)
        "agen",             # 3
        "sub_agen",         # 4
        "kristal",          # 5
        "serut",            # 6
        "harga",            # 7
        "jumlah",           # 8
        "total",            # 9
        "catatan",          # 10
        "create_by",        # 11
        "create_at",        # 12
        "update_by",        # 13
        "update_at",        # 14
    ],
}


def positional_map(schema: str, table: str) -> list[str | None] | None:
    return POSITIONAL_MAPPING.get((schema, table))


def reverse_positions(schema: str, table: str) -> dict[str, int]:
    m = positional_map(schema, table)
    if m is None:
        return {}
    out: dict[str, int] = {}
    for i, col in enumerate(m, start=1):
        if col is not None and col not in out:
            out[col] = i
    return out


_PROJECT_ROOT = Path(__file__).resolve().parents[2]


def _resolve_credentials_path() -> Path:
    raw = (
        os.getenv("SYNC_GOOGLE_CREDENTIALS")
        or os.getenv("GOOGLE_SERVICE_ACCOUNT_FILE")
        or "credentials/google-service-account.json"
    ).strip()
    path = Path(raw).expanduser()
    if not path.is_absolute():
        path = _PROJECT_ROOT / path
    return path


GOOGLE_CREDENTIALS: Path = _resolve_credentials_path()

GOOGLE_SHEETS_SCOPES: tuple[str, ...] = (
    "https://www.googleapis.com/auth/spreadsheets",
    "https://www.googleapis.com/auth/drive.readonly",
)

SHEETS_WRITE_TIMEOUT: int = int(os.getenv("SYNC_SHEETS_WRITE_TIMEOUT", "30"))


# [FIX P0-05] Single source of truth via settings.pg_dsn.
def _resolve_pg_dsn() -> str:
    """Satu sumber kebenaran: settings.pg_dsn bila ada, else env,
    else default (disamakan dengan env.txt)."""
    try:
        from src.config.settings import settings
        dsn = getattr(settings, "pg_dsn", None)
        if dsn:
            return str(dsn)
    except Exception:  # noqa: BLE001
        pass
    return (
        os.getenv("PG_DSN")
        or os.getenv("SYNC_PG_DSN")
        or "postgresql+psycopg://erp_admin:myproject2026@localhost:5432/erp_sistadim"
    )


PG_DSN: str = _resolve_pg_dsn()


SOURCE_TO_ID: dict[str, str] = {
    "A": (os.getenv("SYNC_SPREADSHEET_A_ID") or os.getenv("SPREADSHEET_A_ID") or "").strip(),
    "B": (os.getenv("SYNC_SPREADSHEET_B_ID") or os.getenv("SPREADSHEET_B_ID") or "").strip(),
    "C": (os.getenv("SYNC_SPREADSHEET_C_ID") or os.getenv("SPREADSHEET_C_ID") or "").strip(),
}


def resolve_spreadsheet_id(source: str) -> str:
    key = str(source or "").strip().upper()
    value = SOURCE_TO_ID.get(key, "")
    if not value:
        raise RuntimeError(f"SPREADSHEET_{key}_ID belum dikonfigurasi.")
    return value


def validate_credentials() -> None:
    if not GOOGLE_CREDENTIALS.exists():
        raise FileNotFoundError(f"File kredensial tidak ditemukan: {GOOGLE_CREDENTIALS}")
    if not GOOGLE_CREDENTIALS.is_file():
        raise RuntimeError(f"Path kredensial bukan file: {GOOGLE_CREDENTIALS}")


WORKER_POLL_SECONDS: int = int(os.getenv("SYNC_WORKER_POLL_SECONDS", "30"))
WORKER_BATCH_SIZE: int = int(os.getenv("SYNC_WORKER_BATCH_SIZE", "50"))
WORKER_MAX_TRIES: int = int(os.getenv("SYNC_WORKER_MAX_TRIES", "5"))
WORKER_BACKOFF_BASE: float = float(os.getenv("SYNC_WORKER_BACKOFF_BASE", "2.0"))
WORKER_BACKOFF_MAX: float = float(os.getenv("SYNC_WORKER_BACKOFF_MAX", "60.0"))

SYNC_PULL_ENABLED: bool = os.getenv("SYNC_PULL_ENABLED", "true").lower() == "true"
SYNC_PUSH_ENABLED: bool = os.getenv("SYNC_PUSH_ENABLED", "true").lower() == "true"

PULL_INTERVAL_SECONDS: int = int(os.getenv("SYNC_PULL_INTERVAL_SECONDS", "60"))
PUSH_INTERVAL_SECONDS: int = int(os.getenv("SYNC_PUSH_INTERVAL_SECONDS", "30"))
PROCESSED_KEYS_RETENTION_DAYS: int = int(os.getenv("SYNC_PROCESSED_KEYS_RETENTION_DAYS", "7"))

SYNC_INTERVAL: int = PULL_INTERVAL_SECONDS

SYNC_COL_HASH: str = "_sync_hash"
SYNC_COL_UPDATED: str = "_sync_updated_at"
SYNC_COL_ORIGIN: str = "_sync_origin"
SYNC_PG_AUTHORITATIVE: bool = os.getenv("SYNC_PG_AUTHORITATIVE", "true").lower() == "true"
SYNC_PUSH_CHUNK: int = int(os.getenv("SYNC_PUSH_CHUNK", "100"))


@dataclass(frozen=True)
class Settings:
    pg_dsn: str
    google_credentials: Path
    spreadsheet_ids: dict = field(default_factory=dict)
    push_max_tries: int = WORKER_MAX_TRIES
    push_base_backoff_seconds: int = 2
    idle_sleep_seconds: int = WORKER_POLL_SECONDS
    busy_sleep_seconds: int = 5
    sheets_scopes: tuple = GOOGLE_SHEETS_SCOPES


def load_settings() -> Settings:
    required = (
        "SYNC_PG_DSN",
        "SYNC_GOOGLE_CREDENTIALS",
        "SYNC_SPREADSHEET_A_ID",
        "SYNC_SPREADSHEET_B_ID",
        "SYNC_SPREADSHEET_C_ID",
    )
    missing = [k for k in required if not os.environ.get(k)]
    if missing:
        raise RuntimeError(f"Env var belum di-set: {', '.join(missing)}")
    return Settings(
        pg_dsn=os.environ["SYNC_PG_DSN"],
        google_credentials=Path(os.environ["SYNC_GOOGLE_CREDENTIALS"]),
        spreadsheet_ids={
            "A": os.environ["SYNC_SPREADSHEET_A_ID"],
            "B": os.environ["SYNC_SPREADSHEET_B_ID"],
            "C": os.environ["SYNC_SPREADSHEET_C_ID"],
        },
    )


__all__ = [
    "EXCLUDED_FROM_SHEET", "POSITIONAL_MAPPING", "positional_map",
    "reverse_positions", "GOOGLE_CREDENTIALS", "GOOGLE_SHEETS_SCOPES",
    "SHEETS_WRITE_TIMEOUT", "PG_DSN", "SOURCE_TO_ID",
    "resolve_spreadsheet_id", "validate_credentials",
    "WORKER_POLL_SECONDS", "WORKER_BATCH_SIZE", "WORKER_MAX_TRIES",
    "WORKER_BACKOFF_BASE", "WORKER_BACKOFF_MAX",
    "SYNC_PULL_ENABLED", "SYNC_PUSH_ENABLED",
    "PULL_INTERVAL_SECONDS", "PUSH_INTERVAL_SECONDS",
    "PROCESSED_KEYS_RETENTION_DAYS", "SYNC_INTERVAL",
    "SYNC_COL_HASH", "SYNC_COL_UPDATED", "SYNC_COL_ORIGIN",
    "SYNC_PG_AUTHORITATIVE", "SYNC_PUSH_CHUNK",
    "Settings", "load_settings",
]
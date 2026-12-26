# /home/nitesane98/Documents/Sistadim-ERP/src/auth/settings_loader.py
from __future__ import annotations

import threading
import time
from typing import Any

from src.database.repository import GoogleSheetsRepository


# Nilai default bila dB_setting tidak dapat dibaca.
_DEFAULTS = {
    "MAX_LOGIN_FAILED": 5,
    "SESSION_TIMEOUT_MIN": 60,
    "LOCK_DURATION_MIN": 15,
}

_ACTIVE_FLAGS = {"Y", "YA", "YES", "1", "TRUE", "AKTIF"}


class SecuritySettings:
    """
    Membaca parameter keamanan dari dB_setting (Spreadsheet A).

    dB_setting:
        A: setting_id     B: setting_group    C: setting_key
        D: setting_value  E: value_type        F: description
        G: is_active      H: updated_by        I: updated_at

    Setting yang didukung:
        AUTH.MAX_LOGIN_FAILED     -> int (default 5)
        AUTH.SESSION_TIMEOUT_MIN  -> int (default 60)
        AUTH.LOCK_DURATION_MIN    -> int (default 15)

    Cache in-memory 60 detik untuk menghindari hit Google Sheets berulang
    pada setiap login attempt.
    """

    _CACHE_TTL_SECONDS = 60

    def __init__(self, repository=None):
        self._repository = repository or GoogleSheetsRepository(
            "dB_setting",
            id_column="setting_id",
            source="A",
        )
        self._lock = threading.RLock()
        self._cache: dict[str, Any] = {}
        self._cache_at: float = 0.0

    # ------------------------------------------------------------------ #
    # Public API
    # ------------------------------------------------------------------ #

    def max_login_failed(self) -> int:
        return self._int("MAX_LOGIN_FAILED", minimum=1)

    def session_timeout_minutes(self) -> int:
        return self._int("SESSION_TIMEOUT_MIN", minimum=1)

    def session_timeout_seconds(self) -> int:
        return self.session_timeout_minutes() * 60

    def lock_duration_minutes(self) -> int:
        return self._int("LOCK_DURATION_MIN", minimum=1)

    def invalidate(self) -> None:
        """Paksa reload pada request berikutnya."""
        with self._lock:
            self._cache.clear()
            self._cache_at = 0.0

    # ------------------------------------------------------------------ #
    # Internal
    # ------------------------------------------------------------------ #

    def _int(self, key: str, *, minimum: int = 0) -> int:
        raw = self._get(key)
        default = _DEFAULTS.get(key, minimum)

        if raw is None:
            return default

        try:
            value = int(float(str(raw).strip()))
        except (TypeError, ValueError):
            return default

        if value < minimum:
            return default

        return value

    def _get(self, key: str) -> Any:
        snapshot = self._load_snapshot()
        return snapshot.get(key)

    def _load_snapshot(self) -> dict[str, Any]:
        now = time.monotonic()

        with self._lock:
            if (
                self._cache
                and (now - self._cache_at) < self._CACHE_TTL_SECONDS
            ):
                return dict(self._cache)

        snapshot: dict[str, Any] = {}

        try:
            rows = self._repository.all()
        except Exception:
            rows = []

        for row in rows or []:
            if not isinstance(row, dict):
                continue

            # dB_setting.is_active: "Y" berarti aktif.
            if (
                str(row.get("is_active") or "").strip().upper()
                not in _ACTIVE_FLAGS
            ):
                continue

            key = str(row.get("setting_key") or "").strip().upper()
            if not key:
                continue

            snapshot[key] = row.get("setting_value")

        with self._lock:
            self._cache = snapshot
            self._cache_at = now

        return snapshot


# Singleton — dipakai lintas modul auth.
security_settings = SecuritySettings()
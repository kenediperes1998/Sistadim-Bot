# /home/nitesane98/Documents/Sistadim-ERP/src/sync/sheets_client.py
"""Wrapper Google Sheets API v4 — read, write, revision token.

[FIX-HTTP-TIMEOUT] Sebelumnya setiap operasi tulis memanggil
`.execute(timeout=SHEETS_WRITE_TIMEOUT)`. Metode `HttpRequest.execute()`
dari `googleapiclient` TIDAK menerima parameter `timeout` (traceback
`report_Error.txt`):
    TypeError: HttpRequest.execute() got an unexpected keyword argument 'timeout'

Perbaikan: `timeout` dikonfigurasi pada `httplib2.Http` saat `build()`,
dengan `AuthorizedHttp` untuk tetap mengirim service-account credential.
`SHEETS_WRITE_TIMEOUT` tetap dihormati (default 30s) dan kini berlaku
pada seluruh request HTTP Sheets API dari client ini — termasuk read.

Method:
- read_tab(tab)          : baca seluruh tab (semua kolom)
- read_range(tab, a1)    : baca sebagian tab (mis. "A:S")
- update_cell/row/append : operasi tulis
- delete_row             : hapus baris
- write_tab/ensure_header: tulis ulang tab

Perbaikan audit:
- Retry eksponensial + jitter + hormati `Retry-After` untuk HTTP
  429/5xx pada jalur baca.
- Token bucket proaktif (SYNC_SHEETS_READ_RATE_PER_MINUTE, default 55)
  di bawah kuota Google (60 read/menit/user).
"""
from __future__ import annotations

import logging
import os
import random
import threading
import time
from typing import Any

import httplib2
from google.oauth2 import service_account
from google_auth_httplib2 import AuthorizedHttp
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError

from .config import GOOGLE_CREDENTIALS, GOOGLE_SHEETS_SCOPES, SHEETS_WRITE_TIMEOUT

log = logging.getLogger(__name__)


# ============================================================
# RETRY / EXPONENTIAL BACKOFF (khusus operasi BACA)
# ============================================================
_READ_RETRY_ATTEMPTS = max(
    int(os.getenv("SYNC_SHEETS_READ_RETRY_ATTEMPTS", "5")), 1
)
_BACKOFF_BASE_SEC = 1.0
_BACKOFF_MAX_SEC = 30.0
_BACKOFF_JITTER = (0.8, 1.2)


# ============================================================
# RATE LIMITER PROAKTIF (khusus operasi BACA)
# ============================================================
_READ_RATE_PER_MINUTE_DEFAULT = 55.0


def _resolve_read_rate_per_minute() -> float:
    raw = os.getenv(
        "SYNC_SHEETS_READ_RATE_PER_MINUTE",
        str(_READ_RATE_PER_MINUTE_DEFAULT),
    )
    try:
        value = float(raw)
    except (TypeError, ValueError):
        return _READ_RATE_PER_MINUTE_DEFAULT
    if value <= 0:
        return _READ_RATE_PER_MINUTE_DEFAULT
    return value


def _retry_after_seconds(exc: HttpError) -> float:
    """Baca header Retry-After (detik atau RFC 1123) dari HTTP 429."""
    try:
        value = getattr(exc.resp, "getheader", lambda *_: None)("Retry-After")
    except Exception:  # noqa: BLE001
        return 0.0
    if not value:
        return 0.0
    value = str(value).strip()
    if value.isdigit():
        return float(value)
    try:
        import email.utils
        return max(
            0.0,
            email.utils.parsedate_to_datetime(value).timestamp() - time.time(),
        )
    except Exception:  # noqa: BLE001
        return 0.0


class _ReadRateLimiter:
    """Token bucket 60-detik untuk operasi baca Google Sheets API.

    Kapasitas < kuota resmi (60/menit/user); refill kontinu. Pola sama
    dengan `ReadRateLimiter` di `src/database/gateways/google_sheets_api.py`.
    """

    def __init__(self, capacity: float, refill_per_sec: float):
        self._lock = threading.Lock()
        self._tokens = float(capacity)
        self._capacity = float(capacity)
        self._refill = float(refill_per_sec)
        self._last = time.monotonic()

    def acquire(self, now: float | None = None) -> float:
        now = now or time.monotonic()
        with self._lock:
            self._tokens = min(
                self._capacity,
                self._tokens + (now - self._last) * self._refill,
            )
            self._last = now
            if self._tokens >= 1.0:
                self._tokens -= 1.0
                return 0.0
            return (1.0 - self._tokens) / self._refill

    def wait(self) -> None:
        delay = self.acquire()
        if delay > 0:
            time.sleep(delay)


class SheetsClient:
    def __init__(self, spreadsheet_id: str):
        if not spreadsheet_id:
            raise ValueError("spreadsheet_id wajib diisi.")
        if not GOOGLE_CREDENTIALS.exists():
            raise FileNotFoundError(
                f"File kredensial tidak ditemukan: {GOOGLE_CREDENTIALS}"
            )
        creds = service_account.Credentials.from_service_account_file(
            str(GOOGLE_CREDENTIALS), scopes=GOOGLE_SHEETS_SCOPES
        )
        # [FIX-HTTP-TIMEOUT] Konfigurasi timeout pada level HTTP.
        # `HttpRequest.execute()` TIDAK menerima parameter `timeout`
        # (lihat report_Error.txt). Timeout di-set di httplib2.Http,
        # yang dipakai oleh `AuthorizedHttp` untuk tetap mengirim
        # service-account credential.
        _http = httplib2.Http(
            timeout=max(int(SHEETS_WRITE_TIMEOUT), 1),
        )
        _authorized_http = AuthorizedHttp(creds, http=_http)
        self._svc = build(
            "sheets", "v4", http=_authorized_http, cache_discovery=False,
        )
        self._sid = str(spreadsheet_id).strip()

        # [FIX 429-RATE-LIMITER] Token bucket proaktif untuk semua read.
        _rate = _resolve_read_rate_per_minute()
        self._read_limiter = _ReadRateLimiter(
            capacity=_rate,
            refill_per_sec=_rate / 60.0,
        )

    @classmethod
    def for_source(cls, source: str) -> "SheetsClient":
        from .config import resolve_spreadsheet_id
        return cls(resolve_spreadsheet_id(source))

    @property
    def spreadsheet_id(self) -> str:
        return self._sid

    # ------------------------------------------------------------------
    # Read executor dengan exponential backoff + rate limiter
    # ------------------------------------------------------------------
    def _execute_read_with_retry(self, builder, *, label: str) -> dict:
        """Jalankan request baca di bawah rate limiter + retry 429/5xx."""
        attempt = 0
        while True:
            attempt += 1
            self._read_limiter.wait()
            try:
                return builder().execute()
            except HttpError as exc:
                status = getattr(exc.resp, "status", None)
                retriable = (
                    status == 429
                    or (isinstance(status, int) and status >= 500)
                )
                if not retriable or attempt >= _READ_RETRY_ATTEMPTS:
                    raise
                delay = min(
                    _BACKOFF_BASE_SEC * (2 ** (attempt - 1)),
                    _BACKOFF_MAX_SEC,
                )
                delay *= random.uniform(*_BACKOFF_JITTER)
                server_delay = _retry_after_seconds(exc)
                if server_delay > 0:
                    delay = max(delay, server_delay)
                log.warning(
                    "Sheets API HTTP %s %s attempt=%d/%d retry dalam %.1fs",
                    status,
                    label,
                    attempt,
                    _READ_RETRY_ATTEMPTS - 1,
                    delay,
                )
                time.sleep(delay)

    # ------------------------------------------------------------------
    # Read
    # ------------------------------------------------------------------
    def revision(self) -> str:
        meta = (
            self._svc.spreadsheets()
            .get(spreadsheetId=self._sid, fields="properties.title")
            .execute()
        )
        return str(meta.get("properties", {}).get("title", "")) + ":" + str(meta)

    def title(self) -> str:
        meta = (
            self._svc.spreadsheets()
            .get(spreadsheetId=self._sid, fields="properties.title")
            .execute()
        )
        return str(meta.get("properties", {}).get("title", ""))

    def list_tabs(self) -> list[str]:
        meta = (
            self._svc.spreadsheets()
            .get(spreadsheetId=self._sid, fields="sheets.properties")
            .execute()
        )
        return [s["properties"]["title"] for s in meta.get("sheets", [])]

    def read_tab(self, tab: str) -> list[list[Any]]:
        try:
            resp = self._execute_read_with_retry(
                lambda: (
                    self._svc.spreadsheets().values()
                    .get(spreadsheetId=self._sid, range=f"'{tab}'")
                ),
                label=f"read_tab('{tab}')",
            )
            return resp.get("values", []) or []
        except HttpError as exc:
            log.warning("read_tab('%s') gagal: %s", tab, exc)
            return []

    def read_range(self, tab: str, a1_range: str) -> list[list[Any]]:
        if not str(a1_range or "").strip():
            raise ValueError("a1_range wajib diisi.")
        try:
            resp = self._execute_read_with_retry(
                lambda: (
                    self._svc.spreadsheets().values()
                    .get(
                        spreadsheetId=self._sid,
                        range=f"'{tab}'!{a1_range}",
                    )
                ),
                label=f"read_range('{tab}', '{a1_range}')",
            )
            return resp.get("values", []) or []
        except HttpError as exc:
            log.warning(
                "read_range('%s', '%s') gagal: %s",
                tab, a1_range, exc,
            )
            return []

    # ------------------------------------------------------------------
    # Write (tidak ditekan rate limiter)
    # [FIX-HTTP-TIMEOUT] Tidak ada lagi kwarg `timeout=` pada
    # `.execute()`. Timeout ditangani oleh httplib2.Http di build().
    # ------------------------------------------------------------------
    def update_cell(self, tab: str, row: int, col_letter: str, value: Any) -> None:
        self._svc.spreadsheets().values().update(
            spreadsheetId=self._sid,
            range=f"'{tab}'!{col_letter}{row}",
            valueInputOption="RAW",
            body={"values": [[value]]},
        ).execute()

    def update_row(self, tab: str, row: int, start_col: str,
                   values: list[Any]) -> None:
        end_col = _col_letter(_col_index(start_col) + len(values) - 1)
        self._svc.spreadsheets().values().update(
            spreadsheetId=self._sid,
            range=f"'{tab}'!{start_col}{row}:{end_col}{row}",
            valueInputOption="RAW",
            body={"values": [values]},
        ).execute()

    def append_row(self, tab: str, values: list[Any]) -> int:
        resp = (
            self._svc.spreadsheets().values()
            .append(
                spreadsheetId=self._sid, range=f"'{tab}'",
                valueInputOption="RAW",
                insertDataOption="INSERT_ROWS",
                body={"values": [values]},
            )
            .execute()
        )
        try:
            range_str = resp["updates"]["updatedRange"]
            row = int("".join(c for c in range_str.split("!")[1]
                              if c.isdigit()))
            return row
        except Exception:
            return -1

    def delete_row(self, tab: str, row_number: int) -> None:
        meta = (
            self._svc.spreadsheets()
            .get(spreadsheetId=self._sid, fields="sheets.properties")
            .execute()
        )
        sheet_id = next(
            (s["properties"]["sheetId"] for s in meta.get("sheets", [])
             if s["properties"]["title"] == tab),
            None,
        )
        if sheet_id is None:
            raise ValueError(f"Sheet {tab} tidak ditemukan.")
        self._svc.spreadsheets().batchUpdate(
            spreadsheetId=self._sid,
            body={"requests": [{"deleteDimension": {"range": {
                "sheetId": sheet_id, "dimension": "ROWS",
                "startIndex": row_number - 1, "endIndex": row_number,
            }}}]},
        ).execute()

    def write_tab(self, tab: str, values: list[list[Any]]) -> None:
        self._svc.spreadsheets().values().clear(
            spreadsheetId=self._sid, range=f"'{tab}'"
        ).execute()
        if values:
            self._svc.spreadsheets().values().update(
                spreadsheetId=self._sid, range=f"'{tab}'!A1",
                valueInputOption="RAW",
                body={"values": values},
            ).execute()

    def ensure_header(self, tab: str, header: list[str]) -> None:
        current = self.read_tab(tab)
        if not current or [str(h).strip() for h in current[0]] != header:
            self._svc.spreadsheets().values().update(
                spreadsheetId=self._sid, range=f"'{tab}'!A1",
                valueInputOption="RAW",
                body={"values": [header]},
            ).execute()


def _col_index(letter: str) -> int:
    idx = 0
    for c in letter.upper():
        idx = idx * 26 + (ord(c) - 64)
    return idx


def _col_letter(idx: int) -> str:
    letters = ""
    while idx > 0:
        idx, rem = divmod(idx - 1, 26)
        letters = chr(65 + rem) + letters
    return letters


__all__ = ["SheetsClient"]
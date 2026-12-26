# /home/nitesane98/Documents/Sistadim-ERP/src/database/gateways/google_sheets_api.py
"""PRIMARY gateway: Google Sheets API v4 via Service Account.

Protokol respons disamakan dengan AppsScriptClient:
- READ        → list[dict]                 (row dicts)
- HEADERS     → list[str]
- LIST_SHEETS → list[str]
- RAW         → list[list]                 (2D array mentah)
- READ_MANY   → {"rows_by_sheet": {...}, "processed": int, "truncated": bool}
- CREATE      → {"ok": True, "updates": ...}
- UPDATE      → {"ok": True, "updated": N}
- UPDATE_ROW  → {"ok": True, "updated": N}   (pakai row_number)
- DELETE      → {"ok": True, "deleted_row": N}
"""
from __future__ import annotations

import logging
import os
import random
import re           # <-- TAMBAHAN: untuk numeric sanitizer
import socket
import threading
import time
from pathlib import Path
from typing import Any

from google.oauth2 import service_account
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError

from src.config.settings import settings
from src.config.source_routing import SPREADSHEET_IDS, spreadsheet_id_for_source
from src.core.exceptions import GatewayError
from src.database.gateways.base import BaseGateway, UnsupportedOperationError

logger = logging.getLogger(__name__)

_SCOPES = ["https://www.googleapis.com/auth/spreadsheets"]

_SUPPORTED_OPS = frozenset({
    "HEALTH", "LIST_SHEETS", "HEADERS",
    "READ", "READ_MANY", "RAW",
    "CREATE", "UPDATE", "UPDATE_ROW", "DELETE",
})

_CACHE_TTL = int(os.getenv("GOOGLE_SHEETS_API_CACHE_TTL_SECONDS", "30"))
_STALE_MAX_AGE = int(os.getenv("GOOGLE_SHEETS_API_STALE_MAX_AGE_SECONDS", "600"))
_CACHE_MAX = int(os.getenv("GOOGLE_SHEETS_API_CACHE_MAX_ENTRIES", "512"))

# Rate limiter baca: kuota Google Sheets API = 300 read/menit/project dan
# 60 read/menit/user (service account). Kapasitas di-set JAUH di bawah 60
# agar burst webhook tidak menjenuhkan kuota user sebelum retry sempat jalan.
_READ_RATE_PER_MINUTE = float(os.getenv("GOOGLE_SHEETS_API_READ_RATE_PER_MINUTE", "55"))
# Retry 429/5xx pada jalur baca: 1 percobaan awal + N-1 retry.
_READ_429_ATTEMPTS = max(
    int(os.getenv("GOOGLE_SHEETS_API_429_RETRY_ATTEMPTS", "3")), 1
)
_BACKOFF_BASE_SEC = 1.0
_BACKOFF_MAX_SEC = 8.0
_BACKOFF_JITTER = (0.8, 1.2)
# batchGet mendukung maks 100 range; gunakan 50 agar aman terhadap batas lain.
_READ_MANY_BATCH_MAX = 50


# ============================================================
# NUMERIC SANITIZER
# ============================================================
# Google Sheets API FORMATTED_VALUE mengembalikan angka sebagai string
# berformat locale: "5.890.500" (Indonesia), "Rp5.890.500", atau
# "5,890,500" (English). Konsumer downstream yang mem-parsing ulang
# dengan heuristik separator bisa salah hitung (mis. 10× lebih besar).
# Konversi di gerbang baca agar downstream selalu menerima tipe numerik.

_RUPIAH_PREFIX_RE = re.compile(r"^[Rr][Pp]\.?\s*")
_PLAIN_NUMERIC_RE = re.compile(r"^[-+]?[\d.,]+$")


def _sanitize_cell(value: Any) -> Any:
    """Konversi string numerik berformat Sheets → int/float.

    Aturan:
      - "5.890.500"     → 5890500   (locale Indonesia: titik = ribuan)
      - "5,890,500"     → 5890500   (locale English: koma = ribuan)
      - "Rp5.890.500"   → 5890500
      - "5.890.500,00"  → 5890500   (kedua separator)
      - "5,890,500.00"  → 5890500
      - "5890500"       → 5890500   (sudah digit murni)
      - "2.5"           → 2.5       (desimal, tidak dianggap ribuan)
      - "2026-01-01"    → dikembalikan apa adanya (bukan numerik)
      - int/float asli  → dikembalikan apa adanya
    """
    if not isinstance(value, str):
        return value
    raw = value.strip()
    if not raw:
        return value

    s = _RUPIAH_PREFIX_RE.sub("", raw).strip()
    if not _PLAIN_NUMERIC_RE.match(s):
        return value

    has_dot = "." in s
    has_comma = "," in s

    if has_dot and has_comma:
        # Kedua separator ada → yang paling kanan adalah desimal
        if s.rfind(",") > s.rfind("."):
            int_part = s.rpartition(",")[0].replace(".", "")
        else:
            int_part = s.rpartition(".")[0].replace(",", "")
        try:
            return int(int_part)
        except ValueError:
            return value

    if has_dot:
        parts = s.split(".")
        if len(parts) > 1 and all(len(p) == 3 for p in parts[1:]):
            try:
                return int("".join(parts))
            except ValueError:
                return value
        try:
            f = float(s)
            return int(f) if f.is_integer() else f
        except ValueError:
            return value

    if has_comma:
        parts = s.split(",")
        if len(parts) > 1 and all(len(p) == 3 for p in parts[1:]):
            try:
                return int("".join(parts))
            except ValueError:
                return value
        try:
            f = float(s.replace(",", "."))
            return int(f) if f.is_integer() else f
        except ValueError:
            return value

    # Hanya digit
    try:
        return int(s)
    except ValueError:
        return value


class ReadRateLimiter:
    """Token bucket 60-detik untuk panggilan baca Google Sheets API.

    Kapasitas < 60 token per jendela referensi menit; refill kontinu sehingga
    burst pendek hanya boleh "meminjam" token dari kapasitas awal.
    """

    def __init__(self, capacity: float, refill_per_sec: float):
        self._lock = threading.Lock()
        self._tokens = float(capacity)
        self._capacity = float(capacity)
        self._refill = float(refill_per_sec)
        self._last = time.monotonic()

    def acquire(self, now: float | None = None) -> float:
        """Minta satu token. Return 0 bila tersedia, atau detik tunggu."""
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


def _retry_after_seconds(exc: HttpError) -> float:
    """Baca header Retry-After (detik atau tanggal RFC 1123) bila ada."""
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
        return max(0.0, email.utils.parsedate_to_datetime(value).timestamp() - time.time())
    except Exception:  # noqa: BLE001
        return 0.0


class GoogleSheetsApiClient(BaseGateway):
    name = "primary"

    def __init__(self, service_account_file: Path | str | None = None):
        path = Path(service_account_file or settings.google_service_account_file)
        if not path.is_file():
            raise RuntimeError(
                f"GOOGLE_SERVICE_ACCOUNT_FILE tidak ditemukan: {path}"
            )
        self._creds = service_account.Credentials.from_service_account_file(
            str(path), scopes=_SCOPES
        )
        self._service = build(
            "sheets", "v4", credentials=self._creds,
            cache_discovery=False,
        )
        self._call_lock = threading.Lock()
        self._cache: dict[tuple, tuple[float, Any]] = {}
        self._cache_lock = threading.Lock()
        # Rate limiter hanya untuk jalur baca (kuota read), tulis tidak ditekan.
        self._read_limiter = ReadRateLimiter(
            capacity=_READ_RATE_PER_MINUTE,
            refill_per_sec=_READ_RATE_PER_MINUTE / 60.0,
        )

    # ============================================================
    # EXECUTE / CACHE
    # ============================================================

    def _execute(self, request: Any) -> Any:
        with self._call_lock:
            return request.execute()

    def _read_execute(self, request: Any) -> Any:
        """Jalankan SATU panggilan baca API di bawah rate limiter.

        Retry eksponensial hanya untuk 408/429/5xx (transien). Setelah retry
        habis, HttpError asli di-raise agar blok stale-cache pemanggil dapat
        melayani data usang alih-alih menggantung webhook.
        """
        attempts = _READ_429_ATTEMPTS
        attempt = 0
        while True:
            self._read_limiter.wait()
            attempt += 1
            try:
                return self._execute(request)
            except HttpError as exc:
                status = getattr(exc.resp, "status", None)
                if not (status == 429 or (isinstance(status, int) and status >= 500)):
                    raise
                if attempt >= attempts:
                    raise
                delay = _BACKOFF_BASE_SEC * (2.0 ** (attempt - 1))
                delay = min(delay, _BACKOFF_MAX_SEC)
                delay *= random.uniform(*_BACKOFF_JITTER)
                server_delay = _retry_after_seconds(exc)
                if server_delay > 0:
                    delay = max(delay, server_delay)
                logger.warning(
                    "Sheets API HTTP %s op=%s attempt=%d/%d retry dalam %.1fs",
                    status,
                    getattr(exc, "_operation", "?"),
                    attempt,
                    attempts - 1,
                    delay,
                )
                time.sleep(delay)

    def _cache_get(self, key: tuple, allow_stale: bool = False) -> Any | None:
        if _CACHE_TTL <= 0 and not allow_stale:
            return None
        with self._cache_lock:
            entry = self._cache.get(key)
            if not entry:
                return None
            stored_at, value = entry
            age = time.monotonic() - stored_at
            if age < _CACHE_TTL:
                return value
            if allow_stale and age < _STALE_MAX_AGE:
                logger.info(
                    "Sheets API stale cache hit (age=%.0fs, key=%s)", age, key,
                )
                return value
            return None

    def _cache_put(self, key: tuple, value: Any) -> None:
        if _CACHE_TTL <= 0 and _STALE_MAX_AGE <= 0:
            return
        with self._cache_lock:
            if len(self._cache) >= _CACHE_MAX:
                for k in list(self._cache.keys())[: _CACHE_MAX // 2]:
                    self._cache.pop(k, None)
            self._cache[key] = (time.monotonic(), value)

    def _cache_invalidate(self, sid: str, worksheet: str | None = None) -> None:
        with self._cache_lock:
            if worksheet is None:
                keys = [k for k in self._cache if k[0] == sid]
            else:
                keys = [
                    k for k in self._cache
                    if k[0] == sid and k[1] == worksheet
                ]
            for k in keys:
                self._cache.pop(k, None)

    @staticmethod
    def _is_retriable_http(exc: HttpError) -> bool:
        status = getattr(exc.resp, "status", None)
        return status == 429 or (isinstance(status, int) and status >= 500)

    # ============================================================
    # ROUTING
    # ============================================================

    def supports(self, operation: str) -> bool:
        return str(operation or "").strip().upper() in _SUPPORTED_OPS

    def _resolve_spreadsheet_id(
        self, source: str | None, spreadsheet_id: str | None
    ) -> str:
        if spreadsheet_id:
            return str(spreadsheet_id).strip()
        if source:
            return spreadsheet_id_for_source(source)
        raise GatewayError("source atau spreadsheet_id wajib untuk Primary.")

    def _default_spreadsheet_id(self) -> str:
        for key in ("A", "B", "C"):
            value = SPREADSHEET_IDS.get(key, "").strip()
            if value:
                return value
        raise GatewayError(
            "Tidak ada SPREADSHEET_A_ID/SPREADSHEET_B_ID/SPREADSHEET_C_ID."
        )

    def _raise_gateway_error(self, op: str, exc: Exception) -> None:
        if isinstance(exc, HttpError):
            status = getattr(exc.resp, "status", None)
            reason = getattr(exc, "_get_reason", lambda: str(exc))()
            raise GatewayError(
                f"Sheets API HTTP {status} op={op}: {reason}"
            ) from exc
        if isinstance(exc, (socket.timeout, TimeoutError)):
            raise GatewayError(f"Sheets API timeout op={op}: {exc}") from exc
        if isinstance(exc, OSError):
            raise GatewayError(
                f"Sheets API transport error op={op}: {exc}"
            ) from exc
        raise GatewayError(f"Sheets API error op={op}: {exc}") from exc

    # ============================================================
    # ENTRY POINT
    # ============================================================

    def request(
        self,
        operation: str,
        entity: str = "",
        *,
        source: str | None = None,
        spreadsheet_id: str | None = None,
        worksheet: str | None = None,
        request_id: str | None = None,
        is_logging: bool = False,
        **kwargs: Any,
    ) -> Any:
        op = str(operation or "").strip().upper()
        if not op:
            raise GatewayError("Operation wajib diisi.")
        if op not in _SUPPORTED_OPS:
            raise UnsupportedOperationError(f"Primary tidak mendukung {op}.")

        if op == "HEALTH":
            sid = (
                spreadsheet_id
                or (spreadsheet_id_for_source(source) if source else None)
                or self._default_spreadsheet_id()
            )
            try:
                return self._health(sid)
            except GatewayError:
                raise
            except Exception as exc:  # noqa: BLE001
                self._raise_gateway_error(op, exc)

        sid = self._resolve_spreadsheet_id(source, spreadsheet_id)
        ws = worksheet or entity or ""

        try:
            if op == "LIST_SHEETS":
                return self._list_sheets(sid)
            if op == "HEADERS":
                return self._headers(sid, ws)
            if op == "READ":
                return self._read(sid, ws, kwargs.get("filters"))
            if op == "RAW":
                return self._read_raw(sid, ws)
            if op == "READ_MANY":
                worksheets = kwargs.get("worksheets") or []
                if not isinstance(worksheets, list):
                    raise GatewayError("worksheets wajib list untuk READ_MANY.")
                return self._read_many(sid, worksheets, kwargs.get("filters"))
            if op == "CREATE":
                return self._create(sid, ws, kwargs.get("data") or {})
            if op == "UPDATE":
                return self._update(
                    sid, ws,
                    kwargs.get("id_column"),
                    kwargs.get("record_id"),
                    kwargs.get("data") or {},
                )
            if op == "UPDATE_ROW":
                return self._update_row(
                    sid, ws,
                    kwargs.get("row_number"),
                    kwargs.get("data") or {},
                )
            if op == "DELETE":
                return self._delete(
                    sid, ws,
                    kwargs.get("id_column"),
                    kwargs.get("record_id"),
                )
        except UnsupportedOperationError:
            raise
        except GatewayError:
            raise
        except Exception as exc:  # noqa: BLE001
            self._raise_gateway_error(op, exc)

        raise UnsupportedOperationError(f"Primary tidak mendukung {op}.")

    # ============================================================
    # READ (return list[dict] — kompatibel AppsScriptClient)
    # ============================================================

    def _health(self, sid: str) -> dict[str, Any]:
        cache_key = (sid, "__HEALTH__", "health")
        try:
            meta = self._read_execute(
                self._service.spreadsheets().get(
                    spreadsheetId=sid,
                    fields="properties.title,sheets.properties.title",
                )
            )
            result = {
                "status": "ok",
                "version": "sheets-api-v4",
                "title": meta.get("properties", {}).get("title"),
            }
            self._cache_put(cache_key, result)
            return result
        except HttpError as exc:
            if self._is_retriable_http(exc):
                stale = self._cache_get(cache_key, allow_stale=True)
                if stale is not None:
                    return {**stale, "stale": True}
            raise

    def _list_sheets(self, sid: str) -> list[str]:
        cache_key = (sid, "__LIST_SHEETS__", "list")
        cached = self._cache_get(cache_key)
        if cached is not None:
            return list(cached)
        try:
            meta = self._read_execute(
                self._service.spreadsheets().get(
                    spreadsheetId=sid, fields="sheets.properties.title"
                )
            )
            titles = [s["properties"]["title"] for s in meta.get("sheets", [])]
            self._cache_put(cache_key, titles)
            return titles
        except HttpError as exc:
            if self._is_retriable_http(exc):
                stale = self._cache_get(cache_key, allow_stale=True)
                if stale is not None:
                    return list(stale)
            raise

    def _headers(self, sid: str, worksheet: str) -> list[str]:
        if not worksheet:
            raise GatewayError("worksheet wajib untuk HEADERS.")
        cache_key = (sid, worksheet, "headers")
        cached = self._cache_get(cache_key)
        if cached is not None:
            return list(cached)
        try:
            resp = self._read_execute(
                self._service.spreadsheets().values().get(
                    spreadsheetId=sid, range=f"'{worksheet}'!1:1"
                )
            )
            rows = resp.get("values") or []
            headers = [str(c) for c in (rows[0] if rows else [])]
            self._cache_put(cache_key, headers)
            return headers
        except HttpError as exc:
            if self._is_retriable_http(exc):
                stale = self._cache_get(cache_key, allow_stale=True)
                if stale is not None:
                    return list(stale)
            raise

    def _read(
        self, sid: str, worksheet: str, filters: dict | None
    ) -> list[dict[str, Any]]:
        """Baca worksheet sebagai list of dict (baris pertama = header)."""
        if not worksheet:
            raise GatewayError("worksheet wajib untuk READ.")

        cache_key = (sid, worksheet, "read_all")
        if not filters:
            cached = self._cache_get(cache_key)
            if cached is not None:
                return list(cached)

        try:
            resp = self._read_execute(
                self._service.spreadsheets().values().get(
                    spreadsheetId=sid, range=f"'{worksheet}'"
                )
            )
        except HttpError as exc:
            if self._is_retriable_http(exc) and not filters:
                stale = self._cache_get(cache_key, allow_stale=True)
                if stale is not None:
                    return list(stale)
            raise

        values = resp.get("values") or []
        rows: list[dict[str, Any]] = []
        if values:
            header = [str(c) for c in values[0]]
            for raw in values[1:]:
                row = {
                    header[i]: _sanitize_cell(raw[i] if i < len(raw) else "")   # <-- DIUBAH
                    for i in range(len(header))
                }
                if filters and not all(
                    str(row.get(k, "")).strip() == str(v or "").strip()
                    for k, v in filters.items()
                ):
                    continue
                rows.append(row)

        if not filters:
            self._cache_put(cache_key, rows)
        return rows

    def _read_raw(self, sid: str, worksheet: str) -> list[list[Any]]:
        """Baca worksheet sebagai 2D array mentah (list of lists)."""
        if not worksheet:
            raise GatewayError("worksheet wajib untuk RAW.")
        cache_key = (sid, worksheet, "raw")
        cached = self._cache_get(cache_key)
        if cached is not None:
            return [list(r) for r in cached]
        try:
            resp = self._read_execute(
                self._service.spreadsheets().values().get(
                    spreadsheetId=sid, range=f"'{worksheet}'"
                )
            )
        except HttpError as exc:
            if self._is_retriable_http(exc):
                stale = self._cache_get(cache_key, allow_stale=True)
                if stale is not None:
                    return [list(r) for r in stale]
            raise
        values = resp.get("values") or []
        # <-- DIUBAH: sanitize tiap sel agar konsumer menerima tipe numerik
        normalized: list[list[Any]] = [
            [
                _sanitize_cell(c)
                for c in (row if isinstance(row, list) else [row])
            ]
            for row in values
        ]
        self._cache_put(cache_key, normalized)
        return normalized

    def _read_many(
        self,
        sid: str,
        worksheets: list[str],
        filters: dict | None = None,
    ) -> dict[str, Any]:
        """Baca banyak worksheet dengan SATU values.batchGet per chunk.

        Sebelumnya: N panggilan values.get (satu per worksheet) yang cepat
        menjenuhkan kuota read (60/menit/user). Dengan batchGet, N range
        dibaca dalam SATU request (max 100 range dipecah menjadi 50/chunk),
        sehingga volume panggilan turun drastis. Cache per-sheet tetap
        dipertahankan; filter diterapkan di memori dari hasil mentah.

        Return persis seperti Apps Script:
            {"rows_by_sheet": {ws: [row dicts]},
             "processed": N,
             "truncated": bool}
        """
        if not worksheets:
            return {"rows_by_sheet": {}, "processed": 0, "truncated": False}

        chunk_max = min(_READ_MANY_BATCH_MAX, 100)

        def build_rows(values: list[list[Any]]) -> list[dict[str, Any]]:
            if not values:
                return []
            header = [str(c) for c in values[0]]
            return [
                {
                    header[i]: _sanitize_cell(raw[i] if i < len(raw) else "")   # <-- DIUBAH
                    for i in range(len(header))
                }
                for raw in values[1:]
            ]

        def filter_rows(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
            if not filters:
                return rows
            return [
                r for r in rows
                if all(
                    str(r.get(k, "")).strip() == str(v or "").strip()
                    for k, v in filters.items()
                )
            ]

        def parse_rows(name: str, values: list[list[Any]]) -> list[dict[str, Any]]:
            if filters:
                return filter_rows(build_rows(values))
            rows = build_rows(values)
            self._cache_put((sid, name, "read_all"), rows)
            return rows

        rows_by_sheet: dict[str, list[dict[str, Any]]] = {}
        truncated = False
        for start in range(0, len(worksheets), chunk_max):
            chunk = [
                str(ws or "").strip()
                for ws in worksheets[start:start + chunk_max]
                if str(ws or "").strip()
            ]
            if not chunk:
                continue
            fresh: dict[str, list[dict[str, Any]]] = {}
            remaining: list[str] = []
            for name in chunk:
                if not filters:
                    cached = self._cache_get((sid, name, "read_all"))
                    if cached is not None:
                        fresh[name] = list(cached)
                        continue
                remaining.append(name)
            rows_by_sheet.update(fresh)

            if remaining:
                ranges = [f"'{name}'" for name in remaining]
                try:
                    resp = self._read_execute(
                        self._service.spreadsheets().values().batchGet(
                            spreadsheetId=sid, ranges=ranges
                        )
                    )
                except (HttpError, GatewayError) as exc:  # noqa: BLE001
                    logger.warning(
                        "READ_MANY batchGet gagal (%s) utk %d worksheet; "
                        "dilayani stale/kosong per sheet.",
                        exc, len(remaining),
                    )
                    for name in remaining:
                        stale = self._cache_get((sid, name, "read_all"), allow_stale=True)
                        if stale is not None:
                            rows_by_sheet[name] = list(stale)
                        else:
                            rows_by_sheet[name] = []
                            truncated = True
                    continue

                value_ranges = resp.get("valueRanges") or []
                by_index: dict[int, dict[str, Any]] = {}
                by_range: dict[str, dict[str, Any]] = {}
                for item in value_ranges:
                    if not isinstance(item, dict):
                        continue
                    by_range[str(item.get("range") or "")] = item
                    by_index[len(by_index)] = item
                for idx, name in enumerate(remaining):
                    item = by_range.get(f"'{name}'") or by_index.get(idx)
                    values = (item or {}).get("values") or []
                    if not values:
                        stale = self._cache_get((sid, name, "read_all"), allow_stale=True)
                        if stale is not None:
                            rows_by_sheet[name] = list(stale)
                            continue
                        rows_by_sheet[name] = []
                        truncated = True
                        continue
                    rows_by_sheet[name] = parse_rows(name, values)

        return {
            "rows_by_sheet": rows_by_sheet,
            "processed": len(rows_by_sheet),
            "truncated": truncated,
        }

    # ============================================================
    # WRITE
    # ============================================================

    def _find_row_index(
        self, sid: str, ws: str, id_column: str, record_id: str
    ) -> int:
        resp = self._execute(
            self._service.spreadsheets().values().get(
                spreadsheetId=sid, range=f"'{ws}'"
            )
        )
        values = resp.get("values") or []
        if not values:
            raise GatewayError(f"Worksheet '{ws}' kosong.")
        header = [str(c) for c in values[0]]
        if id_column not in header:
            raise GatewayError(f"Kolom '{id_column}' tidak ada di '{ws}'.")
        col = header.index(id_column)
        for idx, raw in enumerate(values[1:], start=2):
            if col < len(raw) and str(raw[col]).strip() == str(record_id).strip():
                return idx
        raise GatewayError(
            f"Record {id_column}={record_id} tidak ditemukan di '{ws}'."
        )

    def _create(
        self, sid: str, ws: str, data: dict[str, Any]
    ) -> dict[str, Any]:
        if not ws:
            raise GatewayError("worksheet wajib untuk CREATE.")
        if not isinstance(data, dict) or not data:
            raise GatewayError("data CREATE wajib dict tidak kosong.")
        header = self._headers(sid, ws)
        if not header:
            raise GatewayError(f"Worksheet '{ws}' tidak punya header.")
        row = [data.get(col, "") for col in header]
        resp = self._execute(
            self._service.spreadsheets().values().append(
                spreadsheetId=sid, range=f"'{ws}'",
                valueInputOption="USER_ENTERED",
                insertDataOption="INSERT_ROWS",
                body={"values": [row]},
            )
        )
        self._cache_invalidate(sid, ws)
        return {"ok": True, "updates": resp.get("updates", {})}

    def _update(
        self,
        sid: str,
        ws: str,
        id_column: str | None,
        record_id: str | None,
        data: dict[str, Any],
    ) -> dict[str, Any]:
        if not (ws and id_column and record_id):
            raise GatewayError("UPDATE butuh ws, id_column, record_id.")
        if not isinstance(data, dict) or not data:
            raise GatewayError("data UPDATE wajib dict tidak kosong.")
        row_idx = self._find_row_index(sid, ws, id_column, record_id)
        return self._write_cells(sid, ws, row_idx, data)

    def _update_row(
        self,
        sid: str,
        ws: str,
        row_number: Any,
        data: dict[str, Any],
    ) -> dict[str, Any]:
        """UPDATE_ROW: tulis kolom pada nomor baris eksplisit (1-based)."""
        if not ws:
            raise GatewayError("UPDATE_ROW butuh worksheet.")
        try:
            row_idx = int(row_number)
        except (TypeError, ValueError):
            raise GatewayError(
                f"UPDATE_ROW butuh row_number int, dapat: {row_number!r}"
            )
        if row_idx < 2:
            raise GatewayError(
                f"UPDATE_ROW row_number harus >= 2 (baris 1 = header), "
                f"dapat: {row_idx}"
            )
        if not isinstance(data, dict) or not data:
            raise GatewayError("data UPDATE_ROW wajib dict tidak kosong.")
        return self._write_cells(sid, ws, row_idx, data)

    def _write_cells(
        self,
        sid: str,
        ws: str,
        row_idx: int,
        data: dict[str, Any],
    ) -> dict[str, Any]:
        header = self._headers(sid, ws)
        cells = []
        for col_name, value in data.items():
            if col_name not in header:
                continue
            col_letter = _col_letter(header.index(col_name))
            cells.append({
                "range": f"'{ws}'!{col_letter}{row_idx}",
                "values": [[value]],
            })
        if not cells:
            self._cache_invalidate(sid, ws)
            return {"ok": True, "updated": 0}
        resp = self._execute(
            self._service.spreadsheets().values().batchUpdate(
                spreadsheetId=sid,
                body={"valueInputOption": "USER_ENTERED", "data": cells},
            )
        )
        self._cache_invalidate(sid, ws)
        return {
            "ok": True,
            "updated": len(cells),
            "responses": resp.get("responses", []),
        }

    def _delete(
        self,
        sid: str,
        ws: str,
        id_column: str | None,
        record_id: str | None,
    ) -> dict[str, Any]:
        if not (ws and id_column and record_id):
            raise GatewayError("DELETE butuh ws, id_column, record_id.")
        row_idx = self._find_row_index(sid, ws, id_column, record_id)
        meta = self._execute(
            self._service.spreadsheets().get(
                spreadsheetId=sid, fields="sheets.properties"
            )
        )
        sheet_id = next(
            (
                s["properties"]["sheetId"]
                for s in meta.get("sheets", [])
                if s["properties"]["title"] == ws
            ),
            None,
        )
        if sheet_id is None:
            raise GatewayError(
                f"Worksheet '{ws}' tidak ditemukan di metadata."
            )
        self._execute(
            self._service.spreadsheets().batchUpdate(
                spreadsheetId=sid,
                body={"requests": [{"deleteDimension": {"range": {
                    "sheetId": sheet_id,
                    "dimension": "ROWS",
                    "startIndex": row_idx - 1,
                    "endIndex": row_idx,
                }}}]},
            )
        )
        self._cache_invalidate(sid, ws)
        return {"ok": True, "deleted_row": row_idx}


def _col_letter(idx0: int) -> str:
    idx = idx0 + 1
    letters = ""
    while idx > 0:
        idx, rem = divmod(idx - 1, 26)
        letters = chr(65 + rem) + letters
    return letters
# /home/nitesane98/Documents/Sistadim-ERP/src/whatsapp/request_log.py
"""[FIX-WRITE-INTERACTION] Menaikkan visibilitas kegagalan tulis ke
PostgreSQL `security.*`.

[FIX-INTERACTION-ERROR-LOG]
  - `_fallback_write()` juga menulis baris ke
    `security.interaction_error_log` (tabel dideklarasikan di
    `scripts/db/002_security_tables.sql` blok ke-24, index di
    `scripts/db/005_indexes.sql`).
  - `_persist_error_to_db()` dijalankan best-effort: kegagalan
    menyimpan baris log TIDAK memblokir flow utama (hanya warning).

[FIX-REPLAY-OPTIONAL-TEXT]
  - `log_request_received` dan `log_request_processing` sekarang
    menerima `text` dengan default `""`. Alasan:
      1. `text` hanya dipakai sebagai `text or ""` pada payload SQL;
         default `""` semantik-equivalent.
      2. `log_request_final` sudah memakai `text: str = ""` — perubahan
         ini menyamakan kontrak ketiga fungsi.
      3. Menjamin `_flush_fallback_once()` berhasil mereplay entri
         yang tersimpan parsial (mis. dari versi lama atau payload
         uji), sehingga tidak menumpuk dead-letter di
         `logs/request_fallback.dead.jsonl`.
  - Perubahan additive: TIDAK mengubah signature untuk caller lama
    (argumen `text=` tetap bisa dikirim eksplisit).
"""
from __future__ import annotations

import json
import logging
import os
import random
import threading
import time
import uuid
from datetime import datetime, timezone
from typing import Any

from src.core.constants import WORKSHEETS
from src.database.connection import get_database_client as get_client

logger = logging.getLogger(__name__)

PERMANENT_ERROR_CODES = frozenset({
    "RECORD_NOT_FOUND", "FORBIDDEN", "VALIDATION_ERROR",
    "CONFIRMATION_REQUIRED",
})

# ------------------------------------------------------------------
# Counter untuk observability
# ------------------------------------------------------------------
_FALLBACK_LOCK_COUNTER = threading.Lock()
_FALLBACK_WRITE_COUNT: dict[str, int] = {
    "received": 0, "processing": 0, "final": 0,
}


def fallback_write_count() -> dict[str, int]:
    with _FALLBACK_LOCK_COUNTER:
        return dict(_FALLBACK_WRITE_COUNT)


_FALLBACK_DIR = os.getenv("APPS_SCRIPT_FALLBACK_LOG_DIR", "logs")
_FALLBACK_PATH = (
    os.getenv("APPS_SCRIPT_FALLBACK_LOG_PATH", "").strip()
    or os.path.join(_FALLBACK_DIR, "request_fallback.jsonl")
)
_FALLBACK_RETRY_INTERVAL = max(
    float(os.getenv("APPS_SCRIPT_FALLBACK_RETRY_INTERVAL", "30")), 5.0,
)
_FALLBACK_MAX_ATTEMPTS = max(
    int(os.getenv("REQUEST_FALLBACK_MAX_ATTEMPTS", "5")), 1,
)
_FALLBACK_DEAD_PATH = (
    os.getenv("REQUEST_FALLBACK_DEAD_PATH", "").strip()
    or os.path.join(
        os.getenv("APPS_SCRIPT_FALLBACK_LOG_DIR", "logs"),
        "request_fallback.dead.jsonl",
    )
)
_FALLBACK_BACKOFF_CAP = 16.0
_FALLBACK_BACKOFF_JITTER = (0.8, 1.2)
_FALLBACK_LOCK = threading.Lock()
_fallback_flusher_started = False
_fallback_flusher_lock = threading.Lock()
_REAL_THREAD = threading.Thread

_FALLBACK_REPLAY = {
    "received": "log_request_received",
    "processing": "log_request_processing",
    "final": "log_request_final",
}
_VALID_REQUEST_STATUS = {
    "RECEIVED", "PROCESSING", "SUCCESS", "FAILED", "REJECTED",
}
_TERMINAL_REQUEST_STATUS = frozenset({"SUCCESS", "FAILED", "REJECTED"})
REQUEST_STATUS_FLOW: dict[str, frozenset[str]] = {
    "RECEIVED": frozenset({"PROCESSING", "SUCCESS", "FAILED", "REJECTED"}),
    "PROCESSING": frozenset({"SUCCESS", "FAILED", "REJECTED"}),
    "SUCCESS": frozenset(),
    "FAILED": frozenset(),
    "REJECTED": frozenset(),
}


def validate_transition(current: str | None, target: str) -> str:
    value = normalize_status(target)
    if current is None:
        return value
    current_norm = normalize_status(current)
    if current_norm == value:
        return value
    if value not in REQUEST_STATUS_FLOW.get(current_norm, frozenset()):
        raise ValueError(
            f"Transisi status request tidak valid: "
            f"{current_norm} -> {value}"
        )
    return value


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _fallback_path() -> str:
    return _FALLBACK_PATH


def _fallback_dead_path() -> str:
    return _FALLBACK_DEAD_PATH


# ============================================================
# [FIX-INTERACTION-ERROR-LOG] Tulis baris ke tabel review.
# ============================================================
# Dipanggil setiap kali _fallback_write dipanggil (setelah file JSONL
# ditulis). Best-effort: kegagalan tidak boleh memblokir flow utama.
# ============================================================
def _persist_error_to_db(kind: str, payload: dict[str, Any],
                         error: str) -> None:
    """Simpan kegagalan write ke security.interaction_error_log.

    Dipakai untuk review: SELECT * FROM security.interaction_error_log
    WHERE status='PENDING' ORDER BY created_at ASC.

    Tidak raise; hanya log warning bila gagal (agar file JSONL tetap
    jadi jaring pengaman terakhir).
    """
    try:
        from sqlalchemy import text
        from src.database.connection import pg_engine

        payload_json = json.dumps(payload or {}, default=str)
        if len(payload_json) > 8000:
            payload_json = payload_json[:8000]

        request_id = str(payload.get("request_id") or "").strip() or None
        user_id = str(payload.get("user_id") or "").strip() or None
        sender = str(
            payload.get("sender_phone")
            or payload.get("sender")
            or ""
        ).strip() or None
        module = str(payload.get("module") or "").strip() or None
        action = str(payload.get("action") or "").strip() or None

        err_text = str(error or "")
        err_upper = err_text.upper()
        if any(code in err_upper for code in PERMANENT_ERROR_CODES):
            error_class = "PERMANENT"
        elif "TIMEOUT" in err_upper or "CONNECTION" in err_upper:
            error_class = "TRANSIENT"
        else:
            error_class = "UNKNOWN"

        with pg_engine.begin() as conn:
            conn.execute(text("""
                INSERT INTO security.interaction_error_log
                    (kind, request_id, user_id, sender_phone,
                     module, action, error_class, error_message,
                     payload, retry_count, status, created_at)
                VALUES
                    (:kind, :rid, :uid, :phone,
                     :module, :action, :eclass, :emsg,
                     CAST(:payload AS JSONB), 0, 'PENDING', now())
            """), {
                "kind": kind,
                "rid": request_id,
                "uid": user_id,
                "phone": sender,
                "module": module,
                "action": action,
                "eclass": error_class,
                "emsg": err_text[:2000],
                "payload": payload_json,
            })
    except Exception as exc:  # noqa: BLE001
        logger.warning(
            "Gagal menulis ke security.interaction_error_log "
            "kind=%s request_id=%s: %s",
            kind, payload.get("request_id"), exc,
        )

# ============================================================
# [FIX-INTERACTION-ERROR-LOG] Public wrapper untuk merekam error
# interaksi yang TIDAK melalui jalur `_fallback_write` (mis. webhook
# ditolak 401 sebelum worker enqueue). Tidak menulis JSONL — hanya
# tabel review.
# ============================================================
def record_interaction_error(
    kind: str,
    *,
    request_id: str = "",
    user_id: str = "",
    sender_phone: str = "",
    module: str = "",
    action: str = "",
    error: str = "",
    payload: dict[str, Any] | None = None,
) -> None:
    """Rekam satu baris kegagalan interaksi ke
    `security.interaction_error_log` (best-effort).

    Berbeda dari `_fallback_write`:
      - TIDAK menulis file JSONL (file itu hanya untuk kegagalan
        write ke DB yang butuh replay otomatis).
      - Hanya menulis baris review.

    Dipakai oleh `api/routes/whatsapp_live.py` untuk mencatat webhook
    yang ditolak sebelum masuk ke pipeline.
    """
    enriched = {
        "request_id": str(request_id or "").strip(),
        "user_id": str(user_id or "").strip(),
        "sender_phone": str(sender_phone or "").strip(),
        "module": str(module or "").strip(),
        "action": str(action or "").strip(),
    }
    if payload:
        enriched.update(payload)
    _persist_error_to_db(kind, enriched, error)


# Tambahkan ke __all__ (di bagian akhir file):
# "record_interaction_error",

def _fallback_write(kind: str, payload: dict[str, Any], error: str) -> None:
    entry = {
        "ts": _now(),
        "kind": kind,
        "payload": payload or {},
        "error": str(error or "")[:500],
    }
    line = json.dumps(entry, ensure_ascii=False)
    try:
        directory = os.path.dirname(_fallback_path()) or "."
        os.makedirs(directory, exist_ok=True)
        with _FALLBACK_LOCK:
            with open(_fallback_path(), "a", encoding="utf-8") as handle:
                handle.write(line + "\n")
    except Exception as exc:
        logger.exception(
            "gagal menulis fallback log ke %s: %s", _fallback_path(), exc,
        )

    # [FIX-INTERACTION-ERROR-LOG] Tulis juga ke tabel review.
    _persist_error_to_db(kind, payload, error)

    with _FALLBACK_LOCK_COUNTER:
        _FALLBACK_WRITE_COUNT[kind] = _FALLBACK_WRITE_COUNT.get(kind, 0) + 1
    _ensure_background_flusher()


def _read_fallback_lines() -> list[str]:
    try:
        with _FALLBACK_LOCK:
            with open(_fallback_path(), "r", encoding="utf-8") as handle:
                return [ln for ln in (line.strip() for line in handle) if ln]
    except FileNotFoundError:
        return []
    except Exception as exc:
        logger.warning(
            "Gagal membaca fallback log %s: %s", _fallback_path(), exc,
        )
        return []


def _rewrite_fallback(lines: list[str]) -> None:
    try:
        directory = os.path.dirname(_fallback_path()) or "."
        os.makedirs(directory, exist_ok=True)
        tmp_path = _fallback_path() + ".tmp"
        with open(tmp_path, "w", encoding="utf-8") as handle:
            for line in lines:
                handle.write(line + "\n")
        os.replace(tmp_path, _fallback_path())
    except Exception as exc:
        logger.warning(
            "FIX: gagal rewrite fallback log %s: %s", _fallback_path(), exc,
        )


def _ensure_background_flusher() -> None:
    global _fallback_flusher_started
    with _fallback_flusher_lock:
        if _fallback_flusher_started:
            return
        if threading.Thread is not _REAL_THREAD:
            return
        _fallback_flusher_started = True
        worker = threading.Thread(
            target=_fallback_flush_loop,
            name="request-fallback-flusher",
            daemon=True,
        )
        worker.start()


def _fallback_flush_loop() -> None:
    while True:
        try:
            _flush_fallback_once()
        except Exception as exc:
            logger.warning("Sinkronisasi fallback gagal: %s", exc)
        time.sleep(_FALLBACK_RETRY_INTERVAL)


def _append_dead(entries: list[dict[str, Any]]) -> None:
    if not entries:
        return
    try:
        directory = os.path.dirname(_fallback_dead_path()) or "."
        os.makedirs(directory, exist_ok=True)
        with _FALLBACK_LOCK:
            with open(_fallback_dead_path(), "a", encoding="utf-8") as handle:
                for entry in entries:
                    entry.setdefault("ts", _now())
                    handle.write(json.dumps(entry, ensure_ascii=False) + "\n")
    except Exception as exc:
        logger.exception(
            "FIX: gagal menulis dead-letter fallback ke %s: %s",
            _fallback_dead_path(), exc,
        )


def _backoff_seconds(attempts: int) -> float:
    base = _FALLBACK_RETRY_INTERVAL
    delay = base * (2 ** max(int(attempts) - 1, 0))
    delay = min(delay, base * _FALLBACK_BACKOFF_CAP)
    delay *= random.uniform(*_FALLBACK_BACKOFF_JITTER)
    return max(1.0, delay)


def _permanent_code(exc: Exception) -> str | None:
    code = str(getattr(exc, "code", "") or "").strip().upper()
    if code in PERMANENT_ERROR_CODES:
        return code
    return None


def _flush_fallback_once() -> None:
    lines = _read_fallback_lines()
    if not lines:
        return
    try:
        get_client().health()
    except Exception:
        return

    now = time.time()
    kept: list[str] = []
    dead: list[dict[str, Any]] = []
    changed = False
    for line in lines:
        try:
            entry = json.loads(line)
        except (ValueError, TypeError):
            kept.append(line)
            continue
        if not isinstance(entry, dict):
            kept.append(line)
            continue
        fn_name = _FALLBACK_REPLAY.get(str(entry.get("kind") or ""))
        fn = globals().get(fn_name) if fn_name else None
        if fn is None or not isinstance(entry.get("payload"), dict):
            kept.append(line)
            continue

        try:
            next_at = float(entry.get("next_retry_at") or 0)
        except (TypeError, ValueError):
            next_at = 0.0
        if next_at > now:
            kept.append(line)
            continue

        attempts = int(entry.get("attempts") or 0)
        try:
            fn(**entry["payload"])
            changed = True
        except Exception as exc:
            code = _permanent_code(exc)
            attempts += 1
            if code is not None:
                entry["attempts"] = attempts
                entry["dead_reason"] = f"permanent:{code}"
                dead.append(entry)
                changed = True
                logger.warning(
                    "Replay fallback %s error permanen (%s) -> dead-letter: %s",
                    fn_name, code, str(exc)[:200],
                )
            elif attempts >= _FALLBACK_MAX_ATTEMPTS:
                entry["attempts"] = attempts
                entry["dead_reason"] = f"max_attempts:{attempts}"
                dead.append(entry)
                changed = True
                logger.warning(
                    "Replay fallback %s melebihi max attempts=%d -> "
                    "dead-letter: %s",
                    fn_name, attempts, str(exc)[:200],
                )
            else:
                entry["attempts"] = attempts
                entry["error"] = str(exc)[:500]
                entry["next_retry_at"] = now + _backoff_seconds(attempts)
                kept.append(json.dumps(entry, ensure_ascii=False))
                changed = True
                logger.warning(
                    "Replay fallback %s gagal (attempt %d/%d); "
                    "retry dalam %.0fs: %s",
                    fn_name, attempts, _FALLBACK_MAX_ATTEMPTS,
                    _backoff_seconds(attempts), str(exc)[:300],
                )

    if dead:
        _append_dead(dead)

    if changed:
        with _FALLBACK_LOCK:
            try:
                with open(_fallback_path(), "r", encoding="utf-8") as handle:
                    current = [
                        ln for ln in (line.strip() for line in handle) if ln
                    ]
            except FileNotFoundError:
                current = []
            appended = current[len(lines):]
            _rewrite_fallback(kept + appended)


def _request(operation: str, worksheet: str, **kwargs: Any) -> Any:
    return get_client().request(
        operation, worksheet, source="A", worksheet=worksheet,
        request_id=_extract_request_id(kwargs),
        is_logging=True,
        **kwargs,
    )


def _extract_request_id(kwargs: dict[str, Any]) -> str | None:
    if kwargs.get("request_id"):
        return str(kwargs["request_id"])
    record_id = kwargs.get("record_id")
    if record_id:
        return str(record_id)
    data = kwargs.get("data")
    if isinstance(data, dict) and data.get("request_id"):
        return str(data["request_id"])
    filters = kwargs.get("filters")
    if isinstance(filters, dict) and filters.get("request_id"):
        return str(filters["request_id"])
    return None


def normalize_status(status: str | None) -> str:
    value = str(status or "").strip().upper()
    if not value:
        return "SUCCESS"
    if value not in _VALID_REQUEST_STATUS:
        raise ValueError(f"Status request tidak valid: {value}")
    return value


def log_chat_received(*, request_id: str, sender_phone: str,
                      message_id: str, text: str) -> None:
    if not request_id:
        return
    _request("CREATE", WORKSHEETS["chat_log"], data={
        "chat_log_id": str(uuid.uuid4()), "timestamp": _now(), "user_id": "",
        "nomor_whatsapp": sender_phone or "", "direction": "IN",
        "message_id": message_id or "", "message_type": "text",
        "message_text": text or "", "request_id": request_id,
        "status": "RECEIVED", "created_at": _now(),
    })


# [FIX-REPLAY-OPTIONAL-TEXT] `text` default "" agar replay payload
# parsial berhasil; konsisten dengan log_request_final.
def log_request_received(*, request_id: str, sender_phone: str,
                         text: str = "",
                         message_id: str = "", user_id: str = "",
                         module: str = "", action: str = "") -> None:
    if not request_id:
        return
    now = _now()
    _request("CREATE", WORKSHEETS["permintaan"], data={
        "request_id": request_id, "timestamp": now, "user_id": user_id or "",
        "nomor_whatsapp": sender_phone or "", "request_type": "WHATSAPP",
        "module": module or "", "action": action or "", "payload": text or "",
        "status": "RECEIVED", "response_id": "", "error_message": "",
        "created_at": now, "updated_at": now,
    })
    log_chat_received(
        request_id=request_id, sender_phone=sender_phone,
        message_id=message_id, text=text,
    )


def _read_current_status(request_id: str) -> str | None:
    try:
        result = _request(
            "READ", WORKSHEETS["permintaan"],
            filters={"request_id": request_id},
        )
    except Exception as exc:
        logger.warning(
            "Lookup status request gagal; transisi diproses tanpa guard "
            "request_id=%s: %s", request_id, exc,
        )
        return None
    rows = result.get("rows", []) if isinstance(result, dict) else result
    if not isinstance(rows, list) or not rows:
        return None
    current = str(dict(rows[0]).get("status") or "").strip().upper()
    return current or None


def update_request_status(*, request_id: str, status: str,
                          sender_phone: str = "", user_id: str = "",
                          module: str = "", action: str = "",
                          text: str = "", error: str = "",
                          response_id: str = "") -> None:
    if not request_id:
        return
    value = normalize_status(status)
    current = _read_current_status(request_id)
    try:
        value = validate_transition(current, value)
    except ValueError:
        logger.warning(
            "Transisi status request ditolak request_id=%s: %s -> %s",
            request_id, current or "?", value,
        )
        return
    _request("UPDATE", WORKSHEETS["permintaan"], id_column="request_id",
             record_id=request_id, data={
                 "status": value, "user_id": user_id or "",
                 "nomor_whatsapp": sender_phone or "",
                 "request_type": "WHATSAPP",
                 "module": module or "", "action": action or "",
                 "payload": text or "",
                 "response_id": response_id or "",
                 "error_message": error or "",
                 "updated_at": _now(),
             })


# [FIX-REPLAY-OPTIONAL-TEXT] `text` default "" agar replay payload
# parsial berhasil.
def log_request_processing(*, request_id: str, sender_phone: str,
                           text: str = "", user_id: str = "",
                           module: str = "", action: str = "") -> None:
    update_request_status(
        request_id=request_id, status="PROCESSING",
        sender_phone=sender_phone, user_id=user_id,
        module=module, action=action, text=text,
    )


def log_request_final(*, request_id: str, sender_phone: str,
                      user_id: str = "", module: str = "",
                      action: str = "", status: str = "SUCCESS",
                      text: str = "", response_text: str = "",
                      error: str = "", output_status: str | None = None) -> None:
    value = normalize_status(status)
    output_id = str(uuid.uuid4())
    _request("CREATE", WORKSHEETS["keluaran"], data={
        "output_id": output_id, "request_id": request_id,
        "user_id": user_id or "", "output_type": "WHATSAPP",
        "format_code": "TEXT_V1", "content": response_text or "",
        "status": normalize_status(output_status or value),
        "created_at": _now(),
    })
    _request("CREATE", WORKSHEETS["chat_log"], data={
        "chat_log_id": str(uuid.uuid4()), "timestamp": _now(),
        "user_id": user_id or "", "nomor_whatsapp": sender_phone or "",
        "direction": "OUT", "message_id": "", "message_type": "text",
        "message_text": response_text or "", "request_id": request_id,
        "status": value, "created_at": _now(),
    })
    update_request_status(
        request_id=request_id, status=value,
        sender_phone=sender_phone, user_id=user_id,
        module=module, action=action, text=text,
        error=error, response_id=output_id,
    )


def find_successful_request(request_id: str) -> dict[str, Any] | None:
    if not request_id:
        return None
    result = _request("READ", WORKSHEETS["permintaan"],
                      filters={"request_id": request_id, "status": "SUCCESS"})
    rows = result.get("rows", []) if isinstance(result, dict) else result
    if not isinstance(rows, list):
        raise ValueError("Respons lookup dB_request tidak valid.")
    if not rows:
        return None
    return _with_response_text(dict(rows[0]), request_id)


def find_request(request_id: str) -> dict[str, Any] | None:
    if not request_id:
        return None
    result = _request("READ", WORKSHEETS["permintaan"],
                      filters={"request_id": request_id})
    rows = result.get("rows", []) if isinstance(result, dict) else result
    if not isinstance(rows, list):
        raise ValueError("Respons lookup dB_request tidak valid.")
    if not rows:
        return None
    row = dict(rows[0])
    if str(row.get("status") or "").strip().upper() == "SUCCESS":
        return _with_response_text(row, request_id)
    return row


def _with_response_text(result_row: dict[str, Any], request_id: str) -> dict[str, Any]:
    response_id = str(result_row.get("response_id") or "").strip()
    if response_id:
        output = _request(
            "READ",
            WORKSHEETS["keluaran"],
            filters={"output_id": response_id, "request_id": request_id},
        )
        output_rows = output.get("rows", []) if isinstance(output, dict) else output
        if isinstance(output_rows, list) and output_rows:
            result_row["response_text"] = output_rows[0].get("content", "")
    return result_row


def log_trace(*, request_id: str, sender_phone: str, user_id: str = "",
              module: str = "", action: str = "", status: str = "SUCCESS",
              text: str = "", response_text: str = "", error: str = "",
              output_status: str | None = None) -> None:
    if not request_id:
        return
    value = normalize_status(status)
    now = _now()
    _request("CREATE", WORKSHEETS["permintaan"], data={
        "request_id": request_id, "timestamp": now, "user_id": user_id or "",
        "nomor_whatsapp": sender_phone or "", "request_type": "WHATSAPP",
        "module": module or "", "action": action or "",
        "payload": text or "", "status": value, "response_id": "",
        "error_message": error or "",
        "created_at": now, "updated_at": now,
    })
    _request("CREATE", WORKSHEETS["keluaran"], data={
        "output_id": str(uuid.uuid4()), "request_id": request_id,
        "user_id": user_id or "", "output_type": "WHATSAPP",
        "format_code": "TEXT_V1", "content": response_text or "",
        "status": normalize_status(output_status or value),
        "created_at": _now(),
    })
    _request("CREATE", WORKSHEETS["chat_log"], data={
        "chat_log_id": str(uuid.uuid4()), "timestamp": _now(),
        "user_id": user_id or "", "nomor_whatsapp": sender_phone or "",
        "direction": "OUT", "message_id": "", "message_type": "text",
        "message_text": response_text or "", "request_id": request_id,
        "status": value, "created_at": _now(),
    })


def enqueue_request_received(**kwargs: Any) -> None:
    _ensure_background_flusher()
    try:
        log_request_received(**kwargs)
    except Exception as exc:
        logger.error(
            "WRITE-INTERACTION GAGAL 'received' request_id=%s "
            "(fallback file + interaction_error_log): %s",
            kwargs.get("request_id"), str(exc)[:300],
            exc_info=True,
        )
        _fallback_write("received", dict(kwargs), str(exc))


def enqueue_request_processing(**kwargs: Any) -> None:
    _ensure_background_flusher()
    try:
        log_request_processing(**kwargs)
    except Exception as exc:
        logger.error(
            "WRITE-INTERACTION GAGAL 'processing' request_id=%s "
            "(fallback file + interaction_error_log): %s",
            kwargs.get("request_id"), str(exc)[:300],
            exc_info=True,
        )
        _fallback_write("processing", dict(kwargs), str(exc))


def enqueue_request_final(**kwargs: Any) -> None:
    _ensure_background_flusher()
    try:
        log_request_final(**kwargs)
    except Exception as exc:
        logger.error(
            "WRITE-INTERACTION GAGAL 'final' request_id=%s "
            "(fallback file + interaction_error_log): %s",
            kwargs.get("request_id"), str(exc)[:300],
            exc_info=True,
        )
        _fallback_write("final", dict(kwargs), str(exc))

__all__ = [
    "REQUEST_STATUS_FLOW",
    "PERMANENT_ERROR_CODES",
    "fallback_write_count",
    "validate_transition",
    "normalize_status",
    "log_chat_received",
    "log_request_received",
    "log_request_processing",
    "log_request_final",
    "log_trace",
    "find_request",
    "find_successful_request",
    "enqueue_request_received",
    "enqueue_request_processing",
    "enqueue_request_final",
    "record_interaction_error",
]
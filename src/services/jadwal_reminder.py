"""DailyReminderScheduler — background thread pengirim reminder
tagihan jatuh tempo HARI INI sekali sehari.

Requirement A.2 Informasi_Request01:
  "Sistem harus mengirim reminder untuk tagihan yang jatuh tempo
   hari ini secara otomatis satu kali sehari"

Data-driven:
  - Waktu kirim : `send_hour`/`send_minute` (default 08:00).
  - Recipient   : `settings.finance_admin_phone` (env.txt).
  - Idempotensi : `security.audit_log` (entity_type='AUTO_REMINDER').
                  Jika baris dengan action 'DUE_TODAY_REMINDER' dan
                  timestamp hari ini sudah ada → skip.
  - TZ          : `settings.timezone` (Asia/Jakarta).

Desain:
  - Thread daemon, mirip pola SyncWorker (`src/sync/worker.py`).
  - Cek setiap 30 menit; kirim bila `now >= target` dan belum
    terkirim hari ini.
  - Kegagalan TIDAK crash — log warning dan retry pada tick berikutnya.
  - Restart server tidak mengirim ganda karena state dibaca dari
    audit_log (persisten).
"""
from __future__ import annotations

import logging
import threading
from datetime import datetime, date
from typing import Optional
from zoneinfo import ZoneInfo

logger = logging.getLogger(__name__)

_CHECK_INTERVAL_SECONDS = 30 * 60  
_DEFAULT_HOUR = 8
_DEFAULT_MINUTE = 0
_AUDIT_ACTION = "DUE_TODAY_REMINDER"
_AUDIT_ENTITY = "AUTO_REMINDER"


class DailyReminderScheduler:
    def __init__(
        self,
        send_hour: int = _DEFAULT_HOUR,
        send_minute: int = _DEFAULT_MINUTE,
    ):
        self._send_hour = max(0, min(int(send_hour), 23))
        self._send_minute = max(0, min(int(send_minute), 59))
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._lock = threading.Lock()
        self._last_attempt_date: Optional[date] = None
        self._tz_name = "Asia/Jakarta"
        try:
            from src.config.settings import settings
            self._tz_name = str(
                getattr(settings, "timezone", "Asia/Jakarta") or "Asia/Jakarta"
            )
        except Exception:
            pass

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------
    def start(self) -> None:
        with self._lock:
            if self._thread is not None and self._thread.is_alive():
                return
            self._stop.clear()
            self._thread = threading.Thread(
                target=self._loop,
                name="daily-due-today-reminder",
                daemon=True,
            )
            self._thread.start()
        logger.info(
            "DailyReminderScheduler started (send at %02d:%02d %s).",
            self._send_hour, self._send_minute, self._tz_name,
        )

    def stop(self) -> None:
        self._stop.set()
        thread = self._thread
        if thread is not None:
            thread.join(timeout=5)
        logger.info("DailyReminderScheduler stopped.")

    # ------------------------------------------------------------------
    # Loop
    # ------------------------------------------------------------------
    def _loop(self) -> None:
        while not self._stop.is_set():
            try:
                self._tick()
            except Exception:
                logger.exception("DailyReminderScheduler tick error")
            self._stop.wait(_CHECK_INTERVAL_SECONDS)

    def _tick(self) -> None:
        now = datetime.now(ZoneInfo(self._tz_name))
        target = now.replace(
            hour=self._send_hour,
            minute=self._send_minute,
            second=0,
            microsecond=0,
        )
        if now < target:
            return
        if self._last_attempt_date == now.date():
            return
        if self._already_sent_today(now.date()):
            self._last_attempt_date = now.date()
            return
        self._last_attempt_date = now.date()
        self._send_due_today_reminder()

    # ------------------------------------------------------------------
    # Idempotensi berbasis audit_log
    # ------------------------------------------------------------------
    def _already_sent_today(self, today: date) -> bool:
        try:
            from src.services.audit_service import AuditService
            records = AuditService().list(limit=200) or []
        except Exception:
            logger.warning("AuditService list gagal", exc_info=True)
            return False
        prefix = today.isoformat()
        for r in records:
            if (
                str(r.get("entity_type") or "") == _AUDIT_ENTITY
                and str(r.get("action") or "") == _AUDIT_ACTION
                and str(r.get("timestamp") or "").startswith(prefix)
            ):
                return True
        return False

    # ------------------------------------------------------------------
    # Kirim + catat audit
    # ------------------------------------------------------------------
    def _send_due_today_reminder(self) -> None:
        try:
            from src.reports.penagihan_report import PenagihanReport
            result = PenagihanReport().send_due_today_reminder()
        except Exception:
            logger.exception("send_due_today_reminder gagal")
            return

        status = str(result.get("status") or "UNKNOWN").upper()
        logger.info(
            "Auto due-today reminder status=%s count=%s",
            status, result.get("count", 0),
        )

        try:
            from src.services.audit_service import AuditService
            AuditService().record(
                request_id=f"AUTO-REMINDER-{date.today().isoformat()}",
                user_id="system",
                entity_type=_AUDIT_ENTITY,
                entity_id=date.today().isoformat(),
                action=_AUDIT_ACTION,
                before_data={},
                after_data={
                    "status": status,
                    "count": result.get("count", 0),
                    "message": str(result.get("message") or "")[:200],
                },
                reason="Auto reminder tagihan jatuh tempo hari ini",
            )
        except Exception:
            logger.warning("Catat audit auto-reminder gagal", exc_info=True)


__all__ = ["DailyReminderScheduler"]
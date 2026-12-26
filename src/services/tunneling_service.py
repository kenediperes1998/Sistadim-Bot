# /home/nitesane98/Documents/Sistadim-ERP/src/services/tunneling_service.py
"""Tunneling Service — PULL Spreadsheet B → staging_master + PUSH
kolom J (PEMBAYARAN) dari staging_master → Spreadsheet B.

[KONSEP-PUSH-KOLOM-J] Implementasi sesuai konsep_push_pembayaran_kolom_J.txt:
  - SINGLE-CELL   : update_cell(sheet, row, "J", nilai) — HANYA 1 sel (§3.2)
  - TYPED-VALUE   : nilai di-parse via parse_number → int/float (§4)
  - IDENTITY      : cari baris via (TANGGAL, AGEN) — 0/>1 match = DEAD (§5)
  - IDEMPOTENT    : baca dulu → skip jika sudah sama → tulis → verifikasi (§6)
  - ORDERED       : push dulu → cek outbox → pull (skip saat push aktif) (§7)
  - ANTI-LOOP     : pull SET LOCAL sync.origin='SHEETS' — tidak berubah (§8)

[FIX-DEAD-PUSH-RECOVERY] Penambahan pada file ini:
  - `recover_dead_pembayaran()`   : reset DEAD → PENDING (retryable)
  - `dead_count_pembayaran()`     : hitung baris DEAD (read-only)
  - `status()["dead_pushes"]`     : observability DEAD di snapshot

Alasan data-driven (C.1):
  * Target filter `payload->>'_push_target' = _PUSH_TARGET` adalah
    konstanta yang sudah ada — bukan asumsi baru.
  * Insert/UPDATE tidak menyentuh kolom/tabel di luar sync.outbox.
  * Tidak ada perubahan pada `push_pembayaran()` maupun `_loop()`
    (menghindari efek samping ke alur push/pull existing).

Tidak menyentuh kolom formula lain (G, I, K, L, M, N, O) — CONSTRAINT C.1.
Tidak menambah file/tabel SQL baru — CONSTRAINT C.4.
"""
from __future__ import annotations

import logging
import os
import threading
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import text

from src.database.connection import pg_engine
from src.services.derivasi import parse_date_loose, parse_number

logger = logging.getLogger(__name__)

_DEFAULT_INTERVAL_SECONDS: int = int(
    os.getenv("TUNNELING_PULL_INTERVAL_SECONDS")
    or os.getenv("SYNC_PULL_INTERVAL_SECONDS")
    or "60"
)
_DEFAULT_STARTUP_DELAY_SECONDS: int = int(
    os.getenv("TUNNELING_STARTUP_DELAY_SECONDS", "5")
)

_MIN_INTERVAL_SECONDS: int = 10
_PUSH_TARGET = "pembayaran_column_J"
_STALE_INFLIGHT_SECONDS: int = 300

_MAX_PUSH_TRIES = 5
_BACKOFF_SCHEDULE_S: tuple[int, ...] = (30, 60, 120, 240)


class _PermanentPushError(Exception):
    """Raised untuk error PERMANENT (Bagian 9.1).

    Error ini TIDAK diretry; caller menandai outbox sebagai DEAD.
    """


class TunnelingService:
    """Background puller Spreadsheet B → staging_master + pusher kolom J."""

    def __init__(
        self,
        interval_seconds: int | None = None,
        startup_delay_seconds: int | None = None,
    ):
        self._interval = max(
            int(
                interval_seconds
                if interval_seconds is not None
                else _DEFAULT_INTERVAL_SECONDS
            ),
            _MIN_INTERVAL_SECONDS,
        )
        self._startup_delay = max(
            int(
                startup_delay_seconds
                if startup_delay_seconds is not None
                else _DEFAULT_STARTUP_DELAY_SECONDS
            ),
            0,
        )
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._lock = threading.Lock()
        self._engine: Any = None
        self._enabled = False

        # Pull state
        self._last_run_at: datetime | None = None
        self._last_result: dict[str, Any] | None = None
        self._last_error: str | None = None

        # Push state
        self._last_push_at: datetime | None = None
        self._last_push_result: dict[str, Any] | None = None
        self._last_push_error: str | None = None

        self._total_runs = 0
        self._total_failed = 0
        self._total_pushes = 0

    # ------------------------------------------------------------------
    # Engine / Sheets client
    # ------------------------------------------------------------------
    def _get_engine(self) -> Any:
        if self._engine is not None:
            return self._engine

        from src.database.connection import pg_engine as _pg
        from src.sync.config import SOURCE_TO_ID, validate_credentials
        from src.sync.idempotency import IdempotencyStore
        from src.sync.outbox import OutboxRepository
        from src.sync.sheets_client import SheetsClient
        from src.sync.upsert_engine import UpsertEngine

        validate_credentials()
        clients: dict[str, SheetsClient] = {}
        for src, sid in SOURCE_TO_ID.items():
            if sid:
                clients[src] = SheetsClient(sid)
        if "B" not in clients:
            raise RuntimeError(
                "SPREADSHEET_B_ID belum dikonfigurasi."
            )
        self._engine = UpsertEngine(
            _pg,
            clients,
            IdempotencyStore(_pg),
            OutboxRepository(_pg),
        )
        return self._engine

    # ------------------------------------------------------------------
    # Public: pull_once (tidak berubah)
    # ------------------------------------------------------------------
    def pull_once(self) -> dict[str, Any]:
        self._last_run_at = datetime.now(timezone.utc)
        try:
            engine = self._get_engine()
        except Exception as exc:  # noqa: BLE001
            self._last_error = str(exc)[:500]
            self._last_result = {
                "status": "ERROR",
                "error": self._last_error,
                "at": self._last_run_at.isoformat(),
            }
            self._total_runs += 1
            self._total_failed += 1
            logger.warning("TunnelingService: engine tidak dapat dibuat: %s", exc)
            return self._last_result

        try:
            pre = len(engine.anomalies)
            changed = engine.pull_source("B")
            new_anomalies = engine.anomalies[pre:]
            self._last_result = {
                "status": "SUCCESS",
                "changed": int(changed or 0),
                "anomalies": list(new_anomalies),
                "at": self._last_run_at.isoformat(),
            }
            self._last_error = None
            self._total_runs += 1
            logger.info(
                "TunnelingService: PULL B selesai — %d baris berubah%s.",
                int(changed or 0),
                (
                    f" ({len(new_anomalies)} anomali)"
                    if new_anomalies else ""
                ),
            )
            return self._last_result
        except Exception as exc:  # noqa: BLE001
            self._last_error = str(exc)[:500]
            self._last_result = {
                "status": "ERROR",
                "error": self._last_error,
                "at": self._last_run_at.isoformat(),
            }
            self._total_runs += 1
            self._total_failed += 1
            logger.exception("TunnelingService: PULL B gagal: %s", exc)
            return self._last_result

    # ------------------------------------------------------------------
    # Public: push_pembayaran (tidak berubah)
    # ------------------------------------------------------------------
    def push_pembayaran(self) -> dict[str, Any]:
        self._last_push_at = datetime.now(timezone.utc)
        if not self._enabled:
            try:
                self._get_engine()
                self._enabled = True
            except Exception as exc:  # noqa: BLE001
                self._last_push_error = str(exc)[:500]
                return {
                    "status": "DISABLED",
                    "error": self._last_push_error,
                }

        try:
            engine = self._get_engine()
        except Exception as exc:  # noqa: BLE001
            self._last_push_error = str(exc)[:500]
            return {"status": "ERROR", "error": self._last_push_error}
        
        sheets_client_b = engine.sheets.get("B")
        if sheets_client_b is None:
            self._last_push_error = "Sheets B client tidak tersedia."
            return {"status": "ERROR", "error": self._last_push_error}
        
        try:
            with pg_engine.begin() as conn:
                res = conn.execute(text("""
                    UPDATE sync.outbox SET status='PENDING', updated_at=now()
                     WHERE status='IN_FLIGHT'
                       AND updated_at < now() - make_interval(secs => :ttl)
                       AND payload->>'_push_target' = :target
                """), {
                    "ttl": _STALE_INFLIGHT_SECONDS,
                    "target": _PUSH_TARGET,
                })
                requeued = int(res.rowcount or 0)
            if requeued:
                logger.warning(
                    "push_pembayaran: %d IN_FLIGHT stale dikembalikan "
                    "ke PENDING (TTL=%ds).",
                    requeued, _STALE_INFLIGHT_SECONDS,
                )
        except Exception as exc:  # noqa: BLE001
            logger.warning(
                "push_pembayaran: requeue IN_FLIGHT stale gagal: %s", exc,
            )

        # ---- 1. Klaim batch outbox ----
        try:
            with pg_engine.begin() as conn:
                rows = conn.execute(text("""
                    WITH picked AS (
                        SELECT id FROM sync.outbox
                        WHERE status IN ('PENDING','FAILED')
                          AND next_try_at <= now()
                          AND tries < :max_tries
                          AND schema_name = 'transaksi'
                          AND table_name  = 'staging_master'
                          AND payload->>'_push_target' = :target
                        ORDER BY created_at
                        FOR UPDATE SKIP LOCKED
                        LIMIT 50
                    )
                    UPDATE sync.outbox o
                       SET status    = 'IN_FLIGHT',
                           tries     = o.tries + 1,
                           updated_at = now()
                      FROM picked
                     WHERE o.id = picked.id
                     RETURNING o.id, o.key_json, o.payload, o.tries
                """), {
                    "target": _PUSH_TARGET,
                    "max_tries": _MAX_PUSH_TRIES,
                }).fetchall()
        except Exception as exc:  # noqa: BLE001
            self._last_push_error = str(exc)[:500]
            logger.warning("push_pembayaran: klaim outbox gagal: %s", exc)
            return {"status": "ERROR", "error": self._last_push_error}
        
        if not rows:
            self._last_push_result = {"pushed": 0, "failed": 0}
            self._last_push_error = None
            logger.info(
                "TunnelingService: PUSH pembayaran — 0 baris pending "
                "untuk _push_target=%r.",
                _PUSH_TARGET,
            )
            return {"status": "SUCCESS", **self._last_push_result}

        # ---- 2. Proses per entri ----
        cache: dict[str, dict[str, Any]] = {}
        pushed = 0
        failed = 0

        for entry in rows:
            entry_id, key_json, payload, tries = entry
            try:
                outcome = self._process_pembayaran_entry(
                    entry_id=int(entry_id),
                    payload=dict(payload or {}),
                    sheets_client=sheets_client_b,
                    cache=cache,
                )
                if outcome == "done":
                    self._mark_outbox_done(int(entry_id))
                    pushed += 1
            except _PermanentPushError as exc:
                # §9.1: PERMANENT → DEAD (tanpa retry)
                failed += 1
                self._mark_outbox_failed(
                    int(entry_id), str(exc), tries=int(tries), dead=True,
                )
                logger.warning(
                    "push_pembayaran entry=%s PERMANENT→DEAD: %s",
                    entry_id, str(exc)[:200],
                )
            except Exception as exc:  # noqa: BLE001
                # §9.1: TRANSIENT → retry + backoff (§9.2)
                failed += 1
                dead = int(tries) >= _MAX_PUSH_TRIES
                self._mark_outbox_failed(
                    int(entry_id), str(exc), tries=int(tries), dead=dead,
                )
                logger.warning(
                    "push_pembayaran entry=%s %s: %s",
                    entry_id, "DEAD" if dead else "RETRY",
                    str(exc)[:200],
                )

        self._last_push_result = {"pushed": pushed, "failed": failed}
        self._last_push_error = None
        self._total_pushes += pushed
        logger.info(
            "TunnelingService: PUSH pembayaran selesai — "
            "pushed=%d failed=%d.", pushed, failed,
        )
        return {"status": "SUCCESS", **self._last_push_result}

    def recover_dead_pembayaran(self) -> dict[str, Any]:
        try:
            with pg_engine.begin() as conn:
                res = conn.execute(text("""
                    UPDATE sync.outbox
                       SET status      = 'PENDING',
                           tries       = 0,
                           next_try_at = now(),
                           updated_at  = now()
                     WHERE status = 'DEAD'
                       AND payload->>'_push_target' = :target
                """), {"target": _PUSH_TARGET})
                recovered = int(res.rowcount or 0)
            logger.info(
                "recover_dead_pembayaran: %d baris DEAD → PENDING "
                "(target=%r).",
                recovered, _PUSH_TARGET,
            )
            return {"status": "SUCCESS", "recovered": recovered}
        except Exception as exc:  # noqa: BLE001
            logger.warning("recover_dead_pembayaran gagal: %s", exc)
            return {
                "status": "ERROR",
                "error": str(exc)[:500],
                "recovered": 0,
            }

    def dead_count_pembayaran(self) -> int:
        try:
            with pg_engine.connect() as conn:
                return int(conn.execute(text("""
                    SELECT count(*) FROM sync.outbox
                     WHERE (status = 'DEAD'
                            OR (status = 'FAILED' AND tries >= :max_tries))
                       AND payload->>'_push_target' = :target
                """), {
                    "target": _PUSH_TARGET,
                    "max_tries": _MAX_PUSH_TRIES,
                }).scalar() or 0)
        except Exception as exc:  # noqa: BLE001
            logger.warning("dead_count_pembayaran gagal: %s", exc)
            return 0

    # ------------------------------------------------------------------
    # Lifecycle (tidak berubah)
    # ------------------------------------------------------------------
    def start(self) -> bool:
        with self._lock:
            if self._thread is not None and self._thread.is_alive():
                return True
            try:
                self._get_engine()
            except Exception as exc:  # noqa: BLE001
                logger.warning(
                    "TunnelingService TIDAK aktif: %s", exc,
                )
                self._enabled = False
                return False
            self._enabled = True
            self._stop.clear()
            self._thread = threading.Thread(
                target=self._loop,
                name="tunneling-b-service",
                daemon=True,
            )
            self._thread.start()
            logger.info(
                "TunnelingService started (interval=%ds).",
                self._interval,
            )
            return True

    def stop(self) -> None:
        self._stop.set()
        thread = self._thread
        if thread is not None and thread.is_alive():
            thread.join(timeout=10)
        self._thread = None
        self._enabled = False
        logger.info("TunnelingService stopped.")

    # ------------------------------------------------------------------
    # Loop (tidak berubah)
    # ------------------------------------------------------------------
    def _loop(self) -> None:
        if self._startup_delay > 0:
            self._stop.wait(self._startup_delay)
        while not self._stop.is_set():
            try:
                self.push_pembayaran()
            except Exception:
                logger.exception(
                    "TunnelingService push_pembayaran tick gagal",
                )

            active, dead = self._count_pembayaran_pushes()

            if active > 0:
                logger.info(
                    "TunnelingService: SKIP pull — %d pembayaran push "
                    "masih pending/aktif.", active,
                )
            else:
                if dead > 0:
                    logger.warning(
                        "TunnelingService: pull berjalan meski %d "
                        "pembayaran push DEAD (jalankan "
                        "`--recover-dead` setelah data sumber "
                        "diperbaiki).", dead,
                    )
                try:
                    self.pull_once()
                except Exception:
                    logger.exception(
                        "TunnelingService pull_once tick gagal",
                    )

            self._stop.wait(self._interval)

    # ------------------------------------------------------------------
    # Internal — hitung pembayaran pushes yang masih outstanding
    # ------------------------------------------------------------------
    @staticmethod
    def _count_pembayaran_pushes() -> tuple[int, int]:
        try:
            with pg_engine.connect() as conn:
                active = conn.execute(text("""
                    SELECT count(*) FROM sync.outbox
                     WHERE status IN ('PENDING','FAILED','IN_FLIGHT')
                       AND tries < :max_tries
                       AND payload->>'_push_target' = :target
                """), {
                    "target": _PUSH_TARGET,
                    "max_tries": _MAX_PUSH_TRIES,
                }).scalar()
                dead = conn.execute(text("""
                    SELECT count(*) FROM sync.outbox
                     WHERE (status = 'DEAD'
                            OR (status = 'FAILED' AND tries >= :max_tries))
                       AND payload->>'_push_target' = :target
                """), {
                    "target": _PUSH_TARGET,
                    "max_tries": _MAX_PUSH_TRIES,
                }).scalar()
            return int(active or 0), int(dead or 0)
        except Exception as exc:  # noqa: BLE001
            logger.warning(
                "_count_pembayaran_pushes gagal: %s", exc,
            )
            return 0, 0

    # ------------------------------------------------------------------
    # Internal — proses 1 entri outbox (tidak berubah)
    # ------------------------------------------------------------------
    def _process_pembayaran_entry(
        self,
        *,
        entry_id: int,
        payload: dict[str, Any],
        sheets_client: Any,
        cache: dict[str, dict[str, Any]],
    ) -> str:
        agen = str(payload.get("agen") or "").strip()
        if not agen:
            raise _PermanentPushError("PAYLOAD_INVALID: agen kosong")

        new_data = payload.get("new") or {}
        row_identity = payload.get("row_identity") or {}
        if not row_identity:
            raise _PermanentPushError(
                "PAYLOAD_INVALID: row_identity kosong"
            )

        # ---- §4.2a: Parse nilai pembayaran → numerik ----
        raw_pembayaran = new_data.get("pembayaran")
        parsed = parse_number(raw_pembayaran)
        if parsed is None:
            raise _PermanentPushError(
                f"NON_NUMERIC_PAYMENT: raw={raw_pembayaran!r}"
            )
        nilai: Any = (
            int(parsed) if float(parsed).is_integer() else float(parsed)
        )
        
        if agen not in cache:
            values = sheets_client.read_tab(agen)
            if not values:
                raise RuntimeError(
                    f"READ_EMPTY: tab={agen!r} returned [] "
                    f"(transient — akan retry)"
                )
            header = [str(c).strip().upper() for c in values[0]]
            if "PEMBAYARAN" not in header:
                raise _PermanentPushError(
                    f"HEADER_PEMBAYARAN_MISSING: tab={agen!r} "
                    f"header={header[:10]}"
                )
            
            j_col_idx = header.index("PEMBAYARAN")
            # [FIX-PUSH-DEAD-BLOCK-COLUMN] FIRST-wins, konsisten dengan
            # header.index(). Tab 'ACONG GROUP' punya 2 sub-tabel
            # dalam 1 row (bukan duplikat):
            #   main ledger index 0..18: TANGGAL(0), AGEN(1), ..., PEMBAYARAN(9)
            #   side table  index 20..26: TANGGAL(20), NAMA KONSUMEN(21), ...
            # Last-wins (dict comprehension) → col_map["TANGGAL"]=20
            # (side table kosong untuk baris transaksi) → ROW_NOT_FOUND.
            # First-wins → TANGGAL=0, AGEN=1 (main ledger tempat
            # PEMBAYARAN=9 berada). Sub-agen (ACONG KIRIM vs ACONG AMBIL)
            # TETAP terpisah oleh row-value filter di
            # `_find_spreadsheet_row`:
            #   row[i_agen].strip().upper() == target_agen
            col_map: dict[str, int] = {}
            for _i, _h in enumerate(header):
                if _h not in col_map:
                    col_map[_h] = _i
            cache[agen] = {
                "values": values,
                "header": header,
                "j_col_idx": j_col_idx,
                "col_map": col_map,
            }

        info = cache[agen]
        values = info["values"]
        if not values or len(values) < 2:
            raise RuntimeError(
                f"Spreadsheet tab agen={agen!r} kosong / tanpa data "
                f"(transient — akan retry)"
            )

        # ---- §5: Cari baris via (TANGGAL, AGEN) ----
        row_number = self._find_spreadsheet_row(
            values=values,
            col_map=info["col_map"],
            identity=row_identity,
        )

        j_col_idx = info["j_col_idx"]
        target_row = values[row_number - 1]
        current_raw = (
            target_row[j_col_idx]
            if j_col_idx < len(target_row) else None
        )
        current_val = parse_number(current_raw)

        # ---- §6.2 step 5: idempotent — skip jika nilai numerik sama ----
        if (
            current_val is not None
            and abs(float(current_val) - float(nilai)) < 0.01
        ):
            return "done"

        # ---- §3.2: Tulis HANYA sel J (single-cell, typed-value) ----
        sheets_client.update_cell(agen, row_number, "J", nilai)

        # ---- §4.2d + §6.2 step 6: verifikasi post-write ----
        try:
            verify_resp = sheets_client.read_range(
                agen, f"J{row_number}:J{row_number}",
            )
        except Exception as exc:  # noqa: BLE001
            raise RuntimeError(
                f"VERIFY_READ_FAILED: baca ulang J{row_number} gagal: {exc}"
            ) from exc

        verify_raw = (
            verify_resp[0][0]
            if verify_resp and verify_resp[0] and len(verify_resp[0]) > 0
            else None
        )
        verify_val = parse_number(verify_raw)

        if (
            verify_val is None
            or abs(float(verify_val) - float(nilai)) >= 0.01
        ):
            raise _PermanentPushError(
                f"TYPE_MISMATCH: J{row_number} readback={verify_val!r} "
                f"target={nilai!r}"
            )

        while len(target_row) <= j_col_idx:
            target_row.append("")
        target_row[j_col_idx] = nilai

        return "done"

    # ------------------------------------------------------------------
    # Internal — match Spreadsheet row by (TANGGAL, AGEN) (tidak berubah)
    # ------------------------------------------------------------------
    @staticmethod
    def _find_spreadsheet_row(
        *,
        values: list[list[Any]],
        col_map: dict[str, int],
        identity: dict[str, Any],
    ) -> int:
        required = ("TANGGAL", "AGEN")
        if not all(r in col_map for r in required):
            raise _PermanentPushError(
                f"HEADER_MISSING: kolom wajib {required} tidak ada "
                f"(tersedia: {sorted(col_map.keys())[:15]})"
            )

        target_tanggal = parse_date_loose(identity.get("tanggal"))
        if target_tanggal is None:
            raise _PermanentPushError(
                f"ROW_IDENTITY_INVALID: tanggal tidak valid "
                f"{identity.get('tanggal')!r}"
            )

        target_agen = str(
            identity.get("agen")
            or identity.get("nama_customer")
            or ""
        ).strip().upper()
        if not target_agen:
            raise _PermanentPushError(
                "ROW_IDENTITY_INVALID: agen kosong di row_identity"
            )

        i_tgl = col_map["TANGGAL"]
        i_agen = col_map["AGEN"]

        matches: list[int] = []
        for i in range(1, len(values)):
            row = values[i]
            if not isinstance(row, list):
                continue
            row_tgl = parse_date_loose(
                row[i_tgl] if i_tgl < len(row) else None
            )
            if row_tgl != target_tanggal:
                continue
            row_agen = str(
                row[i_agen] if i_agen < len(row) else ""
            ).strip().upper()
            if row_agen == target_agen:
                matches.append(i + 1)

        if not matches:
            raise _PermanentPushError(
                f"ROW_NOT_FOUND: tanggal={target_tanggal.isoformat()} "
                f"agen={target_agen!r}"
            )
        if len(matches) > 1:
            raise _PermanentPushError(
                f"IDENTITY_AMBIGUOUS: {len(matches)} baris cocok untuk "
                f"tanggal={target_tanggal.isoformat()} "
                f"agen={target_agen!r} (baris: {matches})"
            )
        return matches[0]
    

    # ------------------------------------------------------------------
    # Internal — outbox state transitions (tidak berubah)
    # ------------------------------------------------------------------
    @staticmethod
    def _mark_outbox_done(entry_id: int) -> None:
        with pg_engine.begin() as conn:
            conn.execute(text(
                "UPDATE sync.outbox SET status='DONE', "
                "       updated_at=now() WHERE id = :id"
            ), {"id": entry_id})

    @staticmethod
    def _mark_outbox_failed(
        entry_id: int,
        error: str,
        *,
        tries: int,
        dead: bool = False,
    ) -> None:
        if dead:
            status = "DEAD"
            delay_s = 0
        else:
            status = "FAILED"
            idx = max(0, min(int(tries) - 1, len(_BACKOFF_SCHEDULE_S) - 1))
            delay_s = _BACKOFF_SCHEDULE_S[idx]
        with pg_engine.begin() as conn:
            conn.execute(text("""
                UPDATE sync.outbox
                   SET status       = :st,
                       last_error   = :e,
                       next_try_at  = now() + make_interval(secs => :delay),
                       updated_at   = now()
                 WHERE id = :id
            """), {
                "id": entry_id,
                "e": str(error)[:1000],
                "st": status,
                "delay": delay_s,
            })

    # ------------------------------------------------------------------
    # Observability (extended)
    # ------------------------------------------------------------------
    def status(self) -> dict[str, Any]:
        dead_pushes = self.dead_count_pembayaran()
        with self._lock:
            return {
                "enabled": self._enabled,
                "interval_seconds": self._interval,
                "startup_delay_seconds": self._startup_delay,
                "thread_alive": bool(
                    self._thread is not None and self._thread.is_alive()
                ),
                "last_run_at": (
                    self._last_run_at.isoformat()
                    if self._last_run_at else None
                ),
                "last_result": self._last_result,
                "last_error": self._last_error,
                "last_push_at": (
                    self._last_push_at.isoformat()
                    if self._last_push_at else None
                ),
                "last_push_result": self._last_push_result,
                "last_push_error": self._last_push_error,
                "dead_pushes": dead_pushes,
                "total_runs": self._total_runs,
                "total_failed": self._total_failed,
                "total_pushes": self._total_pushes,
            }


__all__ = ["TunnelingService"]
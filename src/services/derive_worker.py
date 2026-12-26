"""derive_worker.py — materialisasi 4 entitas turunan dari staging_master.

[REFACTOR-OPSI-B] v4 — idempotent append-only batch_id (2.A) + materialisasi
batch_summary (2.B). Lihat PERINTAH_REFACTOR.txt §2.A dan §2.B.
"""
from __future__ import annotations

import hashlib
import json
import logging
from collections import defaultdict
from dataclasses import replace as _replace
from datetime import date, datetime, timedelta, timezone
from typing import Any

from sqlalchemy import text
from sqlalchemy.engine import Engine

from src.database.connection import pg_engine
from src.services.derivasi import (
    DerivedAgen,
    DerivedBatch,
    derive_batch_records,
    derive_customer_records,
    derive_staging_rows,
    derive_termin_hari,
)

log = logging.getLogger(__name__)


_STAGING_SELECT_COLUMNS: tuple[str, ...] = (
    "master_id", "tanggal", "nama_agen", "nama_customer",
    "kristal", "serut", "harga", "jumlah", "total_invoice",
    "jatuh_tempo", "pembayaran", "status_invoice",
    "piutang_berjalan", "pengiriman", "komisi",
    "debit", "kredit", "saldo", "catatan",
)


def _row_revision(rows: list[dict[str, Any]]) -> str:
    parts = []
    for r in rows:
        parts.append((
            r.get("master_id"), r.get("tanggal"), r.get("nama_customer"),
            r.get("kristal"), r.get("serut"), r.get("harga"), r.get("jumlah"),
            r.get("pembayaran"), r.get("debit"), r.get("kredit"),
            r.get("jatuh_tempo"), r.get("status_invoice"),
            r.get("total_invoice"),
        ))
    payload = json.dumps(parts, sort_keys=True, default=str).encode()
    return hashlib.sha256(payload).hexdigest()[:16]


class DeriveWorker:
    """Materialisasi termin, agen, customer, batch per agen."""

    def __init__(self, engine: Engine | None = None):
        self._engine = engine or pg_engine

    # ------------------------------------------------------------------
    # PUBLIC
    # ------------------------------------------------------------------
    def derive_agen(
        self, agen, *,
        termin_hari_override=None,
        duedate_override=None,
        ignore_month_boundary_override=None,
        reset_duedate=False,
        force=False,
    ):
        agen = str(agen or "").strip()
        if not agen:
            raise ValueError("nama_agen wajib diisi.")

        scope = f"agen:{agen}"
        staging = self._read_staging(agen)

        if not staging:
            self._delete_batches_for_agen(agen)
            self._mark_state(scope, revision="empty", status="FRESH")
            return {"agen": agen, "status": "FRESH",
                    "rows": 0, "batches": 0, "termin_hari": None}

        batching_config = self._read_batching_config(agen)
        if batching_config is None:
            log.warning(
                "derive_agen(%s): agen belum ada di transaksi.agen — SKIP. "
                "Wajib audit manual via set_batching_mode(). rows=%d.",
                agen, len(staging),
            )
            return {
                "agen": agen, "status": "FRESH",
                "rows": len(staging), "batches": 0,
                "termin_hari": None, "skipped": "agen_not_audited",
            }

        base_revision = _row_revision(staging)
        existing_term = self._read_existing_termin(agen)
        if termin_hari_override is not None:
            term_key: Any = int(termin_hari_override)
        elif existing_term is not None:
            term_key = int(existing_term)
        else:
            term_key = "fresh"
        revision = f"{base_revision}|term={term_key}"

        if not force:
            state = self._get_state(scope)
            if (state
                    and state.get("derived_revision") == revision
                    and state.get("status") == "FRESH"):
                return {"agen": agen, "status": "FRESH",
                        "rows": len(staging), "batches": None,
                        "termin_hari": existing_term, "skipped": True}

        self._mark_state(scope, revision=revision, status="PROCESSING")
        try:
            result = self._run_derivation(
                agen, staging, termin_hari_override,
                duedate_override=duedate_override,
                ignore_month_boundary_override=ignore_month_boundary_override,
                reset_duedate=reset_duedate,
                batching_mode=batching_config["batching_mode"],
            )
            final_term = result.get("termin_hari")
            if final_term is not None:
                final_revision = f"{base_revision}|term={int(final_term)}"
            else:
                final_revision = revision
            self._mark_state(scope, revision=final_revision, status="FRESH")
            return result
        except Exception as exc:
            log.exception("derive_agen(%s) gagal: %s", agen, exc)
            self._mark_state(scope, revision=revision, status="FAILED",
                            error=str(exc))
            raise

    def set_termin_hari(self, agen: str, hari: int) -> dict[str, Any]:
        try:
            hari_int = int(hari)
        except (TypeError, ValueError) as exc:
            raise ValueError("termin_hari harus integer.") from exc
        if hari_int <= 0:
            raise ValueError("termin_hari harus > 0.")
        return self.derive_agen(agen, termin_hari_override=hari_int, force=True)

    def set_duedate_hari(self, agen: str, hari: int | None) -> dict[str, Any]:
        agen = str(agen or "").strip()
        if not agen:
            raise ValueError("nama_agen wajib diisi.")

        if hari is None:
            value: int | None = None
        else:
            try:
                value = int(hari)
            except (TypeError, ValueError) as exc:
                raise ValueError("duedate harus integer.") from exc
            if value <= 0:
                raise ValueError("duedate harus > 0 (atau None untuk reset).")

        now = datetime.now(timezone.utc)
        with self._engine.begin() as conn:
            conn.execute(text("""
                INSERT INTO transaksi.agen
                    (nama_agen, duedate, status, create_by, create_at)
                VALUES (:n, :dd, 'AKTIF', 'derive_worker', :now)
                ON CONFLICT (nama_agen) DO UPDATE
                    SET duedate  = EXCLUDED.duedate,
                        update_at = :now
            """), {"n": agen, "dd": value, "now": now})

        with self._engine.connect() as conn:
            row = conn.execute(text(
                "SELECT termin_hari, termin_label, duedate "
                "FROM transaksi.agen WHERE nama_agen = :a"
            ), {"a": agen}).fetchone()

        return {
            "agen": agen,
            "status": "OK",
            "duedate": int(row[2]) if row and row[2] is not None else None,
            "termin_hari": (int(row[0]) if row and row[0] is not None else None),
            "termin_label": (row[1] if row else None),
        }
            
    def set_ignore_month_boundary(
        self, agen: str, flag: bool | None,
    ) -> dict[str, Any]:
        """[FIX-MONTH-BOUNDARY-COALESCING] Set
        `transaksi.agen.ignore_month_boundary` lalu re-derive.

        `flag=None` → reset ke default (FALSE).
        """
        agen = str(agen or "").strip()
        if not agen:
            raise ValueError("nama_agen wajib diisi.")
        value = False if flag is None else bool(flag)
        now = datetime.now(timezone.utc)
        with self._engine.begin() as conn:
            conn.execute(text("""
                INSERT INTO transaksi.agen
                    (nama_agen, ignore_month_boundary, status,
                     create_by, create_at)
                VALUES (:n, :imb, 'AKTIF', 'derive_worker', :now)
                ON CONFLICT (nama_agen) DO UPDATE
                    SET ignore_month_boundary = EXCLUDED.ignore_month_boundary,
                        update_at             = :now
            """), {"n": agen, "imb": value, "now": now})
        return self.derive_agen(
            agen, ignore_month_boundary_override=value, force=True,
        )

    # ------------------------------------------------------------------
    # [2.A] Idempotent append-only batch matching
    # ------------------------------------------------------------------
    @staticmethod
    def _load_existing_batches(conn, agen):
        rows = conn.execute(text("""
            SELECT b.batch_id, b.seq, sm.master_id
            FROM transaksi.batch b
            LEFT JOIN transaksi.staging_master sm
                    ON sm.batch_id  = b.batch_id
                    AND sm.nama_agen = :a
            WHERE b.nama_agen = :a
            ORDER BY b.batch_id, sm.master_id
        """), {"a": agen}).fetchall()

        out: dict[str, dict[str, Any]] = {}
        for r in rows:
            bid = str(r[0])
            if bid not in out:
                out[bid] = {"master_ids": [], "seq": r[1]}
            if r[2] is not None:
                out[bid]["master_ids"].append(int(r[2]))
        return out

    @staticmethod
    def _match_existing_with_new(
        existing: dict[str, dict[str, Any]],
        new_chunks: list[DerivedBatch],
    ) -> tuple[
        list[tuple[str, DerivedBatch]],
        list[DerivedBatch],
        list[str],
    ]:
        existing_sets: dict[str, frozenset[int]] = {
            bid: frozenset(info["master_ids"])
            for bid, info in existing.items()
        }
        new_sets: dict[int, frozenset[int]] = {
            i: frozenset(r.master_id for r in chunk.rows)
            for i, chunk in enumerate(new_chunks)
        }

        keep: list[tuple[str, DerivedBatch]] = []
        insert: list[DerivedBatch] = []
        delete: list[str] = []
        matched_new_idx: set[int] = set()

        for bid, ex_set in existing_sets.items():
            matched_i: int | None = None
            for i, new_set in new_sets.items():
                if i in matched_new_idx:
                    continue
                if new_set == ex_set:
                    matched_i = i
                    break
            if matched_i is None:
                delete.append(bid)
                continue
            old_seq = existing[bid]["seq"]
            chunk = _replace(
                new_chunks[matched_i],
                batch_id=bid,
                seq=int(old_seq) if old_seq is not None else new_chunks[matched_i].seq,
            )
            keep.append((bid, chunk))
            matched_new_idx.add(matched_i)

        for i, chunk in enumerate(new_chunks):
            if i not in matched_new_idx:
                insert.append(chunk)

        return keep, insert, delete

    # ------------------------------------------------------------------
    # [2.B] Materialisasi batch_summary
    # ------------------------------------------------------------------    
    def _materialize_batch_summary(
        self,
        conn,
        agen,
        batch_records,
        *,
        duedate_hari: int | None = None,
    ):
        from src.services.invoice_service import InvoiceService
        if not batch_records:
            return

        materialize_ids = [b.batch_id for b in batch_records]

        conn.execute(text(
            "DELETE FROM transaksi.batch_summary WHERE batch_id = ANY(:ids)"
        ), {"ids": materialize_ids})

        agg_rows = conn.execute(text("""
            SELECT batch_id,
                COALESCE(SUM(transaksi._to_num(jumlah)), 0)     AS total_invoice,
                COALESCE(SUM(transaksi._to_num(pembayaran)), 0) AS total_pembayaran
            FROM transaksi.staging_master
            WHERE batch_id = ANY(:ids)
            GROUP BY batch_id
        """), {"ids": materialize_ids}).fetchall()
        agg_map = {r[0]: (float(r[1] or 0), float(r[2] or 0)) for r in agg_rows}

        src_rows = conn.execute(text("""
            SELECT DISTINCT ON (batch_id) batch_id, status_invoice
            FROM transaksi.staging_master
            WHERE batch_id = ANY(:ids)
            ORDER BY batch_id, master_id DESC
        """), {"ids": materialize_ids}).fetchall()
        src_map = {r[0]: str(r[1] or "").strip().upper() for r in src_rows}

        by_cust: dict[str, list] = defaultdict(list)
        for b in batch_records:
            by_cust[b.nama_customer].append(b)

        rows_to_upsert: list[dict] = []
        for cust, batches in by_cust.items():
            batches.sort(key=lambda b: (b.tanggal_mulai or date.min, b.seq))
            settlement: list[dict] = []
            for i, b in enumerate(batches):
                total_invoice, total_pembayaran = agg_map.get(
                    b.batch_id, (0.0, 0.0)
                )
                source_marks_lunas = "LUNAS" in src_map.get(b.batch_id, "")
                base_date = b.tanggal_selesai or b.tanggal_mulai
                if base_date is not None:
                    offset = (
                        int(b.termin_hari) if duedate_hari is None
                        else int(duedate_hari)
                    )
                    jt = base_date + timedelta(days=offset)
                else:
                    jt = None
                settlement.append({
                    "batch_id": b.batch_id,
                    "total_invoice": total_invoice,
                    "total_pembayaran": total_pembayaran,
                    "next_invoice_exists": (i < len(batches) - 1),
                    "raw_source_marks_lunas": source_marks_lunas,
                    "jatuh_tempo": jt,
                    "amount_paid": 0.0,
                    "outstanding": 0.0,
                    "running_balance": 0.0,
                })
            InvoiceService._settle_batches_fifo(settlement)

            for i, sb in enumerate(settlement, start=1):
                no_inv = InvoiceService._make_no_inv(cust, i)
                if sb["raw_source_marks_lunas"] and sb["outstanding"] > 0.001:
                    fifo_source = "SOURCE_CONFLICT"
                elif (sb["outstanding"] < -0.001
                    or sb["running_balance"] < -0.001):
                    fifo_source = "FIFO_OVERPAID"
                else:
                    fifo_source = "FIFO"
                rows_to_upsert.append({
                    "batch_id": sb["batch_id"], "sub_agen": cust,
                    "batch_index": i, "no_inv": no_inv,
                    "total_invoice": sb["total_invoice"],
                    "total_pembayaran": sb["total_pembayaran"],
                    "amount_paid": sb["amount_paid"],
                    "outstanding": sb["outstanding"],
                    "running_balance": sb["running_balance"],
                    "next_invoice_exists": sb["next_invoice_exists"],
                    "jatuh_tempo": sb["jatuh_tempo"],
                    "is_unpaid": sb["outstanding"] > 0.001,
                    "is_overpaid": (
                        sb["outstanding"] < -0.001
                        or sb["running_balance"] < -0.001
                    ),
                    "fifo_source": fifo_source,
                    "raw_source_marks_lunas": sb["raw_source_marks_lunas"],
                })

        for row in rows_to_upsert:
            conn.execute(text("""
                INSERT INTO transaksi.batch_summary
                    (batch_id, sub_agen, batch_index, no_inv,
                    total_invoice, total_pembayaran, amount_paid, outstanding,
                    running_balance, next_invoice_exists, jatuh_tempo,
                    is_unpaid, is_overpaid, fifo_source,
                    raw_source_marks_lunas, updated_at)
                VALUES
                    (:batch_id, :sub_agen, :batch_index, :no_inv,
                    :total_invoice, :total_pembayaran, :amount_paid,
                    :outstanding, :running_balance, :next_invoice_exists,
                    :jatuh_tempo, :is_unpaid, :is_overpaid, :fifo_source,
                    :raw_source_marks_lunas, now())
                ON CONFLICT (batch_id) DO UPDATE SET
                    sub_agen               = EXCLUDED.sub_agen,
                    batch_index            = EXCLUDED.batch_index,
                    no_inv                 = EXCLUDED.no_inv,
                    total_invoice          = EXCLUDED.total_invoice,
                    total_pembayaran       = EXCLUDED.total_pembayaran,
                    amount_paid            = EXCLUDED.amount_paid,
                    outstanding            = EXCLUDED.outstanding,
                    running_balance        = EXCLUDED.running_balance,
                    next_invoice_exists    = EXCLUDED.next_invoice_exists,
                    jatuh_tempo            = EXCLUDED.jatuh_tempo,
                    is_unpaid              = EXCLUDED.is_unpaid,
                    is_overpaid            = EXCLUDED.is_overpaid,
                    fifo_source            = EXCLUDED.fifo_source,
                    raw_source_marks_lunas = EXCLUDED.raw_source_marks_lunas,
                    updated_at             = now()
            """), row)

    # ------------------------------------------------------------------
    # INTERNAL
    # ------------------------------------------------------------------
    def _read_staging(self, agen: str) -> list[dict[str, Any]]:
        cols = ", ".join(_STAGING_SELECT_COLUMNS)
        with self._engine.connect() as conn:
            rows = conn.execute(
                text(
                    f"SELECT {cols} FROM transaksi.staging_master "
                    f"WHERE nama_agen = :agen ORDER BY master_id"
                ),
                {"agen": agen},
            ).fetchall()
        return [dict(r._mapping) for r in rows]

    def _read_existing_termin(self, agen: str) -> int | None:
        with self._engine.connect() as conn:
            row = conn.execute(text(
                "SELECT termin_hari FROM transaksi.agen WHERE nama_agen = :a"
            ), {"a": agen}).fetchone()
        if row is None or row[0] is None:
            return None
        try:
            v = int(row[0])
        except (TypeError, ValueError):
            return None
        return v if v > 0 else None
    
    
    def _read_batching_config(self, agen: str) -> dict[str, Any] | None:
        with self._engine.connect() as conn:
            row = conn.execute(text("""
                SELECT batching_mode FROM transaksi.agen WHERE nama_agen = :a
            """), {"a": agen}).fetchone()
        if row is None:
            return None
        return {"batching_mode": bool(row[0])}
    
    def set_batching_mode(self, agen: str, mode: bool) -> dict[str, Any]:
        agen = str(agen or "").strip()
        if not agen:
            raise ValueError("nama_agen wajib diisi.")
        now = datetime.now(timezone.utc)
        with self._engine.begin() as conn:
            conn.execute(text("""
                INSERT INTO transaksi.agen
                    (nama_agen, batching_mode, status, create_by, create_at)
                VALUES (:n, :bm, 'AKTIF', 'derive_worker', :now)
                ON CONFLICT (nama_agen) DO UPDATE
                    SET batching_mode = EXCLUDED.batching_mode,
                        update_at     = :now
            """), {"n": agen, "bm": bool(mode), "now": now})
        return self.derive_agen(agen, force=True)
    
    def _read_existing_ignore_month_boundary(self, agen: str) -> bool:
        with self._engine.connect() as conn:
            row = conn.execute(text(
                "SELECT ignore_month_boundary FROM transaksi.agen "
                " WHERE nama_agen = :a"
            ), {"a": agen}).fetchone()
        if row is None or row[0] is None:
            return False
        return bool(row[0])

    def _read_existing_duedate(self, agen: str) -> int | None:
        with self._engine.connect() as conn:
            row = conn.execute(text(
                "SELECT duedate FROM transaksi.agen WHERE nama_agen = :a"
            ), {"a": agen}).fetchone()
        if row is None or row[0] is None:
            return None
        try:
            v = int(row[0])
        except (TypeError, ValueError):
            return None
        return v if v > 0 else None
    
    def _run_derivation(
        self,
        agen: str,
        staging: list[dict[str, Any]],
        termin_hari_override: int | None,
        *,
        duedate_override: int | None = None,
        ignore_month_boundary_override: bool | None = None,
        reset_duedate: bool = False,
        batching_mode: bool = False,
    ) -> dict[str, Any]:
        # 1. Normalisasi
        normalized = derive_staging_rows(staging)
        if not normalized:
            self._delete_batches_for_agen(agen)
            return {"agen": agen, "status": "FRESH",
                    "rows": 0, "batches": 0, "termin_hari": None}

        with self._engine.connect() as conn:
            frozen_batch_ids = self._read_frozen_batches(conn, agen)
            frozen_master_ids = self._read_frozen_master_ids(conn, agen)

        normalized_free = [
            r for r in normalized if r.master_id not in frozen_master_ids
        ]
        log.info(
            "derive_agen(%s): frozen_batches=%d frozen_rows=%d "
            "free_rows=%d",
            agen, len(frozen_batch_ids), len(frozen_master_ids),
            len(normalized_free),
        )

        if termin_hari_override is not None:
            termin_hari = int(termin_hari_override)
        else:
            existing = self._read_existing_termin(agen)
            if existing is not None and existing > 0:
                termin_hari = existing
                log.info(
                    "derive_agen(%s): memakai termin %d hari dari DB "
                    "(user override).", agen, termin_hari,
                )
            else:
                termin_hari = derive_termin_hari(staging)
                log.info(
                    "derive_agen(%s): termin %d hari dari auto-deteksi.",
                    agen, termin_hari,
                )

        if reset_duedate:
            effective_duedate: int | None = None
        elif duedate_override is not None:
            effective_duedate = int(duedate_override)
        else:
            effective_duedate = self._read_existing_duedate(agen)

        if ignore_month_boundary_override is not None:
            effective_imb = bool(ignore_month_boundary_override)
        else:
            effective_imb = self._read_existing_ignore_month_boundary(agen)


        staging_by_agen = {agen: normalized_free}
        agen_records = {
            agen: DerivedAgen(
                nama_agen=agen,
                termin_hari=termin_hari,
                termin_label=f"{termin_hari} hari",
                ignore_month_boundary=effective_imb,
                batching_mode=bool(batching_mode),
            ),
        }
        customer_records = derive_customer_records(normalized_free)
        batch_records_raw = derive_batch_records(
            staging_by_agen, agen_records
        )

        now = datetime.now(timezone.utc)

        with self._engine.begin() as conn:
            conn.execute(text("SET LOCAL sync.origin = 'DERIVE'"))

            conn.execute(text("""
                INSERT INTO transaksi.termin
                    (kode, hari, deskripsi, create_by, create_at)
                VALUES (:k, :h, :d, 'derive_worker', :now)
                ON CONFLICT (hari) DO UPDATE
                    SET kode      = EXCLUDED.kode,
                        deskripsi = EXCLUDED.deskripsi,
                        update_at = :now
            """), {
                "k": f"NET{termin_hari}", "h": termin_hari,
                "d": f"Termin {termin_hari} hari", "now": now,
            })

            conn.execute(text("""
                INSERT INTO transaksi.agen
                    (nama_agen, termin_hari, termin_label, duedate,
                    ignore_month_boundary, status, create_by, create_at)
                VALUES (:n, :th, :tl, :dd, :imb,
                        'AKTIF', 'derive_worker', :now)
                ON CONFLICT (nama_agen) DO UPDATE
                    SET termin_hari           = EXCLUDED.termin_hari,
                        termin_label          = EXCLUDED.termin_label,
                        duedate               = EXCLUDED.duedate,
                        ignore_month_boundary = EXCLUDED.ignore_month_boundary,
                        update_at             = :now
            """), {
                "n": agen,
                "th": termin_hari,
                "tl": f"{termin_hari} hari",
                "dd": effective_duedate,
                "imb": effective_imb,
                "now": now,
            })

            for c in customer_records.values():
                conn.execute(text("""
                    INSERT INTO transaksi.customer
                        (nama_customer, status, create_by, create_at)
                    SELECT :n_insert, 'AKTIF', 'derive_worker', :now
                     WHERE NOT EXISTS (
                         SELECT 1 FROM transaksi.customer
                          WHERE nama_customer = :n_check
                     )
                """), {
                    "n_insert": c.nama_customer,
                    "n_check": c.nama_customer, "now": now,
                })

            existing_all = self._load_existing_batches(conn, agen)
            existing_free = {
                k: v for k, v in existing_all.items()
                if k not in frozen_batch_ids
            }

            keep, insert, delete = self._match_existing_with_new(
                existing_free, batch_records_raw
            )

            max_seq_row = conn.execute(text(
                "SELECT COALESCE(MAX(seq), 0) FROM transaksi.batch "
                "WHERE nama_agen = :a"
            ), {"a": agen}).fetchone()
            next_seq = int(max_seq_row[0] or 0)

            if delete:
                conn.execute(text(
                    "DELETE FROM transaksi.batch WHERE batch_id = ANY(:bids)"
                ), {"bids": delete})

            for bid, chunk in keep:
                conn.execute(text("""
                    UPDATE transaksi.batch
                       SET nama_customer   = :cu,
                           termin_hari     = :th,
                           tanggal_mulai   = :tm,
                           tanggal_selesai = :ts,
                           keterangan      = :ket,
                           total           = :tot,
                           update_at       = :now
                     WHERE batch_id = :bid
                """), {
                    "bid": bid, "cu": chunk.nama_customer,
                    "th": chunk.termin_hari,
                    "tm": chunk.tanggal_mulai, "ts": chunk.tanggal_selesai,
                    "ket": chunk.keterangan, "tot": chunk.total, "now": now,
                })

            for chunk in insert:
                next_seq += 1
                new_bid = f"{agen}-{next_seq:04d}"
                conn.execute(text("""
                    INSERT INTO transaksi.batch
                        (batch_id, nama_agen, nama_customer, termin_hari,
                         tanggal_mulai, tanggal_selesai, keterangan,
                         seq, total, create_by, create_at)
                    VALUES
                        (:bid, :ag, :cu, :th,
                         :tm, :ts, :ket,
                         :seq, :tot, 'derive_worker', :now)
                """), {
                    "bid": new_bid, "ag": agen,
                    "cu": chunk.nama_customer,
                    "th": chunk.termin_hari,
                    "tm": chunk.tanggal_mulai,
                    "ts": chunk.tanggal_selesai,
                    "ket": chunk.keterangan,
                    "seq": next_seq,
                    "tot": chunk.total,
                    "now": now,
                })
                chunk = _replace(
                    chunk, batch_id=new_bid, seq=next_seq,
                )
                keep.append((new_bid, chunk))

            conn.execute(text("""
                UPDATE transaksi.staging_master sm
                   SET batch_id      = NULL,
                       batch_seq     = NULL,
                       running_total = NULL
                 WHERE LOWER(sm.nama_agen) = LOWER(:a)
                   AND NOT EXISTS (
                       SELECT 1 FROM transaksi.invoice i
                        WHERE i.batch_id = sm.batch_id
                          AND i.state IN ('CONFIRMED','LOCKED')
                   )
            """), {"a": agen})

            for bid, chunk in keep:
                running = 0.0
                for row in chunk.rows:
                    running += float(row.jumlah or 0.0)
                    conn.execute(text("""
                        UPDATE transaksi.staging_master
                           SET batch_id      = :bid,
                               batch_seq     = :seq,
                               running_total = :run
                         WHERE master_id = :mid
                    """), {
                        "bid": bid,
                        "seq": chunk.seq,
                        "run": running,
                        "mid": row.master_id,
                    })

            final_free_batches = [chunk for _, chunk in keep]
            frozen_chunks = self._read_batch_chunks_by_id(
                conn, frozen_batch_ids,
            )
            all_chunks = frozen_chunks + final_free_batches
            self._materialize_batch_summary(
                conn, agen, all_chunks,
                duedate_hari=effective_duedate,
            )

            self._ensure_draft_invoices(conn, agen)

        return {
            "agen": agen,
            "status": "FRESH",
            "rows": len(staging),
            "batches": len(final_free_batches),
            "termin_hari": termin_hari,
            "duedate": effective_duedate,
            "frozen_batches": len(frozen_batch_ids),
        }
    
    def keep_chunks(keep):
        """Konversi list[(batch_id, DerivedBatch)] → list[DerivedBatch]."""
        return [chunk for _, chunk in keep]
        
    def _read_frozen_batches(self, conn, agen):
        """Return set of batch_ids with CONFIRMED/LOCKED invoice."""
        from sqlalchemy import text
        rows = conn.execute(text("""
            SELECT batch_id FROM transaksi.invoice
            WHERE LOWER(agen_nama) = LOWER(:a)
            AND state IN ('CONFIRMED','LOCKED')
            AND batch_id IS NOT NULL
        """), {"a": agen}).fetchall()
        return {str(r[0]) for r in rows}

    def _read_frozen_master_ids(self, conn, agen):
        """Return set of master_ids belonging to CONFIRMED/LOCKED invoices."""
        from sqlalchemy import text
        rows = conn.execute(text("""
            SELECT sm.master_id
            FROM transaksi.staging_master sm
            JOIN transaksi.invoice i ON i.batch_id = sm.batch_id
            WHERE LOWER(i.agen_nama) = LOWER(:a)
            AND i.state IN ('CONFIRMED','LOCKED')
        """), {"a": agen}).fetchall()
        return {int(r[0]) for r in rows}

    
    def _delete_batches_for_agen(self, agen: str) -> None:
        with self._engine.begin() as conn:
            conn.execute(
                text("DELETE FROM transaksi.batch WHERE nama_agen = :a"),
                {"a": agen},
            )
            conn.execute(
                text("""
                    UPDATE transaksi.staging_master
                       SET batch_id      = NULL,
                           batch_seq     = NULL,
                           running_total = NULL
                     WHERE nama_agen = :a
                """),
                {"a": agen},
            )

    # ------------------------------------------------------------------
    # State tracking
    # ------------------------------------------------------------------
    def _get_state(self, scope: str) -> dict[str, Any] | None:
        with self._engine.connect() as conn:
            row = conn.execute(
                text(
                    "SELECT scope, source_revision, derived_revision, "
                    "       status, last_error "
                    "  FROM transaksi.derivasi_state "
                    " WHERE scope = :s"
                ),
                {"s": scope},
            ).fetchone()
        return dict(row._mapping) if row else None

    def _mark_state(
        self, scope: str, *, revision: str, status: str,
        error: str | None = None,
    ) -> None:
        with self._engine.begin() as conn:
            conn.execute(
                text("""
                    INSERT INTO transaksi.derivasi_state
                        (scope, source_revision, derived_revision,
                         status, last_error, updated_at)
                    VALUES (:s, :r, :r, :st, :e, now())
                    ON CONFLICT (scope) DO UPDATE
                        SET source_revision  = EXCLUDED.source_revision,
                            derived_revision = EXCLUDED.derived_revision,
                            status           = EXCLUDED.status,
                            last_error       = EXCLUDED.last_error,
                            updated_at       = now()
                """),
                {"s": scope, "r": revision, "st": status, "e": error},
            )
    
    def _read_batch_chunks_by_id(self, conn, batch_ids):
        """Baca batch records (rows=()) untuk dipakai materialize summary."""
        if not batch_ids:
            return []
        rows = conn.execute(text("""
            SELECT batch_id, nama_agen, nama_customer, termin_hari,
                tanggal_mulai, tanggal_selesai, keterangan, seq, total
            FROM transaksi.batch
            WHERE batch_id = ANY(:ids)
        """), {"ids": list(batch_ids)}).fetchall()
        return [
            DerivedBatch(
                batch_id=str(r[0]),
                nama_agen=str(r[1] or ""),
                nama_customer=str(r[2] or ""),
                termin_hari=int(r[3] or 0),
                tanggal_mulai=r[4],
                tanggal_selesai=r[5],
                keterangan=str(r[6] or ""),
                seq=int(r[7] or 0),
                total=float(r[8] or 0),
                rows=(),
            )
            for r in rows
        ]
    
    def _ensure_draft_invoices(self, conn, agen):
        # INSERT baru untuk batch yang belum punya invoice sama sekali.
        conn.execute(text("""
            INSERT INTO transaksi.invoice
                (invoice_id, batch_id, agen_nama, nama_customer,
                 tanggal_mulai, tanggal_selesai, termin_hari,
                 batching_is_calendar, total, status_pembayaran,
                 status_source, total_dibayar, state, created_by)
            SELECT DISTINCT ON (bs.batch_id)
                   COALESCE(
                       bs.no_inv,
                       'INV/' || REPLACE(bs.sub_agen, ' ', '-') || '/'
                       || LPAD(bs.batch_index::text, 3, '0')
                   ),
                   bs.batch_id, b.nama_agen, bs.sub_agen,
                   b.tanggal_mulai, b.tanggal_selesai, b.termin_hari,
                   COALESCE(a.batching_mode, FALSE),
                   bs.total_invoice, 'BELUM_BAYAR', 'AUTO', 0,
                   'DRAFT', 'derive_worker'
              FROM transaksi.batch_summary bs
              JOIN transaksi.batch b ON b.batch_id = bs.batch_id
              LEFT JOIN transaksi.agen a ON a.nama_agen = b.nama_agen
             WHERE LOWER(b.nama_agen) = LOWER(:a)
               AND NOT EXISTS (
                   SELECT 1 FROM transaksi.invoice
                    WHERE batch_id = bs.batch_id
               )
             ON CONFLICT (invoice_id) DO NOTHING
        """), {"a": agen})

        conn.execute(text("""
            UPDATE transaksi.invoice i
               SET total         = bs.total_invoice,
                   total_dibayar = bs.total_pembayaran,
                   updated_at    = now()
              FROM transaksi.batch_summary bs
             WHERE bs.batch_id = i.batch_id
               AND LOWER(i.agen_nama) = LOWER(:a)
               AND i.state IN ('DRAFT','ADJUSTED','CONFIRMED')
        """), {"a": agen})


__all__ = ["DeriveWorker"]
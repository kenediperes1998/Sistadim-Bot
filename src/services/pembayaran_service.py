# /home/nitesane98/Documents/Sistadim-ERP/src/services/pembayaran_service.py
"""Payment service — tanggal-based input.

[KONSEP-PUSH-KOLOM-J] `_enqueue_pembayaran_push` menyederhanakan
`row_identity` menjadi `{tanggal, agen}` (konsep Bagian 5.4 + 11.2b).

Field `kristal`, `serut`, `harga`, `jumlah` DIHAPUS dari payload
karena tidak lagi dipakai untuk matching (identitas = TANGGAL + AGEN).

Pembayaran dicatat pada `transaksi.staging_master.pembayaran` (TEXT).
Identifikasi transaksi memakai (nama_agen, tanggal[, nama_customer]),
BUKAN row_id/row_number. Setelah tersimpan, entri di-enqueue ke
`sync.outbox` dengan target `pembayaran_column_J`; push ke Spreadsheet B
kolom J (PEMBAYARAN) dilakukan oleh `tunneling_service.push_pembayaran()`.
"""
from __future__ import annotations

import logging
from decimal import Decimal, InvalidOperation
from typing import Any

from sqlalchemy import text

from src.database.connection import pg_engine
from src.services.derivasi import parse_date_loose, parse_number

log = logging.getLogger(__name__)


class PaymentService:
    """Pencatatan pembayaran berbasis tanggal (bukan row_id/row_number)."""

    def __init__(self, adapter=None, engine=None):
        if adapter is None:
            from src.adapters.spreadsheet_b.transaksi import (
                BPaymentLedgerAdapter,
            )
            adapter = BPaymentLedgerAdapter()
        self.adapter = adapter
        self._engine = engine or pg_engine

    # ==================================================================
    # PUBLIC — input pembayaran (tanggal-based)
    # ==================================================================
    def record_payment(
        self,
        sheet: str,
        tanggal: Any,
        amount: Any,
        *,
        customer: str | None = None,
    ) -> dict[str, Any]:
        """Catat pembayaran untuk (sheet, tanggal[, customer]).

        - Tidak memakai row_id/row_number.
        - Bila lebih dari satu baris cocok, `customer` WAJIB disertakan
          (mencegah salah alokasi).
        """
        amount_dec = self._amount(amount)
        tanggal_norm = self._normalize_tanggal(tanggal)
        if tanggal_norm is None:
            raise ValueError(
                f"Tanggal tidak valid: {tanggal!r} (format DD-MM-YYYY)"
            )

        sheet_str = str(sheet or "").strip()
        if not sheet_str:
            raise ValueError("sheet wajib diisi.")

        rows = self._find_rows(sheet_str, tanggal_norm, customer)
        if not rows:
            raise ValueError(
                f"Tidak ada transaksi untuk sheet={sheet_str!r} "
                f"tanggal={tanggal_norm.isoformat()} "
                f"customer={customer!r}"
            )
        if len(rows) > 1 and not customer:
            candidates = sorted({str(r["nama_customer"]) for r in rows})
            raise ValueError(
                f"Ditemukan {len(rows)} transaksi pada tanggal tsb "
                f"(customer: {candidates}). Sertakan `customer`."
            )

        target = max(rows, key=lambda r: int(r["master_id"]))
        return self._record_by_master_id(
            master_id=int(target["master_id"]),
            amount=amount_dec,
            sheet=sheet_str,
        )

    def record_payment_by_id(
        self,
        sheet: str,
        master_id: int,
        amount: Any,
    ) -> dict[str, Any]:
        """Record untuk master_id yang sudah di-resolve wizard."""
        amount_dec = self._amount(amount)
        return self._record_by_master_id(
            master_id=int(master_id),
            amount=amount_dec,
            sheet=str(sheet or "").strip(),
        )

    def get_payment(
        self,
        sheet: str,
        tanggal: Any,
        *,
        customer: str | None = None,
    ) -> dict[str, Any]:
        tanggal_norm = self._normalize_tanggal(tanggal)
        if tanggal_norm is None:
            raise ValueError(f"Tanggal tidak valid: {tanggal!r}")
        rows = self._find_rows(sheet, tanggal_norm, customer)
        if not rows:
            raise KeyError(
                f"Tidak ada transaksi untuk sheet={sheet!r} "
                f"tanggal={tanggal_norm.isoformat()}"
            )
        if len(rows) > 1 and not customer:
            raise ValueError(
                f"Ditemukan {len(rows)} transaksi; sertakan `customer`."
            )
        row = max(rows, key=lambda r: int(r["master_id"]))
        payment_num = float(parse_number(row["pembayaran"]) or 0)
        return {
            "master_id": int(row["master_id"]),
            "sheet": sheet,
            "tanggal": str(row["tanggal"] or ""),
            "nama_customer": str(row["nama_customer"] or ""),
            "pembayaran": payment_num,
            "pembayaran_text": str(row["pembayaran"] or ""),
            "status_pembayaran": "LUNAS" if payment_num > 0 else "BELUM_LUNAS",
        }

    # ==================================================================
    # PUBLIC — hitung pembayaran yang masuk
    # ==================================================================
    def summary_pembayaran(
        self,
        sheet: str | None = None,
        *,
        start_date: Any = None,
        end_date: Any = None,
    ) -> dict[str, Any]:
        """Hitung total pembayaran yang masuk (user-input)."""
        where = ["COALESCE(transaksi._to_num(pembayaran), 0) <> 0"]
        params: dict[str, Any] = {}
        if sheet:
            where.append("LOWER(nama_agen) = LOWER(:sheet)")
            params["sheet"] = str(sheet).strip()
        start_norm = self._normalize_tanggal(start_date) if start_date else None
        end_norm = self._normalize_tanggal(end_date) if end_date else None
        if start_norm:
            where.append("transaksi._to_date(tanggal) >= :start")
            params["start"] = start_norm
        if end_norm:
            where.append("transaksi._to_date(tanggal) <= :end")
            params["end"] = end_norm

        sql = text(
            "SELECT nama_agen, COUNT(*) AS row_count, "
            "       COALESCE(SUM(transaksi._to_num(pembayaran)), 0) AS total "
            "  FROM transaksi.staging_master "
            f" WHERE {' AND '.join(where)} "
            " GROUP BY nama_agen ORDER BY nama_agen"
        )
        with self._engine.connect() as conn:
            rows = conn.execute(sql, params).fetchall()

        per_agent = [
            {
                "nama_agen": str(r[0] or ""),
                "row_count": int(r[1] or 0),
                "total_pembayaran": float(r[2] or 0),
            }
            for r in rows
        ]
        return {
            "sheet": sheet or "*",
            "start_date": start_norm.isoformat() if start_norm else None,
            "end_date": end_norm.isoformat() if end_norm else None,
            "per_agent": per_agent,
            "total_pembayaran": sum(a["total_pembayaran"] for a in per_agent),
            "total_rows": sum(a["row_count"] for a in per_agent),
        }

    # ==================================================================
    # PUBLIC — list & total (backward-compat)
    # ==================================================================
    def list_payments(self, sheet_name: str | None = None):
        where = ["COALESCE(transaksi._to_num(pembayaran), 0) <> 0"]
        params: dict[str, Any] = {}
        if sheet_name:
            where.append("nama_agen = :sheet")
            params["sheet"] = sheet_name
        sql = text(
            "SELECT master_id, nama_agen, tanggal, nama_customer, "
            "       pembayaran "
            "  FROM transaksi.staging_master "
            f" WHERE {' AND '.join(where)} "
            " ORDER BY nama_agen, transaksi._to_date(tanggal), master_id"
        )
        with self._engine.connect() as conn:
            rows = conn.execute(sql, params).fetchall()
        out: list[dict[str, Any]] = []
        for r in rows:
            m = dict(r._mapping)
            out.append({
                "sheet": str(m["nama_agen"] or ""),
                "agent": str(m["nama_agen"] or ""),
                "sub_agent": str(m["nama_customer"] or ""),
                "master_id": int(m["master_id"]),
                "tanggal": str(m["tanggal"] or ""),
                "nama_customer": str(m["nama_customer"] or ""),
                "payment": float(parse_number(m["pembayaran"]) or 0),
                "pembayaran_text": str(m["pembayaran"] or ""),
            })
        return out

    def total(self, sheet_name: str | None = None) -> float:
        return float(
            self.summary_pembayaran(sheet_name)["total_pembayaran"]
        )

    # ==================================================================
    # INTERNAL
    # ==================================================================
    def _record_by_master_id(
        self,
        *,
        master_id: int,
        amount: Decimal,
        sheet: str,
    ) -> dict[str, Any]:
        with self._engine.connect() as conn:
            row = conn.execute(text(
                "SELECT master_id, tanggal, nama_customer, pembayaran, "
                "       kristal, serut, harga, jumlah "
                "  FROM transaksi.staging_master WHERE master_id = :id"
            ), {"id": master_id}).fetchone()
        if row is None:
            raise ValueError(f"master_id={master_id} tidak ditemukan.")

        target_row = dict(row._mapping)
        current_text = str(target_row.get("pembayaran") or "").strip()
        current_num = Decimal(str(parse_number(current_text) or 0))
        new_num = current_num + amount
        new_text = (
            str(int(new_num))
            if new_num == new_num.to_integral_value()
            else f"{new_num:g}"
        )

        with self._engine.begin() as conn:
            res = conn.execute(text(
                "UPDATE transaksi.staging_master "
                "   SET pembayaran = :v, update_at = now() "
                " WHERE master_id = :id"
            ), {"v": new_text, "id": master_id})
            if (res.rowcount or 0) == 0:
                raise ValueError(
                    f"Row master_id={master_id} tidak ditemukan saat UPDATE."
                )

        self._enqueue_pembayaran_push(
            master_id=master_id,
            sheet=sheet,
            target_row=target_row,
            new_value=new_text,
        )

        return {
            "master_id": master_id,
            "sheet": sheet,
            "tanggal": str(target_row.get("tanggal") or ""),
            "nama_customer": str(target_row.get("nama_customer") or ""),
            "amount": float(amount),
            "payment_previous": float(current_num),
            "payment": float(new_num),
            "payment_text": new_text,
        }

    @staticmethod
    def _normalize_tanggal(value: Any):
        if value is None or str(value).strip() == "":
            return None
        return parse_date_loose(value)

    @staticmethod
    def _amount(value: Any) -> Decimal:
        try:
            amount = Decimal(
                str(value).replace(",", "").replace("Rp", "").strip()
            )
        except (InvalidOperation, AttributeError, TypeError):
            amount = Decimal("0")
        if amount <= 0:
            raise ValueError("amount wajib berupa angka lebih dari 0.")
        return amount

    def _find_rows(
        self,
        sheet: str,
        tanggal_norm,
        customer: str | None,
    ) -> list[dict[str, Any]]:
        where = [
            "LOWER(nama_agen) = LOWER(:sheet)",
            "transaksi._to_date(tanggal) = :tgl",
        ]
        params: dict[str, Any] = {"sheet": sheet, "tgl": tanggal_norm}
        if customer:
            where.append(
                "LOWER(TRIM(nama_customer)) = LOWER(TRIM(:cust))"
            )
            params["cust"] = str(customer).strip()
        sql = text(
            "SELECT master_id, tanggal, nama_customer, pembayaran, "
            "       kristal, serut, harga, jumlah "
            "  FROM transaksi.staging_master "
            f" WHERE {' AND '.join(where)} "
            " ORDER BY master_id"
        )
        with self._engine.connect() as conn:
            return [
                dict(r._mapping) for r in conn.execute(sql, params).fetchall()
            ]

    def _enqueue_pembayaran_push(
        self,
        *,
        master_id: int,
        sheet: str,
        target_row: dict[str, Any],
        new_value: str,
    ) -> None:
        try:
            from src.sync.outbox import OutboxRepository
            outbox = OutboxRepository(self._engine)
            outbox.enqueue(
                schema_name="transaksi",
                table_name="staging_master",
                op="UPDATE",
                key={"master_id": int(master_id)},
                payload={
                    "_push_target": "pembayaran_column_J",
                    "agen": str(sheet),
                    "new": {"pembayaran": new_value},
                    "row_identity": {
                        "tanggal": str(
                            target_row.get("tanggal") or ""
                        ).strip(),
                        "agen": str(
                            target_row.get("nama_customer") or ""
                        ).strip(),
                    },
                },
                origin="PG",
            )
            log.info(
                "Enqueue pembayaran push OK master_id=%s agen=%r.",
                master_id, sheet,
            )
        except Exception as exc:
            log.warning(
                "Enqueue pembayaran push gagal master_id=%s: %s",
                master_id, exc,
            )

PembayaranService = PaymentService

__all__ = ["PaymentService", "PembayaranService"]
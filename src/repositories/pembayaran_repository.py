# /home/nitesane98/Documents/Sistadim-ERP/src/repositories/pembayaran_repository.py
from __future__ import annotations

from src.adapters.spreadsheet_b.transaksi import BPaymentLedgerAdapter


class PaymentRepository:
    """Compatibility facade untuk pembayaran dari PostgreSQL (transaksi.*).

    [FIX A4-1] `get_by_date()` dan `get_by_receipt()` sekarang melakukan
    lookup langsung via adapter (bukan lewat `all()` yang memfilter
    `payment != 0`). Baris pembayaran bernilai 0 tetap dapat ditemukan
    untuk keperluan audit/verifikasi.
    """

    WORKSHEET_NAME = None
    ID_COLUMN = "id_pembayaran"
    DATE_COLUMN = "tanggal"
    RECEIPT_COLUMN = "id_penerimaan"

    def __init__(self, repository=None, query=None, adapter=None):
        self.adapter = adapter or BPaymentLedgerAdapter()

    def sheets(self):
        return self.adapter.client.request("LIST_SHEETS", "", source="B") or []

    def all(self):
        return [p for s in self.sheets() for p in self.adapter.payments(s)]

    def headers(self):
        return []

    def _iter_all_rows(self):
        """Iterasi semua baris ledger (termasuk payment == 0)."""
        from src.adapters.spreadsheet_b.transaksi import (
            BCustomerLedger, dec, pick,
        )
        for sheet in self.sheets():
            ledger = BCustomerLedger(
                sheet, self.adapter.client, self.adapter.discovery,
            )
            for r in ledger.rows():
                yield {
                    "sheet": r.sheet,
                    "agent": r.sheet,
                    "sub_agent": r.sub_agent,
                    "row_number": r.row_number,
                    "record_id": r.record_id,
                    "payment": float(dec(pick(r.data, "payment"))),
                    "data": r.data,
                }

    def get_by_date(self, date):
        target = str(date or "").strip()
        if not target:
            return []
        return [
            row for row in self._iter_all_rows()
            if target in str(row["data"].get("TANGGAL", ""))
        ]

    def get_by_receipt(self, receipt):
        target = str(receipt or "").strip()
        if not target:
            return []
        return [
            row for row in self._iter_all_rows()
            if target in str(row["data"].get("id_penerimaan", ""))
        ]

    def get_by_id(self, value):
        raise ValueError(
            'Pembayaran merupakan data ledger PostgreSQL; '
            'lookup id_pembayaran fisik belum tersedia. Perlu verifikasi.'
        )

    def insert(self, data):
        raise ValueError(
            'CREATE pembayaran langsung tidak diizinkan; '
            'pembayaran harus mengikuti alokasi dan status VERIFIED.'
        )

    def update_by_id(self, value, data):
        raise ValueError(
            'UPDATE pembayaran langsung tidak diizinkan; gunakan alur pembayaran.'
        )

    def delete_by_id(self, value):
        raise ValueError(
            'DELETE pembayaran tidak diizinkan; gunakan CANCEL/reversal.'
        )


PembayaranRepository = PaymentRepository
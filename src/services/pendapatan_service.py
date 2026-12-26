# /home/nitesane98/Documents/Sistadim-ERP/src/services/pendapatan_service.py
"""Receivable service + business rules piutang.

[OPSI-A-BATCH-SUMMARY]
    `piutang_berjalan` dan `outstanding` per sheet = Σ
    `transaksi.batch_summary.outstanding` via `InvoiceService.business_rows()`.

    Sebelumnya:
      * `outstanding` = `max(Σ total_invoice − Σ pembayaran, 0)` — clamped,
        mengabaikan overpaid.
      * `piutang_berjalan` = `running_receivable` dari baris terakhir
        (kolom L source), bukan FIFO.
    Keduanya berbeda dari `invoice_report.py`. Opsi A menyatukan.

    Field summary yang dipertahankan (kontrak pemanggil):
        sheet, sub_agent, invoice_count, invoice_total, payment_total,
        piutang_berjalan, outstanding, last_transaction_date, due_date,
        invoice_marker

[FIX A5-3] Tetap menggunakan `.get()` untuk kompatibilitas adapter
    alternatif.
"""
from __future__ import annotations

from typing import Any


DEFAULT_DUE_HORIZON_DAYS = 30


# ============================================================
# Business rules (module-level, kompatibilitas pemanggil lama)
# ============================================================
def compute_running_receivable(
    previous_running: float, jumlah: float, pembayaran: float,
) -> float:
    return previous_running + jumlah - pembayaran


def apply_payment(
    sisa_piutang: float, akumulasi_bayar: float, pembayaran: float,
) -> tuple[float, float]:
    return sisa_piutang - pembayaran, akumulasi_bayar + pembayaran


def is_unpaid_sheet(running_receivable: float, invoice_marker: str) -> bool:
    if str(invoice_marker or "").strip().upper() == "LUNAS":
        return False
    return running_receivable != 0


# ============================================================
# Service
# ============================================================
class ReceivableService:
    """Ringkasan piutang per sheet agen dari ledger komersial B (PostgreSQL)."""

    def __init__(self, invoice_adapter=None, payment_adapter=None):
        if invoice_adapter is None or payment_adapter is None:
            from src.adapters.spreadsheet_b.transaksi import (
                BInvoiceLedgerAdapter,
                BPaymentLedgerAdapter,
            )
            invoice_adapter = invoice_adapter or BInvoiceLedgerAdapter()
            payment_adapter = payment_adapter or BPaymentLedgerAdapter()
        self.invoice = invoice_adapter
        self.payment = payment_adapter

    def list_sheets(self) -> list[str]:
        return self.invoice.list_sheets()

    def summary(self, sheet_name, *, sub_agent=None):
        """Ringkasan per sheet.

        [OPSI-A-BATCH-SUMMARY]
            piutang_berjalan = outstanding = Σ batch_summary.outstanding
            (FIFO, termasuk batch in-progress). Konsisten dengan
            `invoice_report.py`.
        """
        from src.services.invoice_service import InvoiceService

        try:
            invoice_svc = InvoiceService(adapter=self.invoice)
            rows = invoice_svc.business_rows(
                sheet_name, sub_agent=sub_agent,
            )
        except Exception:
            rows = []

        total_invoice = sum(float(r.get("total_invoice") or 0) for r in rows)
        total_payment = sum(float(r.get("pembayaran") or 0) for r in rows)
        piutang = sum(float(r.get("outstanding") or 0) for r in rows)

        # Baris terakhir untuk konteks tanggal/jatuh tempo/sub_agen/status.
        last_date = ""
        last_due = ""
        last_sub = ""
        last_marker = ""
        if rows:
            def _sort_key(r):
                return (
                    str(r.get("tanggal") or ""),
                    str(r.get("batch_id") or ""),
                )
            rows_sorted = sorted(rows, key=_sort_key)
            last = rows_sorted[-1]
            last_date = str(last.get("tanggal") or "")
            last_due = str(last.get("jatuh_tempo") or "")
            last_sub = str(last.get("sub_agen") or "")
            # [OPSI-A] `status` computed menggantikan `invoice_marker` raw.
            last_marker = str(last.get("status") or "")

        return {
            "sheet": sheet_name,
            "sub_agent": last_sub,
            "invoice_count": len(rows),
            "invoice_total": total_invoice,
            "payment_total": total_payment,
            "piutang_berjalan": piutang,      # [OPSI-A] Σ FIFO outstanding
            "outstanding": piutang,           # [OPSI-A] sama dengan piutang
            "last_transaction_date": last_date,
            "due_date": last_due,
            "invoice_marker": last_marker,
        }


# === [POINT A.5] Alias: receivable → pendapatan ===
PendapatanService = ReceivableService


__all__ = [
    "ReceivableService",
    "PendapatanService",
    "DEFAULT_DUE_HORIZON_DAYS",
    "compute_running_receivable",
    "apply_payment",
    "is_unpaid_sheet",
]
# /home/nitesane98/Documents/Sistadim-ERP/src/services/piutang_service.py
"""Domain service piutang (receivable).

[OPSI-A-BATCH-SUMMARY]
    `piutang_berjalan` per sub_agen = Σ `transaksi.batch_summary.outstanding`
    untuk seluruh batch milik sub_agen tersebut — termasuk batch in-progress.

    Sebelumnya `piutang_berjalan` dihitung dari `Σ H_closed − Σ J`
    (hanya batch dengan `invoice_receivable > 0`). Itu berbeda dari
    `invoice_report.py` yang memakai FIFO outstanding (dari `batch_summary`).
    Opsi A menyatukan keduanya — konsisten dengan instruksi B.6/B.7.

    Sumber angka:
      * `kristal`, `serut`, `harga`, `jumlah`, `pembayaran`, `tanggal`
        → tetap agregat `staging_master` via `BInvoiceLedgerAdapter.rows()`
          (karena `batch_summary` tidak menyimpan komponen per transaksi).
      * `piutang_berjalan`, `invoice_count`
        → `InvoiceService.business_rows(sheet, sub_agent=X)` yang membaca
          `batch_summary` (FIFO) via `v_ledger_b`.
"""
from __future__ import annotations

from collections import defaultdict
from typing import Any

from src.adapters.spreadsheet_b.transaksi import (
    BInvoiceLedgerAdapter,
    dec,
    pick,
    row_total,
)


class PiutangService:
    """Ringkasan piutang per sub_agen dari ledger komersial B (PostgreSQL)."""

    def __init__(self, adapter: BInvoiceLedgerAdapter | None = None):
        self.adapter = adapter or BInvoiceLedgerAdapter()

    # ------------------------------------------------------------------
    # Discovery
    # ------------------------------------------------------------------
    def list_sheets(self) -> list[str]:
        return self.adapter.list_sheets()

    # ------------------------------------------------------------------
    # Ringkasan per sub_agen — Opsi A
    # ------------------------------------------------------------------
    def summary_per_sub_agent(self, sheet_name: str) -> list[dict[str, Any]]:
        """Satu baris per sub_agen pada sheet agen tertentu.

        Return field (semua dipertahankan dari versi lama):
            tanggal, agen, sub_agen, kristal, serut, harga, jumlah,
            pembayaran, piutang_berjalan, invoice_count

        Perubahan [OPSI-A-BATCH-SUMMARY]:
            - `piutang_berjalan` = Σ `batch_summary.outstanding` per sub_agen
            - `invoice_count`     = len(`business_rows(sheet, sub_agent)`)
        """
        rows = self.adapter.rows(sheet_name)
        if not rows:
            return []

        # Lazy import — `invoice_service` tidak mengimpor `piutang_service`,
        # sehingga import di sini tidak menimbulkan siklus.
        from src.services.invoice_service import InvoiceService

        invoice_svc = InvoiceService(adapter=self.adapter)

        groups: dict[str, list] = defaultdict(list)
        for row in rows:
            key = str(row.sub_agent or "").strip() or sheet_name
            groups[key].append(row)

        out: list[dict[str, Any]] = []
        for sub_agen in sorted(groups.keys(), key=lambda s: s.casefold()):
            sub_rows = groups[sub_agen]

            kristal_total = 0.0
            serut_total = 0.0
            jumlah_total = 0.0
            pembayaran_total = 0.0
            for r in sub_rows:
                kristal_total += float(dec(pick(r.data, "crystal")))
                serut_total += float(dec(pick(r.data, "shaved")))
                jumlah_total += float(row_total(r.data))
                pembayaran_total += float(dec(pick(r.data, "payment")))

            last_data = sub_rows[-1].data
            harga = float(dec(pick(last_data, "price")))
            tanggal = pick(last_data, "date", "")

            # [OPSI-A-BATCH-SUMMARY] piutang + invoice_count dari FIFO.
            # Fail-closed: kegagalan → 0/0 (bukan exception ke pemanggil).
            piutang_berjalan = 0.0
            invoice_count = 0
            try:
                batches = invoice_svc.business_rows(
                    sheet_name, sub_agent=sub_agen,
                )
                invoice_count = len(batches)
                piutang_berjalan = sum(
                    float(b.get("outstanding") or 0) for b in batches
                )
            except Exception:
                piutang_berjalan = 0.0
                invoice_count = 0

            out.append({
                "tanggal": str(tanggal) if tanggal else "",
                "agen": sheet_name,
                "sub_agen": sub_agen,
                "kristal": kristal_total,
                "serut": serut_total,
                "harga": harga,
                "jumlah": jumlah_total,
                "pembayaran": pembayaran_total,
                "piutang_berjalan": piutang_berjalan,
                "invoice_count": invoice_count,
            })

        return out


__all__ = ["PiutangService"]
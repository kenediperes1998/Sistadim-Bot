# /home/nitesane98/Documents/Sistadim-ERP/src/services/customer_service.py
"""Customer service + logika bisnis keterangan agen.

[INTEGRASI-BATCH-SUMMARY] `list_agent_summaries()` sekarang memakai
`invoice_status_service` sebagai satu-satunya sumber klasifikasi status
(konsisten dengan `invoice_report.py`). Sebelumnya fungsi lokal
`classify_agent_status` mendefinisikan ulang aturan yang sudah ada di
`invoice_status_service`.

Status enum (sama dengan invoice_report):
    BUKAN_INVOICE, LUNAS, LEBIH_BAYAR, BELUM_LUNAS, LANCAR,
    JATUH_TEMPO, PERINGATAN_3_HARI, CASH_CPB
"""
from __future__ import annotations

from datetime import date
from typing import Any

from src.cache.decorators import cache_invalidate
from src.database.exceptions import (
    DatabaseValidationError,
    DuplicateRecordError,
)
from src.repositories.customer_repository import CustomerRepository
from src.services import invoice_status_service as _iss
from src.services.invoice_service import InvoiceService
from src.services.query_filter import parse_date as _qf_parse_date


class CustomerService:
    """Business service untuk pengelolaan customer + agregasi per-agen."""

    def __init__(
        self,
        customer_repository=None,
        invoice_service: InvoiceService | None = None,
    ):
        self._repository = customer_repository
        self._invoice_service = invoice_service

    @property
    def repository(self):
        if self._repository is None:
            self._repository = CustomerRepository()
        return self._repository

    @repository.setter
    def repository(self, value):
        self._repository = value

    @property
    def invoice_service(self) -> InvoiceService:
        if self._invoice_service is None:
            self._invoice_service = InvoiceService()
        return self._invoice_service

    @invoice_service.setter
    def invoice_service(self, value):
        self._invoice_service = value

    # ==================================================================
    # CRUD — dipertahankan 100%
    # ==================================================================
    def list_customers(self) -> list[dict[str, Any]]:
        return self.repository.all()

    def list_active_customers(self) -> list[dict[str, Any]]:
        return self.repository.get_by_status("AKTIF")

    def list_inactive_customers(self) -> list[dict[str, Any]]:
        return self.repository.get_by_status("NONAKTIF")

    def get_customer(self, customer_id: str) -> dict[str, Any]:
        if not customer_id or not str(customer_id).strip():
            raise DatabaseValidationError("customer_id wajib diisi.")
        return self.repository.get_by_id(customer_id)

    def get_customer_by_code(
        self, customer_code: str,
    ) -> dict[str, Any] | None:
        if not customer_code or not str(customer_code).strip():
            raise DatabaseValidationError("customer_code wajib diisi.")
        return self.repository.get_by_code(customer_code)

    def has_customer_code(self, customer_code: str) -> bool:
        if not customer_code or not str(customer_code).strip():
            raise DatabaseValidationError("customer_code wajib diisi.")
        return self.repository.exists_by_code(customer_code)

    @cache_invalidate(domain="customers", namespace=True)
    def create_customer(self, data: dict[str, Any]) -> dict[str, Any]:
        self._validate_customer_data(data)
        customer_code = str(data.get("kode_pelanggan", "")).strip()
        if self.repository.exists_by_code(customer_code):
            raise DuplicateRecordError(
                f"kode_pelanggan '{customer_code}' sudah digunakan."
            )
        return self.repository.create(data)

    @cache_invalidate(domain="customers", namespace=True)
    def update_customer(
        self, customer_id: str, data: dict[str, Any],
    ) -> dict[str, Any]:
        if not customer_id or not str(customer_id).strip():
            raise DatabaseValidationError("customer_id wajib diisi.")
        self._validate_customer_data(
            data, require_id=False, require_all_fields=False,
        )
        customer_code = data.get("kode_pelanggan")
        if customer_code is not None:
            customer_code = str(customer_code).strip()
            existing = self.repository.get_by_code(customer_code)
            if (
                existing is not None
                and str(existing.get("customer_id", "")) != str(customer_id)
            ):
                raise DuplicateRecordError(
                    f"kode_pelanggan '{customer_code}' sudah digunakan."
                )
        return self.repository.update(customer_id, data)

    @cache_invalidate(domain="customers", namespace=True)
    def delete_customer(self, customer_id: str) -> None:
        if not customer_id or not str(customer_id).strip():
            raise DatabaseValidationError("customer_id wajib diisi.")
        self.repository.delete(customer_id)

    @staticmethod
    def _validate_customer_data(
        data: dict[str, Any],
        require_id: bool = True,
        require_all_fields: bool = True,
    ) -> None:
        if not isinstance(data, dict):
            raise DatabaseValidationError(
                "Data customer harus berupa dictionary."
            )
        if not data:
            raise DatabaseValidationError("Data customer tidak boleh kosong.")
        if require_id:
            if not str(data.get("customer_id", "")).strip():
                raise DatabaseValidationError("customer_id wajib diisi.")
        if require_all_fields:
            if not str(data.get("kode_pelanggan", "")).strip():
                raise DatabaseValidationError("kode_pelanggan wajib diisi.")

    # ==================================================================
    # [INTEGRASI-BATCH-SUMMARY] Agregasi per-agen.
    #
    # Perubahan dari versi sebelumnya:
    #   - TIDAK ada `classify_agent_status` lokal (dihapus).
    #   - Status per batch = `_iss.compute_invoice_status(...)` — identik
    #     dengan yang dipakai `invoice_report.py::_to_batch_row()`.
    #   - Status per agen = `_iss.compute_agent_status([...])` — prioritaskan
    #     status terberat.
    #   - Keterangan naratif memakai `_iss.invoice_catatan()` untuk
    #     konsistensi output.
    # ==================================================================
    def list_agent_summaries(
        self, today: date | None = None,
    ) -> list[dict[str, Any]]:
        today = today or date.today()

        agents: list[str] = []
        try:
            for row in (self.list_customers() or []):
                name = str((row or {}).get("nama_customer") or "").strip()
                if name:
                    agents.append(name)
        except Exception:
            agents = []

        blocks: list[dict[str, Any]] = []
        for agent in agents:
            try:
                rows = self.invoice_service.business_rows(
                    agent, today=today,
                )
            except Exception:
                rows = []

            if not rows:
                blocks.append({
                    "agen": agent,
                    "status": _iss.STATUS_LUNAS,
                    "invoice_count": 0,
                    "total_invoice": 0.0,
                    "total_pembayaran": 0.0,
                    "sisa": 0.0,
                    "overdue_count": 0,
                    "overdue_days": 0,
                    "keterangan": "Belum ada invoice.",
                    "tanggal_terakhir": None,
                })
                continue

            total_invoice = 0.0
            total_pembayaran = 0.0
            sisa = 0.0
            overdue_count = 0
            max_days = 0
            last_date: date | None = None
            batch_statuses: list[str] = []

            for r in rows:
                total_invoice += float(r.get("total_invoice") or 0)
                total_pembayaran += float(r.get("pembayaran") or 0)
                outstanding = float(r.get("outstanding") or 0)
                sisa += outstanding

                d_tgl = _qf_parse_date(r.get("tanggal"), serial=True)
                if d_tgl and (last_date is None or d_tgl > last_date):
                    last_date = d_tgl

                # Per-batch status: SAMA dengan invoice_report._to_batch_row
                batch_status = _iss.compute_invoice_status(
                    total_invoice=float(r.get("total_invoice") or 0),
                    outstanding=outstanding,
                    amount_paid=float(r.get("amount_paid") or 0),
                    due_date=_qf_parse_date(r.get("jatuh_tempo"), serial=True),
                    evaluation_date=today,
                    next_invoice_exists=bool(r.get("__next_invoice_exists"))
                        if "__next_invoice_exists" in r
                        else bool(r.get("next_invoice_exists")),
                )
                batch_statuses.append(batch_status)

                if batch_status in (
                    _iss.STATUS_JATUH_TEMPO,
                    _iss.STATUS_PERINGATAN_3_HARI,
                    _iss.STATUS_CASH_CPB,
                ):
                    overdue_count += 1
                    due = _qf_parse_date(r.get("jatuh_tempo"), serial=True)
                    if due is not None:
                        days = (today - due).days
                        if days > max_days:
                            max_days = days

            status = _iss.compute_agent_status(batch_statuses)
            keterangan = self.build_agent_keterangan(
                status=status,
                sisa=sisa,
                overdue_count=overdue_count,
                overdue_days=max_days,
                total_pembayaran=total_pembayaran,
                running_balance=float(
                    sum(float(r.get("running_balance") or 0) for r in rows)
                ),
            )

            blocks.append({
                "agen": agent,
                "status": status,
                "invoice_count": len(rows),
                "total_invoice": total_invoice,
                "total_pembayaran": total_pembayaran,
                "sisa": sisa,
                "overdue_count": overdue_count,
                "overdue_days": max_days,
                "keterangan": keterangan,
                "tanggal_terakhir": last_date,
            })

        blocks.sort(key=lambda b: (-float(b["sisa"]), str(b["agen"])))
        return blocks

    @staticmethod
    def build_agent_keterangan(
        *,
        status: str,
        sisa: float,
        overdue_count: int,
        overdue_days: int,
        total_pembayaran: float,
        running_balance: float = 0.0,
    ) -> str:
        """Bangun keterangan naratif per-agen — konsisten dengan
        `invoice_status_service.invoice_catatan()`."""
        if status == _iss.STATUS_LUNAS:
            if running_balance < -_iss.AMOUNT_TOLERANCE:
                return "Lunas (kelebihan bayar)."
            return "Pembayaran lunas."
        if status == _iss.STATUS_LEBIH_BAYAR:
            return "Pembayaran melebihi total invoice (overpaid)."
        if status == _iss.STATUS_BUKAN_INVOICE:
            return "Belum ada invoice terbit."
        if status == _iss.STATUS_BELUM_LUNAS:
            return "Belum ada jatuh tempo terdaftar."
        if status == _iss.STATUS_LANCAR:
            return "Belum jatuh tempo, masih dalam termin. Status LANCAR."
        if status == _iss.STATUS_JATUH_TEMPO:
            return "Invoice dalam window 3 hari setelah jatuh tempo."
        if status == _iss.STATUS_PERINGATAN_3_HARI:
            return (
                f"Tunggakan {overdue_count} invoice lewat jatuh tempo "
                f"≥ 3 hari (maks {overdue_days} hari)."
            )
        if status == _iss.STATUS_CASH_CPB:
            return (
                f"Tunggakan {overdue_count} invoice lewat jatuh tempo ≥ 3 "
                f"hari, belum ada pembayaran, invoice berikutnya sudah "
                f"terbit. Status CASH_CPB."
            )
        return "-"


__all__ = ["CustomerService"]
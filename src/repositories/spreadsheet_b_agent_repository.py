# /home/nitesane98/Documents/Sistadim-ERP/src/repositories/spreadsheet_b_agent_repository.py
from __future__ import annotations

from typing import Any

from src.adapters.spreadsheet_b.transaksi import (
    AGENT_SHEETS,
    BCustomerLedger,
    BInvoiceLedgerAdapter,
    BSheetDiscovery,
    exact_text,
    pick,
)
from src.database.connection import get_database_client as get_client
from src.database.exceptions import DatabaseValidationError


class SpreadsheetBAgentRepository:
    """Repository Spreadsheet B berbasis sheet=agen dan row=record identity.

    Tidak membuat worksheet baru dan tidak mengubah nama sheet. Kolom B pada
    worksheet diperlakukan sebagai nilai sub-agen bila berbeda dari nama sheet.
    """

    SOURCE = "B"
    DATA_HEADERS = (
        "TANGGAL", "AGEN", "KRISTAL", "SERUT", "HARGA", "JUMLAH",
        "JATUH TEMPO", "CATATAN JATUH TEMPO", "PIUTANG PER INVOICE",
        "PEMBAYARAN", "KOLOM BANTU(JGN DISENTUH)", "PIUTANG BERJALAN",
        "AMBIL/KIRIM", "Komisi", "Komisi Nominal", "Saldo Komisi", "Komisi Cair",
    )
    FIELD_ALIASES = {
        "id_penjualan": None,
        "transaction_id": None,
        "tanggal_penjualan": "TANGGAL",
        "tanggal": "TANGGAL",
        "agen": "AGEN",
        "kristal": "KRISTAL",
        "serut": "SERUT",
        "product_column": None,
        "harga": "HARGA",
        "jumlah_penjualan": "JUMLAH",
        "jumlah": "JUMLAH",
        "jatuh_tempo": ("JATUH TEMPO", "PENERBITAN INVOICE"),
        "catatan_jatuh_tempo": "CATATAN JATUH TEMPO",
        "piutang_per_invoice": "PIUTANG PER INVOICE",
        "pembayaran": "PEMBAYARAN",
        "piutang_berjalan": "PIUTANG BERJALAN",
        "ambil_kirim": "AMBIL/KIRIM",
        "komisi": "Komisi",
        "komisi_nominal": "Komisi Nominal",
        "saldo_komisi": "Saldo Komisi",
        "komisi_cair": "Komisi Cair",
    }

    def __init__(self, client=None, discovery: BSheetDiscovery | None = None):
        self.client = client or get_client()
        self.discovery = discovery or BSheetDiscovery(self.client)

    def list_agents(self) -> list[str]:
        return self.discovery.sheets()

    def validate_agent(self, sheet_name: str) -> str:
        value = str(sheet_name or "").strip()
        if not value:
            raise DatabaseValidationError("Nama agen/sheet wajib diisi.")
        return self.discovery.validate_agent(value)

    @staticmethod
    def record_id(sheet_name: str, row_number: int) -> str:
        return BInvoiceLedgerAdapter.make_record_id(sheet_name, row_number)

    @staticmethod
    def split_record_id(record_id: str) -> tuple[str, int]:
        try:
            return BInvoiceLedgerAdapter.parse_record_id(record_id)
        except ValueError as exc:
            raise DatabaseValidationError(str(exc)) from exc

    def headers(self, sheet_name: str) -> list[str]:
        sheet = self.validate_agent(sheet_name)
        return self.client.request("HEADERS", sheet, source=self.SOURCE, worksheet=sheet) or []

    def all(self, sheet_name: str, *, sub_agent: str | None = None) -> list[dict[str, Any]]:
        sheet = self.validate_agent(sheet_name)
        rows = BCustomerLedger(sheet, self.client, self.discovery).rows()
        if sub_agent is not None:
            target = exact_text(sub_agent)
            rows = [row for row in rows if row.sub_agent == target]
        return [
            {
                "record_id": row.record_id,
                "sheet_name": row.sheet,
                "row_number": row.row_number,
                "agen": row.agent,
                "kolom_b": row.sub_agent,
                **row.data,
            }
            for row in rows
        ]

    def get(self, record_id: str) -> dict[str, Any]:
        sheet, row_number = self.split_record_id(record_id)
        for row in self.all(sheet):
            if row["row_number"] == row_number:
                return row
        raise DatabaseValidationError(f"Record {record_id} tidak ditemukan.")

    def create(self, sheet_name: str, data: dict[str, Any]) -> Any:
        sheet = self.validate_agent(sheet_name)
        if not isinstance(data, dict) or not data:
            raise DatabaseValidationError("Data Spreadsheet B tidak boleh kosong.")

        payload = dict(data)
        supplied_sheet = str(payload.pop("sheet_name", sheet) or sheet).strip()
        if supplied_sheet != sheet:
            raise DatabaseValidationError("sheet_name tidak boleh berbeda dari agen yang dipilih.")

        # API aplikasi memakai nama canonical, sedangkan Apps Script menerima
        # header Spreadsheet B. Jangan mengirim metadata record ke Sheets.
        payload.pop("row_number", None)
        payload.pop("record_id", None)
        payload.pop("agen", None)
        payload.pop("id_penjualan", None)
        payload.pop("transaction_id", None)
        payload.pop("product_column", None)
        sub_agent = payload.pop("kolom_b", None)
        payload["AGEN"] = exact_text(sub_agent if sub_agent not in (None, "") else sheet)

        headers = {str(header).strip(): str(header).strip() for header in self.headers(sheet)}
        normalized_headers = {str(header).strip().upper(): header for header in headers.values()}
        mapped: dict[str, Any] = {}
        for key, value in payload.items():
            target = key if key in headers else self.FIELD_ALIASES.get(key)
            candidates = target if isinstance(target, tuple) else (target,)
            target = next(
                (
                    candidate if candidate in headers
                    else normalized_headers.get(str(candidate).upper())
                )
                for candidate in candidates
                if candidate
                and (
                    candidate in headers
                    or str(candidate).upper() in normalized_headers
                )
            ) if any(
                candidate
                and (
                    candidate in headers
                    or str(candidate).upper() in normalized_headers
                )
                for candidate in candidates
            ) else None
            if not target:
                continue
            mapped[target] = value
        payload = mapped
        unknown = [key for key in payload if key not in headers]
        if unknown:
            raise DatabaseValidationError("Kolom Spreadsheet B tidak dikenal: " + ", ".join(unknown))

        if not payload.get("AGEN"):
            raise DatabaseValidationError("Kolom B/AGEN wajib diisi.")
        return self.client.request("CREATE", sheet, source=self.SOURCE, worksheet=sheet, data=payload)

    def update(self, record_id: str, data: dict[str, Any]) -> Any:
        # Bridge Apps Script saat ini mengidentifikasi UPDATE dengan kolom ID,
        # sedangkan Spreadsheet B menggunakan composite sheet:row identity dan
        # tidak memiliki kolom ID fisik. Menebak id column akan berisiko menulis
        # ke baris yang salah. Karena itu jangan melakukan UPDATE diam-diam.
        self.get(record_id)
        raise DatabaseValidationError(
            "UPDATE Spreadsheet B memerlukan dukungan row_number pada Apps Script. "
            "Tidak ada perubahan yang dilakukan. Perlu verifikasi."
        )

    def delete(self, record_id: str) -> Any:
        # Tidak ada kolom soft-delete pada schema B yang diberikan. DELETE fisik
        # dilarang dan tidak boleh digantikan dengan kolom buatan.
        self.get(record_id)
        raise DatabaseValidationError(
            "DELETE Spreadsheet B tidak dijalankan karena schema tidak menyediakan "
            "kolom soft-delete. Baris fisik tidak dihapus. Perlu verifikasi."
        )

# /home/nitesane98/Documents/Sistadim-ERP/src/database/query.py
from __future__ import annotations
from typing import Any
from src.database.repository import GoogleSheetsRepository
from src.database.exceptions import DatabaseValidationError, RecordNotFoundError


class DatabaseQuery:
    def __init__(self, worksheet_name: str, *, source: str = "A"):
        if not worksheet_name:
            raise DatabaseValidationError("worksheet_name tidak boleh kosong.")
        self.repository = GoogleSheetsRepository(worksheet_name, source=source)

    @property
    def worksheet_name(self):
        return self.repository.worksheet_name

    def headers(self):
        return self.repository.headers()

    def all(self):
        return self.repository.all()

    def find(self, column: str, value: Any):
        if not column:
            raise DatabaseValidationError("column tidak boleh kosong.")
        target = str(value or "").strip()
        rows = self.repository.find({column: target})
        return [r for r in rows if str(r.get(column, "")).strip() == target]

    def find_first(self, column, value):
        rows = self.find(column, value)
        return rows[0] if rows else None

    def require(self, column, value):
        row = self.find_first(column, value)
        if row is None:
            raise RecordNotFoundError(
                f"Record {column}='{value}' tidak ditemukan pada "
                f"'{self.worksheet_name}'."
            )
        return row

    def exists(self, column, value):
        return self.find_first(column, value) is not None

    def count(self, column=None, value=None):
        return len(self.all()) if column is None else len(self.find(column, value))

    def where(self, filters):
        if not isinstance(filters, dict):
            raise DatabaseValidationError("filters harus berupa dictionary.")
        rows = self.repository.find(filters)
        return [
            r for r in rows
            if all(str(r.get(k, "")).strip() == str(v or "").strip()
                   for k, v in filters.items())
        ]

    # --- [FIX-BUG-P0-01] API yang hilang namun dipanggil repository lain ---
    def active(self):
        """Baris dengan status AKTIF. Fail-closed: default status 'AKTIF'."""
        return self.find("status", "AKTIF")

    def inactive(self):
        """Baris dengan status NONAKTIF."""
        return self.find("status", "NONAKTIF")
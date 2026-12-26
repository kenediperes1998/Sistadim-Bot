# /home/nitesane98/Documents/Sistadim-ERP/src/adapters/spreadsheet_a/control.py

from __future__ import annotations

from src.database.repository import GoogleSheetsRepository


class AControlAdapter:
    """Adapter for Spreadsheet A control/master/RBAC worksheets."""

    def __init__(self, worksheet: str, id_column: str | None = None, client=None):
        self.repository = GoogleSheetsRepository(
            worksheet, id_column=id_column, source="A", client=client
        )

    def headers(self):
        return self.repository.headers()

    def all(self):
        return self.repository.all()

    def find(self, filters):
        return self.repository.find(filters)

    def create(self, data):
        return self.repository.create(data)

    def update(self, record_id, data):
        return self.repository.update(record_id, data)

    def delete(self, record_id):
        return self.repository.delete(record_id)

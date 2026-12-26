# /home/nitesane98/Documents/Sistadim-ERP/src/database/repository.py
from __future__ import annotations
from typing import Any
from src.config.source_routing import route
from src.database.connection import get_database_client as get_client
from src.core.exceptions import NotFoundError

class GoogleSheetsRepository:
    def __init__(
        self,
        worksheet: str | None = None,
        id_column: str | None = None,
        *,
        source: str = "A",
        worksheet_name: str | None = None,
        entity: str | None = None,
        client=None,
    ):
        # worksheet_name/entity dipertahankan sebagai kompatibilitas caller lama.
        selected = worksheet if worksheet is not None else worksheet_name
        if not selected:
            raise ValueError("worksheet wajib diisi.")
        self.worksheet_name = selected
        self.worksheet = selected
        self.id_column = id_column
        self.source = source.upper()
        # client opsional (kompatibel dengan adapter A control.py);
        # kalau tidak di-supply, pakai HaGateway singleton.
        self.client = client or get_client()

    def headers(self) -> list[str]:
        return self.client.request(
            "HEADERS", self.worksheet,
            source=self.source, worksheet=self.worksheet,
        ) or []

    def _read_rows(self, **kwargs: Any) -> list[dict[str, Any]]:
        result = self.client.request(
            "READ", self.worksheet,
            source=self.source, worksheet=self.worksheet,
            **kwargs,
        ) or {}
        # Primary & AppsScript bisa kembalikan list[dict] atau {"rows": [...]}.
        if isinstance(result, dict):
            rows = result.get("rows", [])
        elif isinstance(result, list):
            rows = result
        else:
            rows = []
        return rows if isinstance(rows, list) else []

    def all(self) -> list[dict[str, Any]]:
        return self._read_rows()

    def find(self, filters: dict[str, Any]) -> list[dict[str, Any]]:
        return self._read_rows(filters=filters)

    def get_by_id(self, id_column: str, record_id: str) -> dict[str, Any]:
        rows = self.find({id_column: record_id})
        if not rows:
            raise NotFoundError(
                f"{self.worksheet}: {id_column}={record_id} tidak ditemukan."
            )
        return rows[0]

    def get(self, record_id: str) -> dict[str, Any]:
        if not self.id_column:
            raise ValueError("id_column belum dikonfigurasi.")
        return self.get_by_id(self.id_column, record_id)

    def insert(self, data: dict[str, Any]) -> Any:
        return self.client.request(
            "CREATE", self.worksheet,
            source=self.source, worksheet=self.worksheet, data=data,
        )
    create = insert

    def update_by_id(self, id_column: str, record_id: str, data: dict[str, Any]) -> Any:
        return self.client.request(
            "UPDATE", self.worksheet,
            source=self.source, worksheet=self.worksheet,
            id_column=id_column, record_id=record_id, data=data,
        )

    def update(self, record_id: str, data: dict[str, Any]) -> Any:
        if not self.id_column:
            raise ValueError("id_column belum dikonfigurasi.")
        return self.update_by_id(self.id_column, record_id, data)

    def delete_by_id(self, id_column: str, record_id: str) -> Any:
        return self.client.request(
            "DELETE", self.worksheet,
            source=self.source, worksheet=self.worksheet,
            id_column=id_column, record_id=record_id,
        )

    def delete(self, record_id: str) -> Any:
        if not self.id_column:
            raise ValueError("id_column belum dikonfigurasi.")
        return self.delete_by_id(self.id_column, record_id)


SheetsRepository = GoogleSheetsRepository
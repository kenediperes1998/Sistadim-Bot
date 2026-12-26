# /home/nitesane98/Documents/Sistadim-ERP/src/repositories/request_repository.py

from __future__ import annotations

from typing import Any

from src.database.exceptions import DatabaseValidationError
from src.database.query import DatabaseQuery
from src.database.repository import GoogleSheetsRepository


class RequestRepository:
    """Domain repository untuk worksheet dB_request."""

    WORKSHEET_NAME = "dB_request"

    ID_COLUMN = "request_id"
    USER_ID_COLUMN = "user_id"
    WHATSAPP_COLUMN = "nomor_whatsapp"
    TYPE_COLUMN = "request_type"
    MODULE_COLUMN = "module"
    ACTION_COLUMN = "action"
    STATUS_COLUMN = "status"

    def __init__(
        self,
        repository: GoogleSheetsRepository | None = None,
        query: DatabaseQuery | None = None,
    ):
        self.repository = repository or GoogleSheetsRepository(
            self.WORKSHEET_NAME
        )
        self.query = query or DatabaseQuery(
            self.WORKSHEET_NAME
        )

    def headers(self) -> list[str]:
        return self.repository.headers()

    def all(self) -> list[dict[str, Any]]:
        return self.repository.all()

    def get_by_id(
        self,
        request_id: str,
    ) -> dict[str, Any]:
        if not request_id or not str(request_id).strip():
            raise DatabaseValidationError(
                "request_id wajib diisi."
            )

        return self.repository.get_by_id(
            id_column=self.ID_COLUMN,
            record_id=str(request_id).strip(),
        )

    def get_by_user(
        self,
        user_id: str,
    ) -> list[dict[str, Any]]:
        if not user_id or not str(user_id).strip():
            raise DatabaseValidationError(
                "user_id wajib diisi."
            )

        return self.query.find(
            column=self.USER_ID_COLUMN,
            value=str(user_id).strip(),
        )

    def get_by_whatsapp(
        self,
        nomor_whatsapp: str,
    ) -> list[dict[str, Any]]:
        if not nomor_whatsapp or not str(nomor_whatsapp).strip():
            raise DatabaseValidationError(
                "nomor_whatsapp wajib diisi."
            )

        return self.query.find(
            column=self.WHATSAPP_COLUMN,
            value=str(nomor_whatsapp).strip(),
        )

    def get_by_status(
        self,
        status: str,
    ) -> list[dict[str, Any]]:
        if not status or not str(status).strip():
            raise DatabaseValidationError(
                "status wajib diisi."
            )

        return self.query.find(
            column=self.STATUS_COLUMN,
            value=str(status).strip(),
        )

    def get_by_module(
        self,
        module: str,
    ) -> list[dict[str, Any]]:
        if not module or not str(module).strip():
            raise DatabaseValidationError(
                "module wajib diisi."
            )

        return self.query.find(
            column=self.MODULE_COLUMN,
            value=str(module).strip(),
        )

    def get_by_action(
        self,
        action: str,
    ) -> list[dict[str, Any]]:
        if not action or not str(action).strip():
            raise DatabaseValidationError(
                "action wajib diisi."
            )

        return self.query.find(
            column=self.ACTION_COLUMN,
            value=str(action).strip(),
        )

    def exists_by_id(
        self,
        request_id: str,
    ) -> bool:
        if not request_id or not str(request_id).strip():
            raise DatabaseValidationError(
                "request_id wajib diisi."
            )

        return self.query.exists(
            column=self.ID_COLUMN,
            value=str(request_id).strip(),
        )

    def create(
        self,
        data: dict[str, Any],
    ) -> dict[str, Any]:
        if not isinstance(data, dict):
            raise DatabaseValidationError(
                "Data request harus berupa dictionary."
            )

        if not data:
            raise DatabaseValidationError(
                "Data request tidak boleh kosong."
            )

        return self.repository.insert(data)

    def update(
        self,
        request_id: str,
        data: dict[str, Any],
    ) -> dict[str, Any]:
        if not request_id or not str(request_id).strip():
            raise DatabaseValidationError(
                "request_id wajib diisi."
            )

        if not isinstance(data, dict):
            raise DatabaseValidationError(
                "Data update harus berupa dictionary."
            )

        if not data:
            raise DatabaseValidationError(
                "Data update request tidak boleh kosong."
            )

        return self.repository.update_by_id(
            id_column=self.ID_COLUMN,
            record_id=str(request_id).strip(),
            data=data,
        )

    def delete(
        self,
        request_id: str,
    ) -> None:
        if not request_id or not str(request_id).strip():
            raise DatabaseValidationError(
                "request_id wajib diisi."
            )

        self.repository.delete_by_id(
            id_column=self.ID_COLUMN,
            record_id=str(request_id).strip(),
        )
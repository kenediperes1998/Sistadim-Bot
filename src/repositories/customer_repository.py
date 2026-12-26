# /home/nitesane98/Documents/Sistadim-ERP/src/repositories/customer_repository.py
"""[FIX-INTEGRASI-3] Customer = nama sheet agen di Spreadsheet B.

Sebelumnya `get_by_status`, `get_by_whatsapp`, `create`, `update`, dan
`delete` mengakses worksheet `dB_customer` yang TIDAK ADA pada arsitektur
final. `dB_customer` bukan anggota `B_SOURCE_TABLES` di
`src/sync/mapping.py`, sehingga setiap panggilan ke gateway READ/CREATE
untuk worksheet tersebut menghasilkan `GatewayError` → endpoint
`/customers/active` dan `/customers/inactive` selalu HTTP 500.

Setelah perbaikan:
  * Semua READ bekerja murni dari `LIST_SHEETS` Spreadsheet B (source B).
  * Status default seluruh agen = "AKTIF" (data-driven: `dB_users`-style
    status tidak tersimpan di sheet B).
  * `get_by_whatsapp` mengembalikan None — tidak ada kolom WA per agen.
  * WRITE (`create`/`update`/`delete`) ditolak eksplisit karena customer
    adalah entitas turunan (derived).

Kontrak publik TIDAK berubah (nama method, signature, tipe return).
"""
from __future__ import annotations

from typing import Any

from src.cache.decorators import cached, cache_invalidate
from src.database.connection import get_database_client as get_client
from src.database.exceptions import DatabaseValidationError


class CustomerRepository:
    """Repository customer pada Spreadsheet B (sheet = agen = customer)."""

    WORKSHEET_NAME = None           # [FIX-INTEGRASI-3] derived entity
    ID_COLUMN = "customer_id"
    CODE_COLUMN = "kode_pelanggan"
    NAME_COLUMN = "nama_customer"
    WHATSAPP_COLUMN = "nomor_whatsapp"
    STATUS_COLUMN = "status"

    # [FIX-INTEGRASI-3] Status default untuk semua agen (derived).
    _DEFAULT_STATUS = "AKTIF"

    def __init__(self, repository=None, query=None, client=None):
        # `repository`/`query` dipertahankan sebagai parameter kompatibilitas
        # untuk pemanggil lama, tetapi tidak dipakai — semua data dibaca
        # langsung dari LIST_SHEETS source B.
        del repository, query
        self.client = client or get_client()

    # ------------------------------------------------------------------
    # Data source primitif
    # ------------------------------------------------------------------
    def _agent_sheets(self) -> list[str]:
        sheets = self.client.request("LIST_SHEETS", "", source="B") or []
        return [str(s).strip() for s in sheets if s and str(s).strip()]

    @classmethod
    def _shape(cls, name: str) -> dict[str, Any]:
        return {
            "customer_id": name,
            "kode_pelanggan": name,
            "nama_customer": name,
            "nomor_whatsapp": "",
            "status": cls._DEFAULT_STATUS,
        }

    # ------------------------------------------------------------------
    # READ
    # ------------------------------------------------------------------
    def headers(self) -> list[str]:
        return [
            "customer_id",
            "kode_pelanggan",
            "nama_customer",
            "nomor_whatsapp",
            "status",
        ]

    @cached(domain="customers", ttl=900, key=lambda self: "list:all")
    def all(self) -> list[dict[str, Any]]:
        return [self._shape(name) for name in self._agent_sheets()]

    @cached(domain="customers", ttl=900, key=lambda self, customer_id: f"get:id:{customer_id}")
    def get_by_id(self, customer_id) -> dict[str, Any] | None:
        if not str(customer_id or "").strip():
            raise DatabaseValidationError("customer_id wajib diisi.")
        target = str(customer_id).strip()
        for name in self._agent_sheets():
            if name == target:
                return self._shape(name)
        return None

    @cached(domain="customers", ttl=900, key=lambda self, value: f"get:code:{value}")
    def get_by_code(self, value) -> dict[str, Any] | None:
        target = str(value or "").strip()
        if not target:
            return None
        for name in self._agent_sheets():
            if name == target:
                return self._shape(name)
        return None

    @cached(domain="customers", ttl=900, key=lambda self, value: f"get:name:{value}")
    def get_by_name(self, value) -> dict[str, Any] | None:
        target = str(value or "").strip()
        if not target:
            return None
        lowered = target.lower()
        for name in self._agent_sheets():
            if name.lower() == lowered:
                return self._shape(name)
        for name in self._agent_sheets():
            if lowered in name.lower():
                return self._shape(name)
        return None

    @cached(domain="customers", ttl=900, key=lambda self, value: f"get:whatsapp:{value}")
    def get_by_whatsapp(self, value) -> dict[str, Any] | None:
        # [FIX-INTEGRASI-3] Tidak ada kolom WhatsApp per agen; lookup
        # WhatsApp tidak dapat dipetakan ke sheet name.
        del value
        return None

    @cached(domain="customers", ttl=900, key=lambda self, status: f"list:status:{status}")
    def get_by_status(self, status: str = "AKTIF") -> list[dict[str, Any]]:
        # [FIX-INTEGRASI-3] Status default = AKTIF untuk seluruh agen.
        target = str(status or "").strip().upper()
        if target in {"", self._DEFAULT_STATUS}:
            return self.all()
        return []

    @cached(domain="customers", ttl=900, key=lambda self: "list:active")
    def active(self) -> list[dict[str, Any]]:
        return self.all()

    @cached(domain="customers", ttl=900, key=lambda self: "list:inactive")
    def inactive(self) -> list[dict[str, Any]]:
        return []

    @cached(domain="customers", ttl=900, key=lambda self, value: f"exists:code:{value}")
    def exists_by_code(self, value) -> bool:
        return self.get_by_code(value) is not None

    @cached(domain="customers", ttl=900, key=lambda self, value: f"exists:whatsapp:{value}")
    def exists_by_whatsapp(self, value) -> bool:
        # [FIX-INTEGRASI-3] Tidak ada kolom WA per agen.
        del value
        return False

    # ------------------------------------------------------------------
    # WRITE — ditolak (derived entity; tidak ada worksheet dB_customer)
    # ------------------------------------------------------------------
    @cache_invalidate(domain="customers", namespace=True)
    def create(self, data: dict[str, Any]) -> dict[str, Any]:
        raise DatabaseValidationError(
            "Customer adalah data derivasi (sheet agen Spreadsheet B). "
            "CREATE tidak diizinkan; kelola agen pada Spreadsheet B."
        )

    @cache_invalidate(domain="customers", namespace=True)
    def update(self, customer_id, data: dict[str, Any]) -> dict[str, Any]:
        del customer_id, data
        raise DatabaseValidationError(
            "Customer adalah data derivasi (sheet agen Spreadsheet B). "
            "UPDATE tidak diizinkan; kelola agen pada Spreadsheet B."
        )

    @cache_invalidate(domain="customers", namespace=True)
    def delete(self, customer_id) -> dict[str, Any]:
        del customer_id
        raise DatabaseValidationError(
            "Customer adalah data derivasi (sheet agen Spreadsheet B). "
            "DELETE tidak diizinkan; nonaktifkan agen pada Spreadsheet B."
        )
# /home/nitesane98/Documents/Sistadim-ERP/src/services/produk_service.py
"""Product service + business rules katalog produk.

[POINT A.8] Nama kelas dipertahankan `ProductService` dengan alias
`ProdukService` untuk backward-compat.

[POINT A.3] Service ini mengekspos READ aktif untuk modul produk
(sesuai pemanggil di api/routes/produk.py). CREATE/UPDATE/DELETE
raise ValueError karena produk adalah derived entity.

Rule functions dipakai juga oleh sync layer (transform C).
Heavy imports lazy.
"""
from __future__ import annotations

from typing import Any


# ============================================================
# Business rules — katalog produk (module-level, tidak berubah)
# ============================================================

PRODUK_MAP: dict[str, str] = {
    "ES TANGGUNG":     "KT",
    "ES KECIL":        "KK",
    "ES KECIL (10KG)": "KK",
    "SERUT":           "SERUT 20KG",
    "KT":              "KT",
    "KK":              "KK",
    "10 KG":           "KK",
    "KRISTAL":         "KT",
}

PRODUKSI_NAME_MAP: dict[str, str] = {
    "ES KRISTAL": "KT",
    "ES SERUT":   "SERUT 20KG",
    "ES 10 KG":   "KK",
    "ES REJECT":  "REJECT",
}

PRODUCT_ALIASES: dict[str, str] = {
    "ES TANGGUNG": "Es Kristal Tanggung 20Kg",
    "ES TANGGUNG 20KG": "Es Kristal Tanggung 20Kg",
    "ES KECIL": "Es Kristal Kecil 20Kg",
    "ES KECIL 20KG": "Es Kristal Kecil 20Kg",
    "ES KECIL (10KG)": "Es Kristal Kecil 10Kg",
    "ES 10 KG": "Es Kristal Kecil 10Kg",
    "SERUT": "Es Serut 20Kg",
    "ES SERUT": "Es Serut 20Kg",
}

NON_SALEABLE: frozenset[str] = frozenset({
    "ES REJECT", "PLASTIK", "ES KRISTAL", "KRISTAL",
})

KNOWN_PRODUCTS: tuple[str, ...] = (
    "Es Kristal Kecil 20Kg",
    "Es Kristal Kecil 10Kg",
    "Es Kristal Tanggung 20Kg",
    "Es Kristal Tanggung 10Kg",
    "Es Serut 20Kg",
)


def canonical_produk_code(label: str, *, block: str = "pengiriman") -> str:
    """Kode kanonik (KT/KK/SERUT 20KG/REJECT) dari nama di Spreadsheet C."""
    key = " ".join(str(label or "").strip().upper().split())
    if not key:
        return ""
    table = PRODUKSI_NAME_MAP if block == "produksi" else PRODUK_MAP
    return table.get(key, key)


def canonical_saleable_name(label: str) -> str | None:
    key = " ".join(str(label or "").strip().upper().split())
    if not key:
        return None
    if key in NON_SALEABLE:
        return None
    if key in PRODUCT_ALIASES:
        return PRODUCT_ALIASES[key]
    return str(label).strip()


def aggregate_cctv_kristal_kecil(qty_kecil_20: float | None,
                                 qty_kecil_10: float | None) -> float:
    """KK = ES KECIL 20kg + ES KECIL 10kg."""
    return (qty_kecil_20 or 0.0) + (qty_kecil_10 or 0.0)


# ============================================================
# Service class
# ============================================================

class ProductService:
    """Fasade CRUD produk untuk api/routes/produk.py & WhatsAppCrud.

    READ  aktif (all/get_by_*).
    WRITE ditolak (produk adalah derived entity).
    """

    def __init__(self, repository=None):
        self._repository = repository

    @property
    def repository(self):
        if self._repository is None:
            from src.repositories.produk_repository import ProductRepository
            self._repository = ProductRepository(
                client=_default_client(),
            )
        return self._repository

    @repository.setter
    def repository(self, value):
        self._repository = value

    # ----------------------------------------------------------------
    # READ — API yang dipakai oleh api/routes/produk.py
    # ----------------------------------------------------------------
    def list_products(self) -> list[dict[str, Any]]:
        return self.repository.all()

    def list_active_products(self) -> list[dict[str, Any]]:
        return self.repository.active()

    def list_inactive_products(self) -> list[dict[str, Any]]:
        return self.repository.inactive()

    def get_product(self, product_id: str) -> dict[str, Any] | None:
        if not str(product_id or "").strip():
            raise ValueError("product_id wajib diisi.")
        return self.repository.get_by_id(product_id)

    def get_product_by_name(self, nama_product: str) -> dict[str, Any] | None:
        if not str(nama_product or "").strip():
            return None
        return self.repository.get_by_name(nama_product)

    def list_products_by_unit(self, satuan: str) -> list[dict[str, Any]]:
        return self.repository.get_by_unit(satuan)

    def list_products_by_type(self, type_product: str) -> list[dict[str, Any]]:
        return self.repository.get_by_type(type_product)

    # ----------------------------------------------------------------
    # WRITE — ditolak (derived entity, tidak ada tabel fisik)
    # ----------------------------------------------------------------
    def create_product(self, data: dict[str, Any]) -> dict[str, Any]:
        raise ValueError(
            "Produk adalah data derivasi (tidak ada tabel fisik `produk`). "
            "CREATE tidak diizinkan; katalog dibentuk dari KNOWN_PRODUCTS + "
            "label distinct operasional.produksi/pengiriman."
        )

    def update_product(self, product_id: str, data: dict[str, Any]) -> dict[str, Any]:
        raise ValueError(
            "Produk adalah data derivasi (tidak ada tabel fisik `produk`). "
            "UPDATE tidak diizinkan."
        )

    def delete_product(self, product_id: str) -> dict[str, Any]:
        raise ValueError(
            "Produk adalah data derivasi (tidak ada tabel fisik `produk`). "
            "DELETE tidak diizinkan."
        )

    # ----------------------------------------------------------------
    # Kompatibilitas pemanggil lama (WhatsAppCrud & lainnya)
    # ----------------------------------------------------------------
    def list(self) -> list[dict[str, Any]]:
        return self.list_products()

    def get(self, product_id: str) -> dict[str, Any] | None:
        return self.get_product(product_id)

    def create(self, data: dict[str, Any]) -> dict[str, Any]:
        return self.create_product(data)


# ----------------------------------------------------------------
# Helper lazy untuk default client (menghindari import siklik)
# ----------------------------------------------------------------
def _default_client():
    try:
        from src.database.connection import get_database_client
        return get_database_client()
    except Exception:
        return None


# === [POINT A.8] Alias: product → produk ===
ProdukService = ProductService


__all__ = [
    "ProductService",
    "ProdukService",
    "PRODUK_MAP", "PRODUKSI_NAME_MAP", "PRODUCT_ALIASES",
    "NON_SALEABLE", "KNOWN_PRODUCTS",
    "canonical_produk_code", "canonical_saleable_name",
    "aggregate_cctv_kristal_kecil",
]
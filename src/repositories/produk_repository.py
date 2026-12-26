# /home/nitesane98/Documents/Sistadim-ERP/src/repositories/produk_repository.py
"""Repository produk — derived entity (tidak ada tabel fisik `produk`).

[POINT A.8] Nama kelas dipertahankan `ProductRepository` dengan alias
`ProdukRepository` untuk backward-compat.

[POINT A.3] CRUD untuk produk mengikuti pola derived-entity codebase:
READ aktif (in-memory dari katalog runtime), CREATE/UPDATE/DELETE
raise ValueError karena tidak ada tabel fisik.

Sumber data katalog (konsisten dengan `src/config/database_schema.py`
SOURCE_REGISTRY entry `B_PRODUCT`):
  - KNOWN_PRODUCTS (hardcoded canonical)
  - label produk distinct dari operasional.produksi.nama_produk
    dan operasional.pengiriman.nama_produk (via BCProductCatalogSource)
"""
from __future__ import annotations

from time import monotonic
from typing import Any

from src.cache import get_cache_client
from src.cache.decorators import cached, cache_invalidate
from src.config.settings import settings
from src.database.connection import get_database_client as get_client
from src.database.exceptions import DatabaseValidationError
from src.adapters.spreadsheet_c.operasional import (
    CLoadingAdapter,
    CProductionAdapter,
)


# ============================================================
# Sumber katalog runtime (B/C) — tidak ada worksheet dB_produk
# ============================================================
class BCProductCatalogSource:
    """Sumber katalog produk runtime dari Spreadsheet B/C.

    L1 in-memory cache (900s) + L2 Redis cache.
    """

    _CACHE: dict[str, Any] = {"labels": [], "at": 0.0}
    _REDIS_KEY = "prod:catalog:labels"
    _L1_TTL = 900

    def __init__(self, client=None):
        self.client = client or get_client()

    @classmethod
    def refresh(cls) -> None:
        cls._CACHE = {"labels": [], "at": 0.0}
        try:
            cache_client = get_cache_client()
            if cache_client.enabled():
                import asyncio
                asyncio.run(cache_client.delete(cls._REDIS_KEY))
        except Exception:
            pass

    def labels(self) -> list[str]:
        cached_at = float(self._CACHE.get("at") or 0.0)
        if cached_at > 0 and (monotonic() - cached_at) < self._L1_TTL:
            return list(self._CACHE["labels"])

        cache_client = get_cache_client()
        if cache_client.enabled():
            try:
                import asyncio
                cached_labels = asyncio.run(cache_client.get(self._REDIS_KEY))
                if cached_labels is not None:
                    self._CACHE = {"labels": cached_labels, "at": monotonic()}
                    return list(cached_labels)
            except Exception:
                pass

        try:
            raw = self._collect()
        except Exception:
            return list(self._CACHE["labels"])

        self._CACHE = {"labels": raw, "at": monotonic()}

        if cache_client.enabled():
            try:
                import asyncio
                asyncio.run(cache_client.set(
                    self._REDIS_KEY,
                    raw,
                    ttl=settings.product_catalog_ttl_seconds,
                ))
            except Exception:
                pass

        return list(raw)

    def _collect(self) -> list[str]:
        if not settings.bc_product_discovery:
            return []
        sheets = [
            str(s) for s in (self.client.request("LIST_SHEETS", "", source="C") or [])
            if str(s).strip()
        ]
        sample = next((s for s in sheets if " S" in s), sheets[0] if sheets else "")
        if not sample:
            return []
        labels: list[str] = []
        data = CProductionAdapter(self.client).get_reconciliation_for_sheet(sample)
        for item in data.get("products") or []:
            label = str(item.get("keterangan") or "").strip()
            if label:
                labels.append(label)
        data = CLoadingAdapter(self.client).get_loading_for_sheet(sample)
        for label in data.get("products") or []:
            label = str(label or "").strip()
            if label:
                labels.append(label)
        return list(dict.fromkeys(labels))


# ============================================================
# Repository produk — derived entity (READ aktif, WRITE ditolak)
# ============================================================
class ProductRepository:
    """Repository produk tanpa worksheet/tabel fisik.

    Katalog produk = KNOWN_PRODUCTS + label distinct dari C.
    Tidak ada tabel `produk` di scripts/db/00*.sql — konsisten dengan
    pola derived entity lain (invoice, komisi, pembayaran, dll.).

    CRUD:
        READ   → all(), get_by_id, get_by_name, get_by_unit,
                 get_by_status, get_by_type, active(), inactive()
        WRITE  → create() / update() / delete()  raise ValueError
    """

    # Tidak ada worksheet/tabel fisik.
    WORKSHEET_NAME = None
    TABLE_NAME = None

    ID_COLUMN = "product_id"
    NAME_COLUMN = "nama_product"
    UNIT_COLUMN = "satuan"
    STATUS_COLUMN = "status"
    TYPE_COLUMN = "type_product"

    KNOWN_PRODUCTS = (
        "Es Kristal Kecil 20Kg",
        "Es Kristal Kecil 10Kg",
        "Es Kristal Tanggung 20Kg",
        "Es Kristal Tanggung 10Kg",
        "Es Serut 20Kg",
    )

    PRODUCT_ALIASES = {
        "ES TANGGUNG": "Es Kristal Tanggung 20Kg",
        "ES TANGGUNG 20KG": "Es Kristal Tanggung 20Kg",
        "ES KECIL": "Es Kristal Kecil 20Kg",
        "ES KECIL 20KG": "Es Kristal Kecil 20Kg",
        "ES KECIL (10KG)": "Es Kristal Kecil 10Kg",
        "ES 10 KG": "Es Kristal Kecil 10Kg",
        "SERUT": "Es Serut 20Kg",
        "ES SERUT": "Es Serut 20Kg",
    }

    NON_SALEABLE = {"ES REJECT", "PLASTIK", "ES KRISTAL", "KRISTAL"}

    HEADERS = (
        "product_id",
        "nama_product",
        "satuan",
        "type_product",
        "berat_satuan_kg",
        "harga_default",
        "status",
    )

    # ----------------------------------------------------------------
    # Shapes
    # ----------------------------------------------------------------
    @staticmethod
    def _shape(name: str) -> dict[str, Any]:
        if "Serut" in name:
            type_product, berat = "Serut", "20"
        elif "Kecil" in name:
            type_product, berat = "Kristal Kecil", ("20" if "20Kg" in name else "10")
        else:
            type_product, berat = "Kristal Tanggung", ("20" if "20Kg" in name else "10")
        return {
            "product_id": name.upper().replace(" ", "_").replace(".", ""),
            "nama_product": name,
            "satuan": "sak",
            "type_product": type_product,
            "berat_satuan_kg": berat,
            "harga_default": "",
            "status": "AKTIF",
        }

    @staticmethod
    def _shape_extra(name: str) -> dict[str, Any]:
        upper = name.upper()
        if "SERUT" in upper:
            type_product, berat = "Serut", "20"
        elif "KECIL" in upper and "10" in name:
            type_product, berat = "Kristal Kecil", "10"
        elif "KECIL" in upper:
            type_product, berat = "Kristal Kecil", "20"
        elif "TANGGUNG" in upper:
            type_product, berat = "Kristal Tanggung", ("10" if "10" in name else "20")
        else:
            type_product, berat = "Lainnya", ""
        return {
            "product_id": name.upper().replace(" ", "_").replace(".", ""),
            "nama_product": name,
            "satuan": "sak",
            "type_product": type_product,
            "berat_satuan_kg": berat,
            "harga_default": "",
            "status": "AKTIF",
        }

    # ----------------------------------------------------------------
    # Inisialisasi
    # ----------------------------------------------------------------
    def __init__(self, client=None, catalog_source=None):
        self.client = client
        if catalog_source is None and client is not None:
            catalog_source = BCProductCatalogSource(client)
        self.catalog_source = catalog_source

    # ----------------------------------------------------------------
    # Resolusi label
    # ----------------------------------------------------------------
    def _resolve_label(self, label: str) -> str | None:
        key = " ".join(str(label or "").strip().upper().split())
        if not key:
            return None
        if key in self.NON_SALEABLE:
            return None
        if key in self.PRODUCT_ALIASES:
            return self.PRODUCT_ALIASES[key]
        return str(label).strip()

    def _names(self) -> list[str]:
        names = list(self.KNOWN_PRODUCTS)
        if self.catalog_source is not None:
            for label in self.catalog_source.labels():
                name = self._resolve_label(label)
                if name and all(name.lower() != k.lower() for k in names):
                    names.append(name)
        return names

    # ----------------------------------------------------------------
    # READ
    # ----------------------------------------------------------------
    def headers(self) -> list[str]:
        return list(self.HEADERS)

    @cached(domain="products", ttl=900, key=lambda self: "list:all")
    def all(self) -> list[dict[str, Any]]:
        return [
            self._shape(name) if name in self.KNOWN_PRODUCTS else self._shape_extra(name)
            for name in self._names()
        ]

    @cached(domain="products", ttl=900, key=lambda self: "list:active")
    def active(self) -> list[dict[str, Any]]:
        return [p for p in self.all() if str(p.get("status") or "").upper() == "AKTIF"]

    @cached(domain="products", ttl=900, key=lambda self: "list:inactive")
    def inactive(self) -> list[dict[str, Any]]:
        return [p for p in self.all() if str(p.get("status") or "").upper() == "NONAKTIF"]

    @cached(domain="products", ttl=900, key=lambda self, pid: f"get:id:{pid}")
    def get_by_id(self, product_id) -> dict[str, Any] | None:
        target = str(product_id or "").strip()
        if not target:
            raise DatabaseValidationError("product_id wajib diisi.")
        for row in self.all():
            if str(row.get("product_id") or "").strip() == target:
                return row
        return None

    @cached(domain="products", ttl=900, key=lambda self, name: f"get:name:{name}")
    def get_by_name(self, value) -> dict[str, Any] | None:
        target = str(value or "").strip()
        if not target:
            return None
        for name in self._names():
            if name.lower() == target.lower():
                return self._shape(name) if name in self.KNOWN_PRODUCTS else self._shape_extra(name)
        resolved = self._resolve_label(target)
        if resolved and resolved.lower() != target.lower():
            for name in self._names():
                if name.lower() == resolved.lower():
                    return self._shape(name) if name in self.KNOWN_PRODUCTS else self._shape_extra(name)
        return None

    @cached(domain="products", ttl=900, key=lambda self, unit: f"get:unit:{unit}")
    def get_by_unit(self, value) -> list[dict[str, Any]]:
        target = str(value or "").strip().lower()
        if not target:
            return []
        return [p for p in self.all() if str(p.get("satuan") or "").strip().lower() == target]

    @cached(domain="products", ttl=900, key=lambda self, status: f"list:status:{status}")
    def get_by_status(self, status: str = "AKTIF") -> list[dict[str, Any]]:
        target = str(status or "").strip().upper()
        return [p for p in self.all() if str(p.get("status") or "").strip().upper() == target]

    @cached(domain="products", ttl=900, key=lambda self, tipe: f"get:type:{tipe}")
    def get_by_type(self, value) -> list[dict[str, Any]]:
        target = str(value or "").strip().lower()
        if not target:
            return []
        return [p for p in self.all() if str(p.get("type_product") or "").strip().lower() == target]

    @cached(domain="products", ttl=900, key=lambda self, pid: f"exists:id:{pid}")
    def exists_by_id(self, value) -> bool:
        return self.get_by_id(value) is not None

    # ----------------------------------------------------------------
    # WRITE — ditolak (derived entity, tidak ada tabel fisik)
    # ----------------------------------------------------------------
    @cache_invalidate(domain="products", namespace=True)
    def create(self, data: dict[str, Any]) -> dict[str, Any]:
        raise ValueError(
            "Produk adalah data derivasi (tidak ada tabel fisik `produk`). "
            "CREATE tidak diizinkan; katalog dibentuk dari KNOWN_PRODUCTS + "
            "label distinct operasional.produksi/pengiriman."
        )

    @cache_invalidate(domain="products", namespace=True)
    def update(self, product_id, data: dict[str, Any]) -> dict[str, Any]:
        raise ValueError(
            "Produk adalah data derivasi (tidak ada tabel fisik `produk`). "
            "UPDATE tidak diizinkan."
        )

    @cache_invalidate(domain="products", namespace=True)
    def delete(self, product_id) -> dict[str, Any]:
        raise ValueError(
            "Produk adalah data derivasi (tidak ada tabel fisik `produk`). "
            "DELETE tidak diizinkan."
        )

    # ----------------------------------------------------------------
    # Kompatibilitas pemanggil lama
    # ----------------------------------------------------------------
    def find(self, filters: dict[str, Any]) -> list[dict[str, Any]]:
        """Filter in-memory (kompatibel dengan pemanggil lama)."""
        if not isinstance(filters, dict) or not filters:
            return self.all()
        out: list[dict[str, Any]] = []
        for row in self.all():
            if all(
                str(row.get(k) or "").strip() == str(v or "").strip()
                for k, v in filters.items()
            ):
                out.append(row)
        return out


# === [POINT A.8] Alias: product → produk ===
ProdukRepository = ProductRepository


__all__ = [
    "BCProductCatalogSource",
    "ProductRepository",
    "ProdukRepository",
]
# /home/nitesane98/Documents/Sistadim-ERP/src/models/produk.py

from __future__ import annotations

from dataclasses import dataclass


@dataclass
class Product:
    """Domain model untuk dB_produk."""

    product_id: str
    nama_product: str
    satuan: str
    harga_default: str
    status: str
    keterangan: str
    created_at: str
    updated_at: str
    type_product: str
    berat_satuan_kg: str


# === [POINT A.8] Alias: product → produk ===
Produk = Product
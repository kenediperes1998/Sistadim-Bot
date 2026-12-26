# /home/nitesane98/Documents/Sistadim-ERP/src/ai/nlu/multi_intent.py
"""Splitter multi-intent untuk kalimat gabungan bahasa Indonesia.

[FIX LONG-MSG] `_VALID_HEAD_KEYWORDS` diperluas dengan kata tanya
dan kata pembayaran yang lazim muncul sebagai klausa kedua / lanjutan
dalam pesan panjang WhatsApp. Sebelumnya part ke-2 seperti
"apakah sudah dibayar?" gagal lolos `_has_valid_head` sehingga
`split_multi_intent` mengembalikan seluruh teks utuh — bagian pertama
saja yang dieksekusi.
"""
from __future__ import annotations

import re

_SPLIT_RE = re.compile(
    r"(?:\s+dan\s+juga\s+|\s+dan\s+|\s+serta\s+|\s+lalu\s+|\s+kemudian\s+|\s+terus\s+"
    r"|,\s*lalu\s+|,\s*terus\s+|,\s*kemudian\s+|,\s*serta\s+|;\s*|\s*\+\s*|\s*&\s*)",
    re.IGNORECASE,
)

_VALID_HEAD_KEYWORDS: tuple[str, ...] = (
    # Verb perintah
    "laporan", "report", "lihat", "tampil", "cek", "cari", "kasih", "beri",
    "minta", "daftar", "list", "input", "catat", "tambah",
    # Entitas
    "produksi", "pengiriman", "penjualan", "piutang", "invoice",
    "pembayaran", "komisi", "delivery", "sales", "stok", "reject",
    # [FIX LONG-MSG] Kata tanya & status pembayaran — klausa lanjutan.
    "apakah", "sudah", "belum", "dibayar", "bayar", "status",
    "update", "berapa", "masih", "hitung", "tampilkan", "tunjukkan",
    "informasi", "info", "detail", "rincian",
)


def _has_valid_head(part: str) -> bool:
    text = part.lower()
    return any(k in text for k in _VALID_HEAD_KEYWORDS)


def split_multi_intent(
    text: str,
    *,
    min_part_len: int = 6,
    max_parts: int = 4,
) -> list[str]:
    """Split kalimat gabungan. Return [text] bila tidak ada split valid."""
    src = str(text or "").strip()
    if not src:
        return []
    parts = [p.strip(" ,;") for p in _SPLIT_RE.split(src)]
    parts = [p for p in parts if p and p.strip(" ,;")]
    if len(parts) < 2 or len(parts) > max_parts:
        return [src]
    for p in parts:
        if len(p) < min_part_len or not _has_valid_head(p):
            return [src]
    return parts


__all__ = ["split_multi_intent"]
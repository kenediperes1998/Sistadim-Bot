# /home/nitesane98/Documents/Sistadim-ERP/src/config/source_routing.py
from __future__ import annotations

import os
from dataclasses import dataclass

SPREADSHEET_IDS = {
    "A": os.getenv("SPREADSHEET_A_ID", "").strip(),
    "B": os.getenv("SPREADSHEET_B_ID", "").strip(),
    "C": os.getenv("SPREADSHEET_C_ID", "").strip(),
}

ENTITY_SOURCE = {
    "user": "A", "users": "A", "role": "A", "permission": "A",
    "role_permission": "A", "user_role": "A", "user_scope": "A",
    "request": "A", "output": "A", "chat_log": "A", "audit_log": "A",
    "setting": "A", "reference": "A", "action_matrix": "A",
    "api_action": "A", "security_model": "A", "import_mapping": "A",
    "data_dictionary": "A", "intent_pattern": "A", "constraint": "A", "source_registry": "A",
    "customer": "B", "product": "B", "produk": "B", "penjualan": "B",
    "invoice": "B", "payment": "B", "pembayaran": "B", "receivable": "B",
    "commission": "B", "komisi": "B", "production": "C", "produksi": "C",
    "delivery": "C", "pengiriman": "C", "loading": "C", "pemuatan": "C",
    "stock": "C", "stok": "C", "return": "C", "retur": "C",
    "reject": "C", "riject": "C",
}
ALIASES = {
    "users": "user", "produk": "product", "pembayaran": "payment",
    "komisi": "commission", "produksi": "production", "pengiriman": "delivery",
    "pemuatan": "loading", "stok": "stock", "retur": "return", "riject": "reject",
}

@dataclass(frozen=True)
class SourceRoute:
    source: str
    spreadsheet_id: str
    worksheet: str | None = None

def normalize_entity(entity: str) -> str:
    return ALIASES.get(str(entity or "").strip().lower(), str(entity or "").strip().lower())

def source_for_entity(entity: str) -> str:
    key = normalize_entity(entity)
    if key not in ENTITY_SOURCE:
        raise KeyError(f"Entity tidak memiliki source spreadsheet: {entity}")
    return ENTITY_SOURCE[key]

def spreadsheet_id_for_source(source: str) -> str:
    key = str(source or "").strip().upper()
    value = SPREADSHEET_IDS.get(key, "")
    if not value:
        raise RuntimeError(f"SPREADSHEET_{key}_ID belum dikonfigurasi.")
    return value

def route(entity: str, worksheet: str | None = None) -> SourceRoute:
    source = source_for_entity(entity)
    return SourceRoute(source, spreadsheet_id_for_source(source), worksheet)


def validate_spreadsheet_id(source: str, spreadsheet_id: str | None) -> str:
    """Validasi spreadsheet_id terhadap allowlist SEBELUM dikirim ke gateway.

    Args:
        source: "A" | "B" | "C".
        spreadsheet_id: id yang akan dikirim; None berarti tidak ada (pakai allowlist).

    Returns:
        allowlist spreadsheet_id untuk source tsb.

    Raises:
        RuntimeError: source tidak dikenal, allowlist kosong, atau id tidak cocok.
    """
    key = str(source or "").strip().upper()
    if key not in SPREADSHEET_IDS:
        raise RuntimeError(f"Source tidak dikenal: {source}")
    expected = SPREADSHEET_IDS[key]
    if not expected:
        raise RuntimeError(f"SPREADSHEET_{key}_ID belum dikonfigurasi.")
    if spreadsheet_id and str(spreadsheet_id).strip() != expected:
        raise RuntimeError(
            f"spreadsheet_id untuk source {key} tidak cocok dengan allowlist."
        )
    return expected
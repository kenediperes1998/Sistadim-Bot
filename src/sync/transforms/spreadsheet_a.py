# /home/nitesane98/Documents/Sistadim-ERP/src/sync/transforms/spreadsheet_a.py
"""Transform Spreadsheet A → tabel security PG.

Sesuai referensi simulasi_sync_security_database.py: copy nilai
apa adanya, tanpa transformasi. Header A sudah lowercase.
"""
from __future__ import annotations

from typing import Any


def transform_sheet(
    header: list[str],
    rows: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], list[str]]:
    """Copy rows apa adanya. Filter kolom yang tidak dikenal.

    Return: (rows_out, anomalies).
    """
    if not header:
        return [], ["Sheet A: header kosong."]

    header_set = {h.strip() for h in header}
    out: list[dict[str, Any]] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        cleaned = {
            str(k).strip(): v
            for k, v in row.items()
            if str(k).strip() in header_set
        }
        if not any(
            v not in (None, "") for v in cleaned.values()
        ):
            continue
        out.append(cleaned)
    return out, []


__all__ = ["transform_sheet"]
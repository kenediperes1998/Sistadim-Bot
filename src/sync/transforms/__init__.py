# /home/nitesane98/Documents/Sistadim-ERP/src/sync/transforms/__init__.py
"""Transform layer: Spreadsheet → tabel PostgreSQL.

- spreadsheet_a: copy nilai apa adanya (overwrite per sheet).
- spreadsheet_b: transformasi stateful per sub_agen → 6 tabel.
- spreadsheet_c: parser blok per shift → 4 tabel.

Setiap modul menyediakan transform_sheet() yang mengembalikan
dict[tabel] → list[dict_baris] + list[anomali].
"""
from __future__ import annotations

from src.sync.transforms import spreadsheet_a, spreadsheet_b, spreadsheet_c

__all__ = ["spreadsheet_a", "spreadsheet_b", "spreadsheet_c"]
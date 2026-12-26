# /home/nitesane98/Documents/Sistadim-ERP/scripts/audit_database_schema.py
from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from openpyxl import load_workbook

from src.config.database_schema import DATABASE_SCHEMA


def read_headers(workbook: Path) -> dict[str, list[str]]:
    wb = load_workbook(workbook, read_only=True, data_only=True)
    result = {}
    for ws in wb.worksheets:
        first = next(ws.iter_rows(values_only=True), ())
        result[ws.title] = [str(v).strip() for v in first if v is not None]
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description="Audit physical Google Sheets workbook headers against runtime schema.")
    parser.add_argument("workbook", help="Path to exported Google Sheets XLSX workbook")
    args = parser.parse_args()

    actual = read_headers(Path(args.workbook))
    failed = False

    for sheet, expected in DATABASE_SCHEMA.items():
        if sheet not in actual:
            print(f"[MISSING SHEET] {sheet}")
            failed = True
            continue
        missing = [x for x in expected if x not in actual[sheet]]
        extra = [x for x in actual[sheet] if x not in expected]
        if missing or extra:
            failed = True
            print(f"[MISMATCH] {sheet}")
            if missing:
                print("  missing:", ", ".join(missing))
            if extra:
                print("  extra:", ", ".join(extra))
        else:
            print(f"[OK] {sheet}")

    for sheet in actual:
        if sheet not in DATABASE_SCHEMA:
            failed = True
            print(f"[UNMAPPED SHEET] {sheet}")

    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())

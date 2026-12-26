# /home/nitesane98/Documents/Sistadim-ERP/src/database/diagnostics.py
"""Safe runtime diagnostics for the configured Google Sheets database.

Usage:
    .venv/bin/python -m src.database.diagnostics
    .venv/bin/python -m src.database.diagnostics A:dB_users

The command intentionally does not print credentials, tokens, or the full
Google Spreadsheet ID.
"""
from __future__ import annotations

import sys

from src.database.connection import (
    get_database_diagnostics,
    get_database_headers,
    get_database_health,
)


def main() -> int:
    arguments = [a for a in sys.argv[1:] if not a.startswith("-")]
    target = arguments[0] if arguments else ""
    source_target, sep, worksheet_target = target.partition(":")

    ok = True

    print("GATEWAY HEALTH")
    try:
        health = get_database_health()
        print(f"  STATUS: OK ({health.get('status')}, v{health.get('version')})")
    except Exception as exc:
        print("  STATUS: ERROR")
        print(f"  DETAIL: {exc}")
        ok = False

    sources = (
        [source_target]
        if sep and source_target.strip().upper() in {"A", "B", "C"}
        else ["A", "B", "C"]
    )
    for source in sources:
        try:
            sheets = get_database_diagnostics(source)
            print(f"SOURCE {source}")
            print("  STATUS: OK")
            print(f"  WORKSHEET COUNT: {len(sheets)}")
            print(f"  WORKSHEETS: {', '.join(sheets)}")
        except Exception as exc:
            print(f"SOURCE {source}")
            print("  STATUS: ERROR")
            print(f"  DETAIL: {exc}")
            ok = False

    if sep and source_target.strip().upper() in {"A", "B", "C"} and worksheet_target:
        print("WORKSHEET HEADERS")
        try:
            headers = get_database_headers(source_target.strip().upper(), worksheet_target.strip())
            print("  STATUS: OK")
            print(f"  HEADER COUNT: {len(headers)}")
            for index, header in enumerate(headers, 1):
                print(f"  {index}. {header}")
        except Exception as exc:
            print("  STATUS: ERROR")
            print(f"  DETAIL: {exc}")
            ok = False

    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
# /home/nitesane98/Documents/Sistadim-ERP/src/database/show_database.py
from __future__ import annotations
import sys
from src.database.connection import get_database_client as get_client


def main() -> None:
    worksheet = sys.argv[1] if len(sys.argv) > 1 else "dB_users"
    rows = get_client().request("READ", worksheet) or []
    print(f"Worksheet: {worksheet}")
    for row in rows:
        print(row)


if __name__ == "__main__":
    main()
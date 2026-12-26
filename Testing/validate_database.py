# /home/nitesane98/Documents/Sistadim-ERP/scripts/validate_database.py

from pathlib import Path
import openpyxl

EXPECTED_DB_FILE="ChatBot-MPA_Database.xlsx"

def validate_workbook(path: str | Path):
    path=Path(path)
    if not path.exists():
        raise FileNotFoundError(path)
    wb=openpyxl.load_workbook(path, read_only=True)
    try:
        if "dB_users" not in wb.sheetnames:
            raise ValueError("Sheet dB_users wajib ada.")
        if "dB_produk" not in wb.sheetnames:
            raise ValueError("Sheet dB_produk wajib ada.")
        headers=[c.value for c in wb["dB_users"][1]]
        required={"user_id","username","nama","jabatan","nomor_whatsapp"}
        missing=required-set(headers)
        if missing:
            raise ValueError(f"Field dB_users kurang: {sorted(missing)}")
        # Initial database must contain no seeded users.
        user_rows=[r for r in wb["dB_users"].iter_rows(min_row=2, values_only=True) if any(v is not None for v in r)]
        if user_rows:
            raise ValueError("dB_users harus kosong pada database awal.")
        return {"ok": True, "sheets": wb.sheetnames, "users": 0}
    finally:
        wb.close()

if __name__ == "__main__":
    import sys
    path=sys.argv[1] if len(sys.argv)>1 else EXPECTED_DB_FILE
    print(validate_workbook(path))

# /home/nitesane98/Documents/Sistadim-ERP/src/adapters/spreadsheet_c/operasional.py
"""PostgreSQL-native operasional.

Interface publik IDENTIK dengan versi Sheets-based sebelumnya:
- Konstanta : SECTION_LABELS, _STOP_FIRST_CELLS
- Utility  : _norm, _num, _cell
- Kelas    : COperationalAdapter, CLoadingAdapter,
             CProductionAdapter, CStockReconciliationAdapter,
             CDeliveryAdapter, CReturnAdapter

Perubahan internal:
- Data dibaca dari schema `operasional.*` via `pg_engine`.
- Nama sheet "<DD> <SHIFT>" dicari dengan:
      COALESCE(_source_sheet, TO_CHAR(tanggal,'DD') || ' ' || shift) = :sheet
  sehingga kompatibel dengan database yang _source_sheet-nya masih NULL
  (sync transformer belum diperbarui untuk mengisi kolom itu).
"""
from __future__ import annotations

from typing import Any

from sqlalchemy import text

from src.core.exceptions import GatewayError
from src.database.connection import pg_engine


# Blok/seksi yang dikenal di spreadsheet C (dipertahankan untuk kompatibilitas)
SECTION_LABELS = (
    "STOK AWAL",
    "PENGAMBILAN ES KRISTAL",
    "PENGEMBALIAN ES",
    "KONDISI VOL AIR",
)

_STOP_FIRST_CELLS = {
    "KONDISI VOL AIR",
    "PENGEMBALIAN ES",
    "PENGAMBILAN ES KRISTAL",
    "STOK AWAL",
    "PRODUKSI",
    "KETERANGAN",
}


# ============================================================
# Utility (dipertahankan apa adanya)
# ============================================================
def _norm(s: Any) -> str:
    return " ".join(str(s or "").strip().upper().split())


def _num(v: Any):
    if v is None or v == "":
        return None
    try:
        return float(str(v).replace(",", "").replace("Rp", "").strip())
    except (TypeError, ValueError):
        return None


def _cell(row: list[Any], col: int):
    if col < 0 or not isinstance(row, list) or col >= len(row):
        return ""
    return row[col]


# ============================================================
# Bridge PostgreSQL (menggantikan gateway Sheets)
# ============================================================
class _PGCBridge:
    """Shim BaseGateway.request() → SQL langsung ke PostgreSQL."""

    name = "pg_bridge_c"
    _SUPPORTED = frozenset({"LIST_SHEETS", "READ", "HEADERS"})

    def __init__(self, engine=None):
        self._engine = engine or pg_engine

    def supports(self, op: str) -> bool:
        return str(op or "").strip().upper() in self._SUPPORTED

    def health(self) -> dict:
        return {"status": "ok", "backend": "postgres", "source": "C"}

    def get_stats(self) -> dict:
        return {}

    def is_open(self) -> bool:
        return False

    def circuit_state(self) -> str:
        return "closed"

    def request(self, operation: str, entity: str = "", **kwargs):
        op = str(operation or "").strip().upper()
        if op == "LIST_SHEETS":
            return _list_source_sheets(self._engine)
        if op == "HEADERS":
            return _column_names(self._engine, "operasional.produksi")
        if op == "READ":
            ws = str(
                kwargs.get("worksheet") or entity or ""
            ).strip()
            return _read_produksi(self._engine, ws)
        raise GatewayError(f"PG-Bridge C tidak mendukung operasi {op}.")


def _list_source_sheets(engine) -> list[str]:
    with engine.connect() as c:
        rows = c.execute(text(
            "SELECT DISTINCT sheet FROM ("
            "  SELECT COALESCE(_source_sheet, "
            "         TO_CHAR(tanggal,'DD') || ' ' || shift) AS sheet "
            "    FROM operasional.produksi "
            "   WHERE tanggal IS NOT NULL AND shift IS NOT NULL"
            ") t "
            "WHERE sheet IS NOT NULL AND sheet <> '' "
            "ORDER BY sheet"
        )).fetchall()
    return [str(r[0]) for r in rows]


def _column_names(engine, qualified: str) -> list[str]:
    schema, table = qualified.split(".", 1)
    with engine.connect() as c:
        rows = c.execute(text(
            "SELECT column_name FROM information_schema.columns "
            "WHERE table_schema = :s AND table_name = :t "
            "ORDER BY ordinal_position"
        ), {"s": schema, "t": table}).fetchall()
    return [str(r[0]) for r in rows]


def _read_produksi(engine, sheet: str) -> list[dict]:
    if not sheet:
        return []
    with engine.connect() as c:
        rows = c.execute(text("""
            SELECT nama_produk, satuan, stok_awal, m1, m2, m3, jumlah,
                   pengambilan_mobil, stok_akhir, catatan
              FROM operasional.produksi
             WHERE COALESCE(_source_sheet,
                            TO_CHAR(tanggal,'DD') || ' ' || shift) = :s
        """), {"s": sheet}).fetchall()
    return [dict(r._mapping) for r in rows]


# ============================================================
# Base adapter
# ============================================================
class COperationalAdapter:
    def __init__(self, client=None, engine=None):
        self._engine = engine or pg_engine
        self.client = (
            client if isinstance(client, _PGCBridge)
            else _PGCBridge(self._engine)
        )

    def sheets(self):
        return _list_source_sheets(self._engine)

    def get_sheet(self, date: str, shift: str) -> str:
        candidates = [f"{date} {shift}", f"{date}{shift}"]
        sheets = self.sheets()
        for c in candidates:
            if c in sheets:
                return c
        raise ValueError(
            f"Sheet Spreadsheet C untuk {date} {shift} tidak ditemukan."
        )

    def read(self, sheet_name):
        return _read_produksi(self._engine, sheet_name)

    def headers(self, sheet_name):
        return _column_names(self._engine, "operasional.produksi")


# ============================================================
# Production / stock reconciliation
# ============================================================
class CProductionAdapter(COperationalAdapter):
    LABELS = (
        "STOK AWAL", "PRODUKSI", "PENGAMBILAN MOBIL",
        "DISERUT", "SUSUT", "PECAH", "STOK AKHIR",
    )
    MACHINE_LABELS = ("M1", "M2", "M2 (10)", "M3")

    def get_reconciliation_for_sheet(self, sheet: str) -> dict:
        with self._engine.connect() as c:
            rows = c.execute(text("""
                SELECT nama_produk, satuan, stok_awal, m1, m2, m3, jumlah,
                       pengambilan_mobil, stok_akhir, catatan
                  FROM operasional.produksi
                 WHERE COALESCE(_source_sheet,
                                TO_CHAR(tanggal,'DD') || ' ' || shift) = :s
                 ORDER BY nama_produk
            """), {"s": sheet}).fetchall()

        products: list[dict] = []
        for r in rows:
            m = r._mapping
            mesin: dict[str, float] = {}
            for key, label in (("m1", "M1"), ("m2", "M2"), ("m3", "M3")):
                value = m[key]
                if value is not None:
                    mesin[label] = float(value)
            total = float(sum(mesin.values()))

            stok_akhir: dict[str, float] = {}
            if m["stok_akhir"] is not None:
                unit = str(m["satuan"] or "").strip()
                stok_akhir[unit] = float(m["stok_akhir"])

            products.append({
                "keterangan": str(m["nama_produk"] or ""),
                "stok_awal": (
                    float(m["stok_awal"])
                    if m["stok_awal"] is not None else None
                ),
                "mesin": mesin,
                "total_produksi": total,
                "pengambilan_mobil": (
                    float(m["pengambilan_mobil"])
                    if m["pengambilan_mobil"] is not None else None
                ),
                "diserut": None,
                "susut": None,
                "pecah": None,
                "stok_akhir": stok_akhir,
                "row_number": None,
            })

        return {
            "sheet": sheet,
            "labels": {},
            "label_row": None,
            "header": None,
            "rows": [],
            "products": products,
        }

    def get_reconciliation(self, date, shift):
        return self.get_reconciliation_for_sheet(
            self.get_sheet(date, shift)
        )

    def get_production_for_sheet(self, sheet: str) -> dict:
        data = self.get_reconciliation_for_sheet(sheet)
        products = data.get("products", [])
        total = float(
            sum((p.get("total_produksi") or 0) for p in products)
        )
        return {
            "sheet": sheet,
            "label": "PRODUKSI",
            "row_index": None,
            "header": None,
            "label_row": None,
            "rows": [],
            "products": products,
            "total_produksi": total,
        }

    def get_production(self, date, shift):
        return self.get_production_for_sheet(
            self.get_sheet(date, shift)
        )


class CStockReconciliationAdapter(CProductionAdapter):
    pass


# ============================================================
# Loading / delivery
# ============================================================
class CLoadingAdapter(COperationalAdapter):
    def get_loading_for_sheet(self, sheet: str) -> dict:
        with self._engine.connect() as c:
            rows = c.execute(text("""
                SELECT mobil, supir_kenek, nama_produk, qty
                  FROM operasional.pengiriman
                 WHERE COALESCE(_source_sheet,
                                TO_CHAR(tanggal,'DD') || ' ' || shift) = :s
                 ORDER BY mobil, nama_produk
            """), {"s": sheet}).fetchall()

        groups: dict[tuple[str, str], dict] = {}
        order: list[tuple[str, str]] = []
        for r in rows:
            m = r._mapping
            key = (str(m["mobil"] or ""), str(m["supir_kenek"] or ""))
            if key not in groups:
                groups[key] = {
                    "mobil": key[0],
                    "supir": key[1],
                    "quantities": {},
                }
                order.append(key)
            groups[key]["quantities"][
                str(m["nama_produk"] or "")
            ] = float(m["qty"] or 0)

        parsed = [groups[k] for k in order]
        products = sorted({
            label for g in parsed for label in g["quantities"].keys()
        })
        return {
            "sheet": sheet,
            "section": "PENGAMBILAN ES KRISTAL",
            "start_row": None,
            "header": products,
            "products": products,
            "rows": parsed,
            "total": {},
        }

    def get_loading(self, date, shift):
        return self.get_loading_for_sheet(self.get_sheet(date, shift))


class CDeliveryAdapter(CLoadingAdapter):
    def get_delivery(self, date, shift):
        return self.get_loading(date, shift)

    def get_delivery_for_sheet(self, sheet):
        return self.get_loading_for_sheet(sheet)


# ============================================================
# Return / riject
# ============================================================
class CReturnAdapter(COperationalAdapter):
    RETURN_COLUMNS = (0, 2, 4, 5, 6, 7, 8)
    RETURN_KEYS = (
        "nomor_mobil", "keterangan", "rit", "jam",
        "kristal", "kg_10", "serut",
    )

    def get_returns(self, date, shift):
        sheet = self.get_sheet(date, shift)
        with self._engine.connect() as c:
            rows = c.execute(text("""
                SELECT mobil, keterangan, rit, jam, nama_produk, jumlah, catatan
                  FROM operasional.riject
                 WHERE COALESCE(_source_sheet,
                                TO_CHAR(tanggal,'DD') || ' ' || shift) = :s
                 ORDER BY mobil, keterangan
            """), {"s": sheet}).fetchall()

        parsed: list[dict] = []
        for r in rows:
            m = r._mapping
            parsed.append({
                "nomor_mobil": m["mobil"],
                "keterangan": m["keterangan"],
                "rit": m["rit"],
                "jam": m["jam"],
                "nama_produk": m["nama_produk"],
                "jumlah": m["jumlah"],
                "catatan": m["catatan"],
            })

        return {
            "sheet": sheet,
            "section": "PENGEMBALIAN ES",
            "start_row": None,
            "header": None,
            "rows": parsed,
            "raw_rows": [],
        }
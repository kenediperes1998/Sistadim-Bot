#!/usr/bin/env python3
"""
Verifikasi Request 01 — INV/GRAHA/028.

Membuktikan:
  1. CSV GRAHA memiliki baris 30-09-2026 dengan PIUTANG BERJALAN = 0.
  2. Algoritma lama (tanpa reset) menghasilkan batch 28-09-2026 s.d.
     07-10-2026 dengan total Rp7.997.000 — persis seperti isi
     invoice_GRAHA_028.xlsx lama.
  3. Algoritma baru (reset pada PIUTANG BERJALAN = 0) menghasilkan
     batch 01-10-2026 s.d. 10-10-2026 dengan total Rp8.393.000,
     kristal 665, serut 98 — persis seperti yang diharapkan
     Informasi_Request01.txt.

Pemakaian:
  python Testing/verify_request01_graha.py <csv> [xlsx]

Jika argumen hanya nama file, script akan mencari di:
  - CWD
  - direktori script (Testing/)
  - parent direktori script (root project)
  - $HOME/Documents, $HOME/Downloads, $HOME
"""

from __future__ import annotations

import csv
import re
import sys
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path

try:
    from openpyxl import load_workbook
except ImportError:
    load_workbook = None

CYCLE = 10
EPS = Decimal("0.001")

_SEARCH_DIRS: tuple[Path, ...] = (
    Path.cwd(),
    Path(__file__).resolve().parent,
    Path(__file__).resolve().parent.parent,
    Path.home() / "Documents",
    Path.home() / "Downloads",
    Path.home(),
)


def _resolve_file(name_or_path: str) -> Path:
    """Cari file di lokasi umum bila argumen hanya nama file."""
    raw = Path(str(name_or_path))
    if raw.is_file():
        return raw.resolve()
    if raw.is_absolute():
        raise SystemExit(f"File tidak ditemukan: {raw}")
    for base in _SEARCH_DIRS:
        candidate = (base / raw).resolve()
        if candidate.is_file():
            return candidate
    raise SystemExit(
        f"File tidak ditemukan: {name_or_path}. "
        f"Sudah dicari di: {', '.join(str(p) for p in _SEARCH_DIRS)}"
    )


def parse_num(value) -> Decimal | None:
    if value is None:
        return None
    raw = str(value).strip()
    if not raw:
        return None
    raw = re.sub(r"[^\d.,\-]", "", raw)
    if not raw or raw in {"-", ".", ","}:
        return None

    if "." in raw and "," in raw:
        if raw.rfind(".") < raw.rfind(","):
            raw = raw.replace(".", "").replace(",", ".")
        else:
            raw = raw.replace(",", "")
    elif "," in raw:
        parts = raw.split(",")
        if len(parts) > 1 and all(len(p) == 3 for p in parts[1:]):
            raw = raw.replace(",", "")
        else:
            raw = raw.replace(",", ".")
    elif "." in raw:
        parts = raw.split(".")
        if len(parts) > 1 and all(len(p) == 3 for p in parts[1:]):
            raw = raw.replace(".", "")

    try:
        return Decimal(raw)
    except (InvalidOperation, ValueError):
        return None


def parse_date(value) -> date | None:
    text = str(value or "").strip()
    if not text:
        return None
    for fmt in ("%d-%m-%Y", "%d/%m/%Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    return None


def read_graha(csv_path: Path) -> list[list[str]]:
    with csv_path.open(newline="", encoding="utf-8-sig") as f:
        rows = list(csv.reader(f))
    if not rows:
        raise SystemExit("CSV kosong.")

    data: list[list[str]] = []
    for row in rows[1:]:
        if len(row) < 13:
            continue
        if str(row[1] or "").strip().upper() != "GRAHA":
            continue
        if not str(row[0] or "").strip():
            continue
        # Buang baris ekor tanpa data (22-10-2026 dan seterusnya).
        jumlah = parse_num(row[5])
        if jumlah is None:
            continue
        data.append(row)
    return data


def build_batches(
    rows: list[list[str]],
    *,
    cycle: int = CYCLE,
    reset_on_zero: bool,
) -> list[list[list[str]]]:
    batches: list[list[list[str]]] = []
    current: list[list[str]] = []

    for row in rows:
        current.append(row)
        running = parse_num(row[11]) if len(row) > 11 else None
        boundary = (
            reset_on_zero
            and running is not None
            and abs(running) < EPS
        )
        if len(current) == cycle or boundary:
            batches.append(current)
            current = []

    if current:
        batches.append(current)
    return batches


def sum_batch(batch: list[list[str]]) -> tuple[Decimal, Decimal, Decimal]:
    total = Decimal("0")
    kristal = Decimal("0")
    serut = Decimal("0")
    for row in batch:
        total += parse_num(row[5]) or Decimal("0")
        kristal += parse_num(row[2]) or Decimal("0")
        serut += parse_num(row[3]) or Decimal("0")
    return total, kristal, serut


def first_date(batch: list[list[str]]) -> date | None:
    return parse_date(batch[0][0]) if batch else None


def last_date(batch: list[list[str]]) -> date | None:
    return parse_date(batch[-1][0]) if batch else None


def print_batches(label: str, batches: list[list[list[str]]]) -> None:
    print(f"\n[{label}] total {len(batches)} batch")
    for i, batch in enumerate(batches, 1):
        total, k, s = sum_batch(batch)
        print(
            f"  #{i:02d} {first_date(batch)} s.d. {last_date(batch)} | "
            f"rows={len(batch):>2} | total={total:>10} | "
            f"kristal={k:>4} | serut={s:>3}"
        )


def read_old_xlsx(xlsx_path: Path) -> tuple[date | None, date | None, Decimal]:
    if load_workbook is None:
        print("[WARN] openpyxl tidak terpasang; lewati pemeriksaan xlsx.")
        return None, None, Decimal("0")
    wb = load_workbook(xlsx_path, data_only=True)
    ws = wb["Invoice"]
    dates: list[date] = []
    total = Decimal("0")
    for row in ws.iter_rows(min_row=3, values_only=True):
        if str(row[0] or "").strip().upper() == "TOTAL":
            break
        d = parse_date(row[0])
        if d is None:
            continue
        dates.append(d)
        total += Decimal(str(row[5] or 0))
    if not dates:
        return None, None, total
    return dates[0], dates[-1], total


def main() -> int:
    if len(sys.argv) < 2:
        raise SystemExit(
            "Usage: python Testing/verify_request01_graha.py "
            "<csv_graha> [invoice_GRAHA_028.xlsx]"
        )

    csv_path = _resolve_file(sys.argv[1])
    xlsx_path = _resolve_file(sys.argv[2]) if len(sys.argv) > 2 else None
    print(f"CSV  : {csv_path}")
    if xlsx_path is not None:
        print(f"XLSX : {xlsx_path}")

    rows = read_graha(csv_path)
    if not rows:
        raise SystemExit("Tidak ada baris GRAHA di CSV.")
    print(f"Baris GRAHA dengan data: {len(rows)}")

    # --- Bukti baris 30-09-2026 = LUNAS / PIUTANG BERJALAN 0 ---
    row_30 = next(
        (r for r in rows if str(r[0]).strip() == "30-09-2026"),
        None,
    )
    if row_30 is None:
        raise SystemExit("Baris 30-09-2026 tidak ditemukan.")
    running_30 = parse_num(row_30[11])
    assert running_30 is not None and abs(running_30) < EPS, (
        f"30-09-2026 PIUTANG BERJALAN bukan 0: {running_30}"
    )
    print("[OK] 30-09-2026 PIUTANG BERJALAN = 0")

    # --- Algoritma lama: tanpa reset boundary ---
    old_batches = build_batches(rows, reset_on_zero=False)
    print_batches("ALGORITMA LAMA (tanpa boundary)", old_batches)

    old_target = next(
        (b for b in old_batches
         if first_date(b) == date(2026, 9, 28)),
        None,
    )
    if old_target is None:
        raise SystemExit("Batch lama 28-09-2026 tidak ditemukan.")
    old_total, old_k, old_s = sum_batch(old_target)
    print(
        "\n[BUKTI LAMA] "
        f"{first_date(old_target)} s.d. {last_date(old_target)} | "
        f"total={old_total} | kristal={old_k} | serut={old_s}"
    )
    assert old_total == Decimal("7997000"), old_total
    assert old_k == Decimal("634"), old_k
    assert old_s == Decimal("93"), old_s

    # --- Algoritma baru: reset boundary PIUTANG BERJALAN = 0 ---
    new_batches = build_batches(rows, reset_on_zero=True)
    print_batches("ALGORITMA BARU (boundary running=0)", new_batches)

    new_target = next(
        (b for b in new_batches
         if first_date(b) == date(2026, 10, 1)),
        None,
    )
    if new_target is None:
        raise SystemExit("Batch baru 01-10-2026 tidak ditemukan.")
    new_total, new_k, new_s = sum_batch(new_target)
    print(
        "\n[HASIL BARU] "
        f"{first_date(new_target)} s.d. {last_date(new_target)} | "
        f"total={new_total} | kristal={new_k} | serut={new_s}"
    )
    assert new_total == Decimal("8393000"), new_total
    assert new_k == Decimal("665"), new_k
    assert new_s == Decimal("98"), new_s

    # --- Bukti xlsx lama memang menyimpan angka yang salah ---
    if xlsx_path is not None:
        old_x_start, old_x_end, old_x_total = read_old_xlsx(xlsx_path)
        print(
            "\n[XLSX LAMA] "
            f"{old_x_start} s.d. {old_x_end} | total={old_x_total}"
        )
        assert old_x_start == date(2026, 9, 28), old_x_start
        assert old_x_end == date(2026, 10, 7), old_x_end
        assert old_x_total == Decimal("7997000"), old_x_total

    print("\n[PASS] Request 01 GRAHA/028 terverifikasi.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
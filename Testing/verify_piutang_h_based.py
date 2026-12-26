#!/usr/bin/env python3
"""Verifikasi Piutang Berjalan mengikuti logika bisnis.txt §1–§3.

Lokasi: Testing/verify_piutang_h_based.py
Modul : Testing.verify_piutang_h_based

Dua metode diuji:

  1. H-based (logika bisnis §1–§3):
       PB_customer = Σ(H closed batches) − Σ(J closed batches)
       Hanya batch dengan `invoice_receivable > 0` (closed) yang dihitung.

  2. Daily-based (kode LAMA — masih ada di `piutang_service.py` sebelum
     patch [FIX-PIUTANG-H-BASED]):
       PB = Σ(JUMLAH seluruh baris) − Σ(PEMBAYARAN seluruh baris)

Untuk kasus dengan transaksi in-progress (belum menjadi batch closed),
keduanya HARUS berbeda — dan H-based adalah yang benar.

Pemakaian:
    python -m Testing.verify_piutang_h_based --list
    python -m Testing.verify_piutang_h_based --sheet KAMAL
    python -m Testing.verify_piutang_h_based --sheet "PAK OVRAL"
    python -m Testing.verify_piutang_h_based --sheet KAMAL --detail
    python -m Testing.verify_piutang_h_based --sheet KAMAL --strict

Interpretasi output:
    [OK]   : PB_H_BASED == PB_DAILY → tidak ada transaksi in-progress.
    [WARN] : PB_H_BASED < PB_DAILY  → ada transaksi in-progress yang
             belum menjadi batch closed; PB_DAILY overcount sebesar
             `DIFF`. PB_H_BASED = nilai benar menurut logika bisnis.
    [FAIL] : PB_H_BASED > PB_DAILY  → kemungkinan termin_hari di
             `transaksi.agen` tidak konsisten dengan layout sheet B.
             Periksa: SELECT nama_agen, termin_hari FROM transaksi.agen
             WHERE nama_agen = :sheet;

Script ini:
  * TIDAK mengubah database.
  * Memakai `BInvoiceLedgerAdapter.batches_from_rows` — cycle batching
    yang SAMA dengan `InvoiceService`.
  * Nama sheet di-resolve case-insensitive; jika tidak exact match,
    menampilkan saran (substring + difflib fuzzy).

Batasan (C.1):
  * Ini adalah SCRIPT VERIFIKASI; tidak menyentuh logika aplikasi.
  * Tidak mengubah `piutang_service.py`, `derivasi.py`, maupun
    `InvoiceService`.
"""
from __future__ import annotations

import argparse
import difflib
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any


# ---------------------------------------------------------------------------
# Bootstrap: pastikan project root ada di sys.path SEBELUM import `src.*`.
# ---------------------------------------------------------------------------
_HERE = Path(__file__).resolve()
_ROOT = _HERE.parents[1]  # Testing/verify_piutang_h_based.py → root
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from src.adapters.spreadsheet_b.transaksi import (  # noqa: E402
    BInvoiceLedgerAdapter,
    dec,
    pick,
    row_total,
)


# ============================================================
# Konstanta
# ============================================================
_DIFF_EPSILON = 0.01  # pembulatan float rupiah


# ============================================================
# Helper murni (tidak menyentuh DB)
# ============================================================
def _rows_by_sub_agent(
    rows: list[Any],
    sheet_name: str,
) -> dict[str, list[Any]]:
    """Kelompokkan baris per sub_agent (kolom B). Fallback: nama sheet."""
    groups: dict[str, list[Any]] = defaultdict(list)
    for r in rows:
        key = str(getattr(r, "sub_agent", "") or "").strip()
        if not key:
            key = str(sheet_name or "")
        groups[key].append(r)
    return groups


def _pb_daily_based(sub_rows: list[Any]) -> float:
    """Formula LAMA — `Σ JUMLAH − Σ PEMBAYARAN` (seluruh baris).

    Setara dengan opsi (B) di `logika bisnis.txt` §4: F harian
    ditambahkan ke PB. Ini overcount transaksi in-progress (H kosong).
    """
    jumlah_total = sum(float(row_total(r.data)) for r in sub_rows)
    pembayaran_total = sum(
        float(dec(pick(r.data, "payment"))) for r in sub_rows
    )
    return jumlah_total - pembayaran_total


def _pb_h_based(
    adapter: BInvoiceLedgerAdapter,
    sub_rows: list[Any],
) -> dict[str, Any]:
    """Formula BARU — Σ(H − J) hanya batch closed.

    Sesuai `logika bisnis.txt` §1–§3:
      * PB = Σ(H semua invoice) − Σ(J semua pembayaran)
      * Batch in-progress (H kosong) TIDAK dihitung ke PB.

    Return dict lengkap dengan detail per batch untuk --detail.
    """
    try:
        batches = adapter.batches_from_rows(sub_rows) if sub_rows else []
    except Exception as exc:  # noqa: BLE001
        return {
            "pb": 0.0,
            "n_batch": 0,
            "n_closed": 0,
            "closed": [],
            "in_progress": [],
            "error": str(exc),
        }

    closed: list[dict[str, Any]] = []
    in_progress: list[dict[str, Any]] = []

    for b in batches:
        h = float(b.get("invoice_receivable") or 0)
        j = float(b.get("payment") or 0)
        total = float(b.get("total") or 0)
        entry = {
            "h": h,
            "j": j,
            "total": total,
            "start_row": b.get("start_row"),
            "end_row": b.get("end_row"),
            "invoice_dates": b.get("invoice_dates") or [],
            "transaction_count": b.get("transaction_count"),
            "batch_seq": b.get("batch_seq"),
        }
        if h > 0:
            closed.append(entry)
        else:
            in_progress.append(entry)

    pb = sum(c["h"] - c["j"] for c in closed)
    return {
        "pb": pb,
        "n_batch": len(batches),
        "n_closed": len(closed),
        "closed": closed,
        "in_progress": in_progress,
        "error": None,
    }


def _format_rp(value: float) -> str:
    sign = "-" if value < 0 else ""
    integer_str = f"{abs(value):,.2f}".replace(",", "_").replace(
        ".", ",").replace("_", ".")
    return f"{sign}Rp{integer_str}"


def _format_date_list(dates: list[str], limit: int = 2) -> str:
    shown = [str(d) for d in dates[:limit] if d]
    if not shown:
        return "-"
    suffix = f" (+{len(dates) - limit})" if len(dates) > limit else ""
    return ", ".join(shown) + suffix


# ============================================================
# Resolusi nama sheet
# ============================================================
def _resolve_sheet_name(
    requested: str,
    available: list[str],
) -> tuple[str | None, list[str]]:
    """Return (resolved_sheet, suggestions).

    Strategi:
      1. Exact match case-insensitive.
      2. Jika tidak ada: substring match (mis. "OVRAL" ⊂ "PAK OVRAL")
         dan difflib fuzzy, di-dedup, maksimal 3 saran.
    """
    target = str(requested or "").strip()
    if not target:
        return None, []

    # 1. Exact (case-insensitive)
    for name in available:
        if name.strip().casefold() == target.casefold():
            return name, []

    # 2. Substring match
    target_cf = target.casefold()
    sub_matches = [
        name for name in available
        if target_cf in name.casefold()
    ]

    # 3. Fuzzy (difflib)
    fuzzy_matches = difflib.get_close_matches(
        target, available, n=3, cutoff=0.3,
    )

    # Dedupe, substring dulu (lebih intuitif).
    seen: set[str] = set()
    suggestions: list[str] = []
    for name in sub_matches + fuzzy_matches:
        if name in seen:
            continue
        seen.add(name)
        suggestions.append(name)
        if len(suggestions) >= 3:
            break

    return None, suggestions


# ============================================================
# Subcommand: --list
# ============================================================
def _cmd_list(adapter: BInvoiceLedgerAdapter) -> int:
    sheets = adapter.list_sheets()
    if not sheets:
        print("[ERROR] Tidak ada sheet di Spreadsheet B.")
        return 1

    print(f"Sheet tersedia di Spreadsheet B ({len(sheets)}):")
    for i, name in enumerate(sheets, 1):
        print(f"  {i:>3}. {name}")
    print()
    print("Contoh pemakaian:")
    print(f'  python -m Testing.verify_piutang_h_based --sheet "{sheets[0]}"')
    return 0


# ============================================================
# Subcommand: --sheet
# ============================================================
def _cmd_sheet(
    adapter: BInvoiceLedgerAdapter,
    sheet_name: str,
    *,
    detail: bool,
    strict: bool,
) -> int:
    available = adapter.list_sheets()
    resolved, suggestions = _resolve_sheet_name(sheet_name, available)

    if resolved is None:
        print(f"[ERROR] Sheet {sheet_name!r} tidak ditemukan.")
        if suggestions:
            print()
            print("Mungkin maksud Anda:")
            for s in suggestions:
                print(f'  python -m Testing.verify_piutang_h_based '
                      f'--sheet "{s}"')
        else:
            print(f"Sheet tersedia ({len(available)}):")
            for name in available:
                print(f"  - {name}")
        return 2

    rows = adapter.rows(resolved)
    if not rows:
        print(f"[ERROR] Sheet {resolved!r} tidak menghasilkan baris.")
        return 1

    by_sub = _rows_by_sub_agent(rows, resolved)
    print(f"Sheet      : {resolved}")
    print(f"Total baris: {len(rows)}")
    print(f"Sub-agen   : {len(by_sub)}")
    print()

    header = (
        f"{'SUB_AGEN':<24} "
        f"{'PB_H_BASED':>18} "
        f"{'PB_DAILY':>18} "
        f"{'DIFF':>18} "
        f"{'#BATCH':>7} "
        f"{'#CLOSED':>8}"
    )
    print(header)
    print("-" * len(header))

    total_h = 0.0
    total_d = 0.0
    total_batch = 0
    total_closed = 0
    has_in_progress = False
    any_fail = False

    for sub, sub_rows in sorted(
        by_sub.items(), key=lambda kv: kv[0].casefold(),
    ):
        h_result = _pb_h_based(adapter, sub_rows)
        pb_h = float(h_result["pb"])
        pb_d = _pb_daily_based(sub_rows)
        diff = pb_d - pb_h

        total_h += pb_h
        total_d += pb_d
        total_batch += h_result["n_batch"]
        total_closed += h_result["n_closed"]

        if h_result["in_progress"]:
            has_in_progress = True

        if abs(diff) < _DIFF_EPSILON:
            marker = "[OK]  "
        elif diff > 0:
            marker = "[WARN]"
        else:
            marker = "[FAIL]"
            any_fail = True

        print(
            f"{sub:<24} "
            f"{_format_rp(pb_h):>18} "
            f"{_format_rp(pb_d):>18} "
            f"{_format_rp(diff):>18} "
            f"{h_result['n_batch']:>7} "
            f"{h_result['n_closed']:>8} {marker}"
        )

        if detail:
            if h_result["error"]:
                print(f"    [ERR] {h_result['error']}")
            for i, c in enumerate(h_result["closed"], 1):
                print(
                    f"    closed #{i}: "
                    f"H={_format_rp(c['h'])} "
                    f"J={_format_rp(c['j'])} "
                    f"H-J={_format_rp(c['h'] - c['j'])} "
                    f"rows={c['start_row']}..{c['end_row']} "
                    f"dates={_format_date_list(c['invoice_dates'])}"
                )
            for i, c in enumerate(h_result["in_progress"], 1):
                print(
                    f"    in-progress #{i}: "
                    f"total={_format_rp(c['total'])} "
                    f"rows={c['start_row']}..{c['end_row']} "
                    f"n_trx={c['transaction_count']} "
                    f"dates={_format_date_list(c['invoice_dates'])}"
                )

    print("-" * len(header))
    print(
        f"{'TOTAL':<24} "
        f"{_format_rp(total_h):>18} "
        f"{_format_rp(total_d):>18} "
        f"{_format_rp(total_d - total_h):>18} "
        f"{total_batch:>7} {total_closed:>8}"
    )
    print()

    # ---------------- Interpretasi ----------------
    diff = total_d - total_h

    if not has_in_progress and abs(diff) < _DIFF_EPSILON:
        print(
            "[OK] Semua transaksi sudah menjadi batch closed. "
            "PB_H_BASED = PB_DAILY (tidak ada in-progress)."
        )
        return 0

    if diff > _DIFF_EPSILON:
        print(
            f"[WARN] Ada transaksi in-progress yang BELUM menjadi batch "
            f"closed. PB_DAILY OVERCOUNT sebesar {_format_rp(diff)} "
            f"dibanding PB_H_BASED."
        )
        print(
            "       Sesuai logika bisnis §1–§3, PB yang benar adalah "
            "PB_H_BASED (overcount = JUMLAH baris in-progress)."
        )
        return 1 if strict else 0

    if diff < -_DIFF_EPSILON:
        print(
            f"[FAIL] PB_H_BASED > PB_DAILY sebesar {_format_rp(-diff)}."
        )
        print(
            "       Tidak sesuai logika bisnis §1–§3. Kemungkinan: "
            "termin_hari di `transaksi.agen` tidak konsisten dengan "
            "layout sheet B, sehingga `batches_from_rows` "
            "menggabungkan batch yang seharusnya terpisah."
        )
        print(
            "       Periksa: SELECT nama_agen, termin_hari "
            "FROM transaksi.agen WHERE nama_agen = :sheet;"
        )
        return 1

    print("[OK] PB_H_BASED == PB_DAILY (tidak ada perbedaan material).")
    return 0 if not any_fail else 1


# ============================================================
# CLI parser
# ============================================================
def _build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="python -m Testing.verify_piutang_h_based",
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument(
        "--sheet", metavar="NAMA",
        help='Nama sheet (= nama agen). Kutip bila ada spasi: '
             '--sheet "PAK OVRAL".',
    )
    g.add_argument(
        "--list", action="store_true",
        help="Tampilkan daftar seluruh sheet yang tersedia.",
    )
    p.add_argument(
        "--detail", action="store_true",
        help="Tampilkan rincian per batch (closed vs in-progress).",
    )
    p.add_argument(
        "--strict", action="store_true",
        help="Return exit code 1 bila ada [WARN] (default: exit 0 "
             "untuk WARN, exit 1 untuk FAIL).",
    )
    return p


# ============================================================
# Main
# ============================================================
def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)

    adapter = BInvoiceLedgerAdapter()

    if args.list:
        return _cmd_list(adapter)

    return _cmd_sheet(
        adapter,
        args.sheet,
        detail=args.detail,
        strict=args.strict,
    )


if __name__ == "__main__":
    raise SystemExit(main())
#!/usr/bin/env python3
"""Diagnostic batch: H vs Σ(JUMLAH) per batch + compare 2 batchings.

Memisahkan 2 kemungkinan penyebab "Excel di laporan invoice tidak
sesuai source Excel":

  1. DATA ERROR : H column di source spreadsheet ≠ Σ(JUMLAH) untuk
                  batch yang SAMA (row range identik).

  2. KODE ERROR : grouping `batches_from_rows` (transaksi.py) berbeda
                  dari grouping `derivasi.py` (via `__batch_id`).

Pemakaian:
    python -m Testing.diagnose_batch_mismatch --list
    python -m Testing.diagnose_batch_mismatch --sheet KAMAL
    python -m Testing.diagnose_batch_mismatch --sheet CHARLES --limit 50
"""
from __future__ import annotations

import argparse
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any

_HERE = Path(__file__).resolve()
_ROOT = _HERE.parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from src.adapters.spreadsheet_b.transaksi import (  # noqa: E402
    BInvoiceLedgerAdapter,
    row_total,
)


_EPS = 0.01


def _format_rp(v: float) -> str:
    sign = "-" if v < 0 else ""
    return f"{sign}Rp{abs(v):,.0f}".replace(",", ".")


def _resolve_sheet(adapter: BInvoiceLedgerAdapter, name: str) -> str | None:
    target = name.strip().casefold()
    for s in adapter.list_sheets():
        if s.strip().casefold() == target:
            return s
    return None


def _group_by_sub_agent(rows: list[Any]) -> dict[str, list[Any]]:
    groups: dict[str, list[Any]] = defaultdict(list)
    for r in rows:
        key = str(getattr(r, "sub_agent", "") or "").strip()
        if not key:
            key = str(getattr(r, "sheet", "") or "")
        groups[key].append(r)
    return dict(groups)


def _batches_from_derivasi(rows: list[Any]) -> tuple[dict[str, list[Any]], list[Any]]:
    groups: dict[str, list[Any]] = defaultdict(list)
    ungrouped: list[Any] = []
    for r in rows:
        bid = r.data.get("__batch_id")
        if bid:
            groups[str(bid)].append(r)
        else:
            ungrouped.append(r)
    return dict(groups), ungrouped


def _sum_jumlah_in_range(
    rows: list[Any], start_row: int, end_row: int,
) -> float:
    total = 0.0
    for r in rows:
        if start_row <= r.row_number <= end_row:
            total += float(row_total(r.data))
    return total


def _diagnose_sub_agent(
    adapter: BInvoiceLedgerAdapter,
    sub: str,
    sub_rows: list[Any],
    *,
    limit: int,
) -> None:
    print(f"══════ {sub} ({len(sub_rows)} baris) ══════")

    txpy_batches = adapter.batches_from_rows(sub_rows)
    deriv_batches, ungrouped = _batches_from_derivasi(sub_rows)

    print(f"  Batch (transaksi.py) : {len(txpy_batches)}")
    print(
        f"  Batch (derivasi.py)  : {len(deriv_batches)}"
        + (f"  + {len(ungrouped)} baris tanpa __batch_id" if ungrouped else "")
    )

    if len(txpy_batches) != len(deriv_batches):
        print(
            f"  ⚠ BATCHING MISMATCH: "
            f"txpy={len(txpy_batches)} vs derivasi={len(deriv_batches)}"
        )
    print()

    # --- Per-batch: H vs Σ(JUMLAH) ---
    shown = 0
    mismatch_count = 0
    total_diff = 0.0

    print("  ──── Per-batch: Σ(JUMLAH) vs H column ────")
    for i, b in enumerate(txpy_batches, 1):
        start = int(b.get("start_row") or 0)
        end = int(b.get("end_row") or 0)
        sum_jumlah = _sum_jumlah_in_range(sub_rows, start, end)
        h = float(b.get("invoice_receivable") or 0)
        j = float(b.get("payment") or 0)
        diff = sum_jumlah - h

        is_mismatch = abs(diff) > _EPS and h > 0
        if is_mismatch:
            mismatch_count += 1
            total_diff += diff

        if shown < limit or is_mismatch:
            marker = "⚠" if is_mismatch else " "
            print(
                f"  {marker} batch #{i:>3} "
                f"rows {start:>4}..{end:<4} "
                f"n_trx={b.get('transaction_count', 0):<3} "
                f"Σ(JUMLAH)={_format_rp(sum_jumlah):<22} "
                f"H={_format_rp(h):<22} "
                f"J={_format_rp(j):<18} "
                f"diff={_format_rp(diff)}"
            )
            shown += 1

    print()
    if mismatch_count == 0:
        print(f"  [OK] {len(txpy_batches)} batch: H == Σ(JUMLAH) semua.")
        print(
            "       → Kemungkinan: batching txpy != batching derivasi, "
            "atau H tidak konsisten di source."
        )
    else:
        print(
            f"  [MISMATCH] {mismatch_count}/{len(txpy_batches)} batch "
            f"memiliki H ≠ Σ(JUMLAH)."
        )
        print(f"             Total selisih: {_format_rp(total_diff)}")
        print(
            "             → Kemungkinan DATA ERROR di source spreadsheet "
            "(H column tidak sama dengan Σ JUMLAH batch),"
        )
        print(
            "               ATAU batching txpy memotong batch di row yang "
            "salah (partial payment case)."
        )
    print()


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--sheet", metavar="NAMA")
    g.add_argument("--list", action="store_true")
    p.add_argument(
        "--limit", type=int, default=20,
        help="Tampilkan N batch pertama per sub-agen (default 20). "
             "Batch mismatch selalu ditampilkan.",
    )
    args = p.parse_args(argv)

    adapter = BInvoiceLedgerAdapter()

    if args.list:
        sheets = adapter.list_sheets()
        print(f"{len(sheets)} sheet:")
        for i, s in enumerate(sheets, 1):
            print(f"  {i:>3}. {s}")
        return 0

    resolved = _resolve_sheet(adapter, args.sheet)
    if not resolved:
        print(f"[ERROR] Sheet {args.sheet!r} tidak ditemukan.")
        print("Pakai --list untuk melihat daftar.")
        return 2

    rows = adapter.rows(resolved)
    if not rows:
        print(f"[ERROR] Sheet {resolved!r} kosong.")
        return 1

    by_sub = _group_by_sub_agent(rows)
    print(f"Sheet     : {resolved}")
    print(f"Total rows: {len(rows)}")
    print(f"Sub-agen  : {len(by_sub)}")
    print()

    for sub in sorted(by_sub.keys(), key=lambda s: s.casefold()):
        _diagnose_sub_agent(
            adapter, sub, by_sub[sub], limit=args.limit,
        )

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
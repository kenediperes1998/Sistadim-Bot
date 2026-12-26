#!/usr/bin/env python3
# /home/nitesane98/Documents/Sistadim-ERP/Testing/verifikasi_invoice.py
"""Verifikasi status LUNAS / BELUM LUNAS per batch per agen.

Sumber data tunggal (data-driven, tanpa asumsi):
  - `transaksi.batch_summary` (materialisasi DeriveWorker — §2.B PERINTAH_REFACTOR)
  - `transaksi.batch`         (link nama_agen per batch_id)
  - `transaksi.v_ledger_b`    (cross-check `piutang_berjalan` per agen)

Kategorisasi per batch (kontrak §2.B + §2.D PERINTAH_REFACTOR):
  - BELUM_LUNAS    : `outstanding >  0.001`          (harus `is_unpaid = TRUE`)
  - LUNAS_EXACT    : `|outstanding| <= 0.001`        (harus `is_unpaid=FALSE`, `is_overpaid=FALSE`)
  - LUNAS_OVERPAID : `outstanding < -0.001`          (harus `is_unpaid=FALSE`, `is_overpaid=TRUE`)

Invariant yang diperiksa:
  V1: `is_unpaid    == (outstanding > 0.001)`                (per batch)
  V2: `is_overpaid  == (running_balance < -0.001)`           (per batch)
  V3: kategori mutually exclusive: LUNAS_EXACT / LUNAS_OVERPAID / BELUM_LUNAS
  V4: `Σ outstanding(batch_summary) == piutang_berjalan(view)`  (per agen)
  V5: `Σ total_invoice − Σ total_pembayaran == Σ outstanding`   (per agen)
  V6: `count(is_unpaid=TRUE) == count(BELUM_LUNAS)`             (per agen)
  V7: setiap `no_inv` cocok pola `^INV/[A-Z0-9 _.\\-()]+/\\d{3}$`

Penggunaan:
    python -m Testing.verifikasi_invoice
    python -m Testing.verifikasi_invoice --agen "ACONG GROUP"
    python -m Testing.verifikasi_invoice --detail
    python -m Testing.verifikasi_invoice --show-invoices
"""
from __future__ import annotations

import argparse
import re
import sys
from collections import defaultdict
from pathlib import Path

_HERE = Path(__file__).resolve()
_ROOT = _HERE
while _ROOT.parent != _ROOT and not (_ROOT / "src").is_dir():
    _ROOT = _ROOT.parent
sys.path.insert(0, str(_ROOT))

from sqlalchemy import text
from src.database.connection import pg_engine

_EPS = 0.001
_NO_INV_RE = re.compile(r"^INV/[A-Z0-9 _.\-()]+/\d{3}$")

_CATEGORIES = ("LUNAS_EXACT", "LUNAS_OVERPAID", "BELUM_LUNAS")


# ----------------------------------------------------------------
# Fetch
# ----------------------------------------------------------------
def fetch_batches(agen_filter: str | None) -> list[dict]:
    q = """
        SELECT bs.batch_id,
               b.nama_agen,
               bs.sub_agen,
               bs.batch_index,
               bs.no_inv,
               bs.total_invoice,
               bs.total_pembayaran,
               bs.amount_paid,
               bs.outstanding,
               bs.running_balance,
               bs.is_unpaid,
               bs.is_overpaid,
               bs.fifo_source,
               bs.next_invoice_exists,
               bs.jatuh_tempo
          FROM transaksi.batch_summary bs
          JOIN transaksi.batch b ON b.batch_id = bs.batch_id
    """
    params: dict = {}
    if agen_filter:
        q += " WHERE b.nama_agen = :a"
        params["a"] = agen_filter
    q += " ORDER BY b.nama_agen, bs.sub_agen, bs.batch_index"
    with pg_engine.connect() as c:
        return [dict(r._mapping) for r in c.execute(text(q), params).fetchall()]


def fetch_piutang_berjalan(agen: str) -> float | None:
    with pg_engine.connect() as c:
        row = c.execute(text("""
            SELECT DISTINCT piutang_berjalan
              FROM transaksi.v_ledger_b
             WHERE nama_agen = :a
             LIMIT 1
        """), {"a": agen}).fetchone()
    if row is None or row[0] is None:
        return None
    try:
        return float(row[0])
    except (TypeError, ValueError):
        return None


# ----------------------------------------------------------------
# Kategorisasi + invariant per batch
# ----------------------------------------------------------------
def classify(batch: dict) -> str:
    outstanding = float(batch["outstanding"] or 0.0)
    if outstanding > _EPS:
        return "BELUM_LUNAS"
    if outstanding < -_EPS:
        return "LUNAS_OVERPAID"
    return "LUNAS_EXACT"


def verify_batch(batch: dict) -> list[str]:
    errs: list[str] = []
    outstanding = float(batch["outstanding"] or 0.0)
    running = float(batch["running_balance"] or 0.0)
    is_unpaid = bool(batch["is_unpaid"])
    is_overpaid = bool(batch["is_overpaid"])

    # V1: is_unpaid ↔ outstanding > eps
    if is_unpaid != (outstanding > _EPS):
        errs.append(
            f"V1: is_unpaid={is_unpaid} != (outstanding>{_EPS})"
        )
    # V2: is_overpaid ↔ running_balance < -eps
    if is_overpaid != (running < -_EPS):
        errs.append(
            f"V2: is_overpaid={is_overpaid} != (running<-{_EPS})"
        )
    return errs


# ----------------------------------------------------------------
# Main
# ----------------------------------------------------------------
def main(argv=None) -> int:
    p = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.add_argument("--agen", default=None,
                   help="Filter ke satu agen.")
    p.add_argument("--detail", action="store_true",
                   help="Tampilkan detail per batch.")
    p.add_argument("--show-invoices", action="store_true",
                   help="Daftar no_inv per kategori (maks 20/kategori).")
    args = p.parse_args(argv)

    batches = fetch_batches(args.agen)
    if not batches:
        print("Tidak ada batch untuk filter yang diminta.")
        return 0

    per_agen: dict[str, list[dict]] = defaultdict(list)
    for b in batches:
        per_agen[str(b["nama_agen"])].append(b)

    total_fail = 0

    for agen in sorted(per_agen.keys()):
        rows = per_agen[agen]
        counts = {c: 0 for c in _CATEGORIES}
        sum_invoice = 0.0
        sum_payment = 0.0
        sum_amount_paid = 0.0
        sum_outstanding = 0.0
        n_unpaid_flag = 0
        batch_errors: list[tuple[str, list[str]]] = []
        bad_no_inv: list[str] = []

        for b in rows:
            cat = classify(b)
            counts[cat] += 1
            sum_invoice      += float(b["total_invoice"] or 0.0)
            sum_payment      += float(b["total_pembayaran"] or 0.0)
            sum_amount_paid  += float(b["amount_paid"] or 0.0)
            sum_outstanding  += float(b["outstanding"] or 0.0)
            if b["is_unpaid"]:
                n_unpaid_flag += 1
            errs = verify_batch(b)
            if errs:
                batch_errors.append((str(b["batch_id"]), errs))
            if not _NO_INV_RE.match(str(b["no_inv"] or "")):
                bad_no_inv.append(str(b["batch_id"]))

        # V4
        pb_view = fetch_piutang_berjalan(agen)
        v4_err: str | None = None
        if pb_view is None:
            v4_err = "V4 SKIP: piutang_berjalan(view) tidak tersedia"
        elif abs(sum_outstanding - pb_view) > 1.0:
            v4_err = (
                f"V4 FAIL: Σ outstanding={sum_outstanding:,.2f} "
                f"!= piutang_berjalan(view)={pb_view:,.2f}"
            )

        # V5
        v5_err: str | None = None
        lhs = sum_invoice - sum_payment
        if abs(lhs - sum_outstanding) > 1.0:
            v5_err = (
                f"V5 FAIL: Σ invoice−Σ payment={lhs:,.2f} "
                f"!= Σ outstanding={sum_outstanding:,.2f}"
            )

        # V6
        v6_err: str | None = None
        if n_unpaid_flag != counts["BELUM_LUNAS"]:
            v6_err = (
                f"V6 FAIL: count(is_unpaid=TRUE)={n_unpaid_flag} "
                f"!= count(BELUM_LUNAS)={counts['BELUM_LUNAS']}"
            )

        print(f"\n=== {agen} ===")
        print(f"  Total batch       : {len(rows)}")
        print(f"  ✅ LUNAS (exact)  : {counts['LUNAS_EXACT']}")
        print(f"  ✅ LUNAS (overpaid): {counts['LUNAS_OVERPAID']}")
        print(f"  ⏳ BELUM LUNAS    : {counts['BELUM_LUNAS']}")
        print(f"  Σ total_invoice   : Rp{sum_invoice:>18,.0f}")
        print(f"  Σ total_pembayaran: Rp{sum_payment:>18,.0f}")
        print(f"  Σ amount_paid     : Rp{sum_amount_paid:>18,.0f}")
        print(f"  Σ outstanding     : Rp{sum_outstanding:>18,.0f}")
        if pb_view is not None:
            print(f"  piutang_berjalan  : Rp{pb_view:>18,.0f}")

        agen_fail = 0
        for label, err in (("V4", v4_err), ("V5", v5_err), ("V6", v6_err)):
            if err:
                print(f"  ✗ {err}")
                agen_fail += 1
        if batch_errors:
            print(f"  ✗ Per-batch (V1/V2): {len(batch_errors)} batch")
            for bid, errs in batch_errors[:5]:
                for e in errs:
                    print(f"    batch {bid}: {e}")
            agen_fail += len(batch_errors)
        if bad_no_inv:
            print(f"  ✗ V7 no_inv format: {len(bad_no_inv)} batch")
            agen_fail += len(bad_no_inv)

        if args.detail:
            print(f"\n  Detail per batch:")
            for b in rows:
                cat = classify(b)
                mark = {"LUNAS_EXACT": "✅",
                        "LUNAS_OVERPAID": "✅💰",
                        "BELUM_LUNAS": "⏳"}[cat]
                print(
                    f"    {mark} {str(b['sub_agen'] or ''):<22s} "
                    f"#{int(b['batch_index']):>3d} "
                    f"{str(b['no_inv'] or ''):<28s} "
                    f"inv={float(b['total_invoice'] or 0):>12,.0f} "
                    f"paid={float(b['amount_paid'] or 0):>12,.0f} "
                    f"out={float(b['outstanding'] or 0):>12,.0f} "
                    f"[{cat}]"
                )

        if args.show_invoices:
            print(f"\n  Daftar invoice per kategori:")
            for cat_label, cat_key in (
                ("✅ LUNAS (exact)",     "LUNAS_EXACT"),
                ("✅ LUNAS (overpaid)",  "LUNAS_OVERPAID"),
                ("⏳ BELUM LUNAS",       "BELUM_LUNAS"),
            ):
                invs = [b["no_inv"] for b in rows if classify(b) == cat_key]
                if not invs:
                    continue
                print(f"    {cat_label}: {len(invs)} invoice")
                for inv in invs[:20]:
                    print(f"      - {inv}")
                if len(invs) > 20:
                    print(f"      ... (+{len(invs) - 20} lagi)")

        total_fail += agen_fail

    print()
    if total_fail:
        print(f"EXIT 1 — {total_fail} kegagalan.")
        return 1
    print("EXIT 0 — semua invariant LUNAS/BELUM LUNAS lulus.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
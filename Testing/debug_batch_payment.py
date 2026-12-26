#!/usr/bin/env python3
"""Inspeksi raw_pembayaran per baris dalam satu batch_summary.

Menjawab pertanyaan spesifik:
  Apakah INV/ACONG KIRIM/041 benar-benar OVERPAID (payment > invoice)
  atau SHORTFALL (payment < invoice)?

Penggunaan:
    python -m scripts.debug_batch_payment "ACONG GROUP" 41
    python -m scripts.debug_batch_payment "ACONG GROUP" 41 --sub-agen "ACONG KIRIM"
    python -m scripts.debug_batch_payment --no-inv "INV/ACONG KIRIM/041"
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from sqlalchemy import text
from src.database.connection import pg_engine


def _fmt_idr(v):
    try:
        return f"Rp{int(round(float(v))):,}".replace(",", ".")
    except (TypeError, ValueError):
        return str(v)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("sheet", nargs="?", help="Nama agen (sheet).")
    p.add_argument("batch_index", nargs="?", type=int,
                   help="Nomor batch per customer (posisi FIFO).")
    p.add_argument("--sub-agen", default=None,
                   help="Filter sub_agen (wajib bila batch_index ambigu).")
    p.add_argument("--no-inv", default=None,
                   help="Cari berdasarkan no_inv (alternatif batch_index).")
    args = p.parse_args(argv)

    if not (args.sheet or args.no_inv):
        p.error("Wajib menyertakan <sheet> <batch_index> atau --no-inv")
    if not args.no_inv and args.batch_index is None:
        p.error("batch_index wajib bila --no-inv tidak disertakan.")

    where = []
    params: dict = {}
    if args.sheet:
        where.append("b.nama_agen = :sheet")
        params["sheet"] = args.sheet.strip()
    if args.batch_index is not None:
        where.append("bs.batch_index = :idx")
        params["idx"] = int(args.batch_index)
    if args.sub_agen:
        where.append("bs.sub_agen = :sub")
        params["sub"] = args.sub_agen.strip()
    if args.no_inv:
        where.append("bs.no_inv = :no_inv")
        params["no_inv"] = args.no_inv.strip()

    sql_batch = text(
        "SELECT bs.batch_id, bs.sub_agen, bs.batch_index, bs.no_inv, "
        "       bs.total_invoice, bs.total_pembayaran, "
        "       bs.amount_paid, bs.outstanding, bs.running_balance, "
        "       bs.is_unpaid, bs.is_overpaid, bs.fifo_source, "
        "       b.nama_agen, b.tanggal_mulai, b.tanggal_selesai, "
        "       b.termin_hari, a.duedate, a.overdue, bs.jatuh_tempo "
        "  FROM transaksi.batch_summary bs "
        "  JOIN transaksi.batch b USING (batch_id) "
        "  LEFT JOIN transaksi.agen a ON a.nama_agen = b.nama_agen "
        f"WHERE {' AND '.join(where)} "
        " ORDER BY bs.sub_agen, bs.batch_index"
    )

    with pg_engine.connect() as conn:
        rows = conn.execute(sql_batch, params).fetchall()

    if not rows:
        print("[NOT FOUND] Tidak ada baris cocok dengan filter.")
        return 1
    if len(rows) > 1:
        print(f"[AMBIGU] {len(rows)} batch cocok. Persempit dengan "
              f"--sub-agen atau --no-inv.")
        for r in rows:
            print(f"  {r.batch_id} · {r.sub_agen} · batch {r.batch_index} "
                  f"· {r.no_inv}")
        return 1

    m = dict(rows[0]._mapping)
    bid = m["batch_id"]

    print("=" * 78)
    print(f"BATCH            : {bid}")
    print(f"no_inv           : {m['no_inv']}")
    print(f"sub_agen         : {m['sub_agen']}")
    print(f"nama_agen        : {m['nama_agen']}")
    print(f"batch_index      : {m['batch_index']}  (posisi FIFO per sub_agen)")
    print(f"periode          : {m['tanggal_mulai']} s/d {m['tanggal_selesai']}")
    print(f"termin_hari      : {m['termin_hari']}")
    print(f"duedate (agen)   : {m['duedate']}  (None ⇒ fallback termin_hari)")
    print(f"overdue (agen)   : {m['overdue']}")
    print(f"jatuh_tempo      : {m['jatuh_tempo']}")
    print("-" * 78)
    print(f"total_invoice    : {_fmt_idr(m['total_invoice'])}")
    print(f"total_pembayaran : {_fmt_idr(m['total_pembayaran'])}  ← RAW")
    print(f"amount_paid      : {_fmt_idr(m['amount_paid'])}   ← FIFO")
    print(f"outstanding      : {_fmt_idr(m['outstanding'])}  ← FIFO")
    print(f"running_balance  : {_fmt_idr(m['running_balance'])}")
    print(f"is_unpaid        : {m['is_unpaid']}")
    print(f"is_overpaid      : {m['is_overpaid']}")
    print(f"fifo_source      : {m['fifo_source']}")

    delta = float(m["total_pembayaran"] or 0) - float(m["total_invoice"] or 0)
    print("-" * 78)
    if abs(delta) <= 1.0:
        print(f"VERDICT          : LUNAS  (raw_pay == inv, delta ≈ 0)")
    elif delta > 0:
        print(f"VERDICT          : OVERPAID  (raw_pay > inv by "
              f"{_fmt_idr(delta)})")
        print(f"                   → outstanding SEHARUSNYA NEGATIF "
              f"(-{_fmt_idr(delta)})")
    else:
        print(f"VERDICT          : SHORTFALL  (raw_pay < inv by "
              f"{_fmt_idr(abs(delta))})")
        print(f"                   → outstanding SEHARUSNYA POSITIF "
              f"(+{_fmt_idr(abs(delta))})")

    # ---- per-baris ----
    from src.services.derivasi import parse_number
    print("-" * 78)
    print(f"RAWA BARIS dalam batch {bid}:")
    with pg_engine.connect() as conn:
        rows_detail = conn.execute(text(
            "SELECT master_id, tanggal, jumlah, pembayaran, catatan "
            "  FROM transaksi.staging_master "
            " WHERE batch_id = :bid "
            " ORDER BY master_id"
        ), {"bid": bid}).fetchall()

    def _num(v):
        n = parse_number(v)
        return float(n) if n is not None else 0.0

    sum_jml = sum_pay = 0.0
    print(f"  {'master_id':>10}  {'tanggal':<12} "
          f"{'jumlah':>14} {'pembayaran':>14}  catatan")
    for r in rows_detail:
        jml = _num(r.jumlah)
        pay = _num(r.pembayaran)
        sum_jml += jml
        sum_pay += pay
        print(f"  {r.master_id:>10}  {str(r.tanggal or '-'):<12} "
              f"{_fmt_idr(jml):>14} {_fmt_idr(pay):>14}  "
              f"{r.catatan or ''}")
    print("-" * 78)
    print(f"  SUM (jumlah)      = {_fmt_idr(sum_jml)}")
    print(f"  SUM (pembayaran)  = {_fmt_idr(sum_pay)}")
    print("=" * 78)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
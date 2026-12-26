#!/usr/bin/env python3
"""Dump baris transaksi.staging_master untuk batch tertentu.

Cara pakai:
    # Cari berdasarkan batch_id (format DeriveWorker: "<agen>-<seq>")
    python -m scripts.dump_staging_batch --agen "ACONG GROUP" --batch-id "ACONG GROUP-0062"

    # Cari berdasarkan batch_seq (KOLOM BANTU) + sub_agent
    python -m scripts.dump_staging_batch \
        --agen "ACONG GROUP" --sub-agent "ACONG KIRIM" --batch-seq 62

    # Cari berdasarkan piutang_per_invoice > 0 + sub_agent (untuk batch terakhir tiap siklus)
    python -m scripts.dump_staging_batch \
        --agen "ACONG GROUP" --sub-agent "ACONG KIRIM" --only-closing

    # Cari berdasarkan tanggal + sub_agent
    python -m scripts.dump_staging_batch \
        --agen "ACONG GROUP" --sub-agent "ACONG KIRIM" \
        --from 2026-10-08 --to 2026-10-14
"""
from __future__ import annotations
import argparse, sys
from pathlib import Path

_HERE = Path(__file__).resolve()
_ROOT = _HERE
while _ROOT.parent != _ROOT and not (_ROOT / "src").is_dir():
    _ROOT = _ROOT.parent
sys.path.insert(0, str(_ROOT))


def _run(args) -> int:
    from sqlalchemy import text
    from src.database.connection import pg_engine

    where = ["nama_agen = :agen"]
    params = {"agen": args.agen}
    if args.sub_agent:
        where.append("nama_customer = :sub")
        params["sub"] = args.sub_agent
    if args.batch_id:
        where.append("batch_id = :bid")
        params["bid"] = args.batch_id
    if args.batch_seq is not None:
        where.append("batch_seq = :bseq")
        params["bseq"] = args.batch_seq
    if args.only_closing:
        where.append("(total_invoice IS NOT NULL AND total_invoice <> '')")
    # [FIX-DATE-TEXT] `staging_master.tanggal` bertipe TEXT dengan format
    # DD-MM-YYYY. Perbandingan langsung dengan ISO YYYY-MM-DD menghasilkan
    # 0 baris (string "08-10-2026" > "2026-10-08" secara lexicographic).
    # Konversi via to_date() sebelum dibandingkan.
    if args.from_date:
        where.append(
            "to_date(tanggal, 'DD-MM-YYYY') >= to_date(:from_d, 'YYYY-MM-DD')"
        )
        params["from_d"] = args.from_date
    if args.to_date:
        where.append(
            "to_date(tanggal, 'DD-MM-YYYY') <= to_date(:to_d, 'YYYY-MM-DD')"
        )
        params["to_d"] = args.to_date

    sql = f"""
        SELECT master_id, tanggal, nama_agen, nama_customer,
               kristal, serut, harga, jumlah, total_invoice,
               jatuh_tempo, pembayaran, status_invoice,
               piutang_berjalan, batch_id, batch_seq, running_total,
               catatan
          FROM transaksi.staging_master
         WHERE {' AND '.join(where)}
         ORDER BY master_id
    """
    with pg_engine.connect() as conn:
        rows = conn.execute(text(sql), params).fetchall()

    print(f"Row count: {len(rows)}")
    print("-" * 130)
    if not rows:
        print("(kosong)")
        return 2

    total_jumlah = 0.0
    total_pembayaran = 0.0
    for r in rows:
        m = dict(r._mapping)
        jumlah = _to_float(m["jumlah"])
        byr = _to_float(m["pembayaran"])
        total_jumlah += jumlah
        total_pembayaran += byr
        print(
            f"mid={m['master_id']:<6} tgl={str(m['tanggal']):<12} "
            f"cust={str(m['nama_customer'])[:20]:<20} "
            f"kristal={m['kristal']!s:<8} serut={m['serut']!s:<6} "
            f"harga={m['harga']!s:<8} jumlah={m['jumlah']!s:<10} "
            f"TI={m['total_invoice']!s:<10} byr={m['pembayaran']!s:<10} "
            f"status={m['status_invoice']!s:<20} "
            f"bid={m['batch_id']!s:<20} bseq={m['batch_seq']!s}"
        )
    print("-" * 130)
    print(f"TOTAL jumlah     = Rp{int(total_jumlah):,}".replace(",", "."))
    print(f"TOTAL pembayaran = Rp{int(total_pembayaran):,}".replace(",", "."))
    return 0


def _to_float(v) -> float:
    if v in (None, ""):
        return 0.0
    try:
        return float(str(v).replace(".", "").replace(",", ".")) \
            if isinstance(v, str) and "," in v and "." in v \
            else float(str(v))
    except (TypeError, ValueError):
        return 0.0


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--agen", default="ACONG GROUP")
    p.add_argument("--sub-agent", default=None)
    p.add_argument("--batch-id", default=None)
    p.add_argument("--batch-seq", type=int, default=None)
    p.add_argument("--from", dest="from_date", default=None)
    p.add_argument("--to", dest="to_date", default=None)
    p.add_argument("--only-closing", action="store_true")
    return _run(p.parse_args())


if __name__ == "__main__":
    raise SystemExit(main())
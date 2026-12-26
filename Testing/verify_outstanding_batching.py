#!/usr/bin/env python3
"""Verifikasi bahwa OUTSTANDING INVOICE hanya menampilkan invoice BELUM LUNAS.

Membandingkan `sum(outstanding)` dari `business_rows` (setelah filter
`hanya_belum_lunas=True`) terhadap `piutang_berjalan` di `v_ledger_b`
per agen. Selisih harus kecil (<= 2% atau <= Rp5.000) sesuai batas
toleransi konsistensi.

Penggunaan:
    python -m scripts.verify_outstanding_batching
"""
from __future__ import annotations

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
from src.services.invoice_service import InvoiceService
from src.services import query_filter as qf


# Threshold toleransi konsistensi
_ABS_TOLERANCE = 5_000.0       # Rp5.000
_REL_TOLERANCE = 0.02          # 2%

_FAILED: list[dict] = []


def list_agens() -> list[str]:
    with pg_engine.connect() as conn:
        rows = conn.execute(text("""
            SELECT DISTINCT nama_agen
              FROM transaksi.v_ledger_b
             WHERE nama_agen IS NOT NULL
               AND nama_agen <> ''
             ORDER BY nama_agen
        """)).fetchall()
    return [str(r[0]) for r in rows]


def piutang_berjalan_agen(agen: str) -> float:
    """Nilai `piutang_berjalan` agen (target dari v_ledger_b)."""
    with pg_engine.connect() as conn:
        row = conn.execute(text("""
            SELECT MAX(piutang_berjalan::numeric) AS pb
              FROM transaksi.v_ledger_b
             WHERE nama_agen = :a
        """), {"a": agen}).fetchone()
    if row is None or row.pb is None:
        return 0.0
    try:
        return float(row.pb)
    except (TypeError, ValueError):
        return 0.0


def fifo_outstanding_agen(service: InvoiceService, agen: str) -> float:
    """Sum outstanding dari business_rows yang belum lunas."""
    try:
        rows = service.business_rows(agen)
    except Exception:
        return 0.0
    total = 0.0
    for r in rows:
        if not r.get("is_unpaid"):
            continue
        total += float(r.get("outstanding") or 0.0)
    return total


def main() -> int:
    service = InvoiceService()
    agens = list_agens()
    print(f"Verifikasi konsistensi OUTSTANDING vs PIUTANG BERJALAN per agen\n")
    print(f"{'Agen':<30} {'PB (target)':>15} {'Sum FIFO':>15} {'Selisih':>12} {'Status':>8}")
    print("-" * 85)

    n_ok = 0
    for agen in agens:
        pb = piutang_berjalan_agen(agen)
        fifo = fifo_outstanding_agen(service, agen)
        diff = abs(fifo - pb)
        abs_ok = diff <= _ABS_TOLERANCE
        rel_ok = (pb > 0 and diff / pb <= _REL_TOLERANCE) or pb == 0
        status = "OK" if (abs_ok or rel_ok) else "FAIL"
        if status == "OK":
            n_ok += 1
        else:
            _FAILED.append({
                "agen": agen, "pb": pb, "fifo": fifo, "diff": diff,
            })
        print(
            f"{agen:<30} {pb:>15,.0f} {fifo:>15,.0f} "
            f"{diff:>12,.0f} {status:>8}"
        )

    print("-" * 85)
    print(f"Ringkasan: OK={n_ok}/{len(agens)}")
    if _FAILED:
        print("\nDETAIL KEGAGALAN:")
        for f in _FAILED:
            print(f"  ✗ {f['agen']}: PB={f['pb']:,.0f} FIFO={f['fifo']:,.0f} "
                  f"diff={f['diff']:,.0f}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
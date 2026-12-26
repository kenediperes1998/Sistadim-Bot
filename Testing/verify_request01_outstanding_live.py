"""Verifikasi Request 01 — terhadap data LIVE PostgreSQL (read-only).

Membandingkan:
  A. Output `outstanding_by_agent()` — harus ringkas + ada pagination.
  B. Σ `outstanding` semua batch (via `business_rows()`) per agen
     == `PiutangService.summary_per_sub_agent().piutang_berjalan`.

Tidak menulis apa pun ke DB. Hanya SELECT via service layer.

Run:
    python -m scripts.verify_request01_outstanding_live
"""
from __future__ import annotations
import sys, re
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.reports.invoice_report import InvoiceReport
from src.services.piutang_service import PiutangService
from src.services import query_filter as qf


def _parse_idr(text: str) -> float:
    clean = re.sub(r"[^\d]", "", str(text))
    return float(clean) if clean else 0.0


def main() -> int:
    rpt = InvoiceReport()
    psvc = PiutangService()
    failures = 0

    # ---------- A. Format & pagination ----------
    out = rpt.outstanding_by_agent(page=1, page_size=10)
    msg = out.get("message") or ""
    print("=" * 70)
    print("[1] Format & pagination")
    print("=" * 70)
    print(msg)
    print()

    if "OUTSTANDING PER AGEN" not in msg:
        print("[FAIL] header tidak ditemukan")
        failures += 1
    else:
        print("[OK] header ada")

    # Cek pagination HANYA jika jumlah agen > page_size
    pag = out.get("compact_pagination") or {}
    if pag.get("total_pages", 1) > 1:
        if "📄 Halaman 1/" in msg and "Ketik nomor halaman" in msg:
            print("[OK] pagination muncul (total_pages > 1)")
        else:
            print("[FAIL] pagination hilang padahal total_pages > 1")
            failures += 1
    else:
        print("[SKIP] pagination — total agen <= page_size")

    for line in msg.splitlines():
        if re.match(r"^\d+\.\s+\S", line):
            if " inv" in line or " overdue" in line:
                print(f"[FAIL] line panjang: {line!r}")
                failures += 1
                break
    else:
        print("[OK] tidak ada 'inv'/'overdue' per line")

    # ---------- B. Total = Σ piutang berjalan ----------
    print()
    print("=" * 70)
    print("[2] Total Outstanding vs Σ Piutang Berjalan")
    print("=" * 70)
    total_out_msg = 0.0
    for line in msg.splitlines():
        if "Total Outstanding" in line:
            total_out_msg = _parse_idr(line)
            break

    total_piutang = 0.0
    for sheet in psvc.list_sheets():
        subs = psvc.summary_per_sub_agent(sheet)
        for s in subs:
            total_piutang += float(s.get("piutang_berjalan") or 0.0)

    print(f"  Total Outstanding (msg)     : Rp{total_out_msg:,.0f}".replace(",", "."))
    print(f"  Σ Piutang Berjalan (service): Rp{total_piutang:,.0f}".replace(",", "."))
    diff = abs(total_out_msg - total_piutang)
    if diff <= 1.0:
        print(f"[OK] sama (selisih Rp{diff:.0f})")
    else:
        print(f"[FAIL] selisih Rp{diff:,.0f}".replace(",", "."))
        failures += 1

    # ---------- C. Snapshot: top 5 agen ----------
    print()
    print("=" * 70)
    print("[3] Snapshot ranking per agen (top 5, dipakai untuk cross-check)")
    print("=" * 70)
    today = __import__("datetime").date.today()
    raw_rows = rpt._fetch_all_cycle_rows(today)
    groups = qf.group_rows(raw_rows, "sheet")
    ranking = []
    for agen, group in groups.items():
        s = sum(float(r.get("outstanding") or 0) for r in group)
        if abs(s) <= 1.0:
            continue
        ranking.append((agen, s, len(group)))
    ranking.sort(key=lambda x: -x[1])
    for i, (agen, out_val, cnt) in enumerate(ranking[:5], 1):
        print(f"  {i}. {agen:<24s} · Rp{out_val:,.0f} · {cnt} inv".replace(",", "."))

    print()
    if failures:
        print(f"FAILED: {failures} check(s) gagal.")
        return 1
    print("Semua verifikasi LIVE LULUS.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
"""Verifikasi Request 01 — Outstanding Per Agen (A, B, C).

Uji 3 aspek tanpa DB:
  1. Format ringkas (tidak ada `(N inv · RpX overdue)` per line).
  2. Pagination muncul bila agen > MAX_DISPLAY.
  3. `total_out` = Σ semua batch outstanding (match piutang berjalan).

Kontrak fake:
  - `business_rows(sheet, today=..., expand=False)` → list[dict]
    (mirror `InvoiceReport._to_batch_row` — bukan dataclass).
  - Minimal field: sheet, outstanding, jatuh_tempo.

Run:
    python -m scripts.verify_request01_outstanding
"""
from __future__ import annotations
import sys, re
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.reports.invoice_report import InvoiceReport


# ----------------------------------------------------------------------
# Fake service — baris batch-level berbentuk DICT (bukan dataclass)
# ----------------------------------------------------------------------
def _make_batch_row(
    agen: str,
    outstanding: float,
    due: date,
    idx: int,
    paid: float = 0.0,
) -> dict:
    """Mirror field yang dipakai `outstanding_by_agent` + `_row_overdue`.

    Field diambil dari `InvoiceService._to_batch_row`
    (src/services/invoice_service.py) — bukan dikarang.
    """
    return {
        "sheet": agen,
        "agen": agen,
        "sub_agen": agen,
        "nama_customer": agen,
        "batch_id": f"{agen}-{idx:04d}",
        "batch_index": idx,
        "no_inv": f"INV/{agen}/{idx:03d}",
        "tanggal": due.isoformat(),
        "tanggal_awal": due.isoformat(),
        "tanggal_akhir": due.isoformat(),
        "total_invoice": outstanding + paid,
        "pembayaran": paid,
        "amount_paid": paid,
        "outstanding": outstanding,
        "jatuh_tempo": due.isoformat(),
        "is_unpaid": outstanding > 0,
        "status": (
            "PERINGATAN_3_HARI" if outstanding > 0 else "LUNAS"
        ),
    }


class _FakeInvoiceService:
    def __init__(self, rows: list[dict]) -> None:
        self._rows = rows

    def list_sheets(self) -> list[str]:
        return sorted({r["sheet"] for r in self._rows})

    def business_rows(
        self, sheet: str, *, sub_agent=None,
        today=None, expand: bool = False,
    ) -> list[dict]:
        return [r for r in self._rows if r["sheet"] == sheet]


def _build_rows() -> list[dict]:
    today = date.today()
    past = date(today.year - 1, 1, 1)  # due lewat → overdue
    rows: list[dict] = []
    idx = 0
    for i in range(1, 13):             # 12 agen × 1 batch, outstanding +
        idx += 1
        rows.append(_make_batch_row(
            f"AGEN{i:02d}", 10_000_000.0 * i, past, idx,
        ))
    idx += 1
    rows.append(                         # 1 batch overpaid (outstanding −)
        _make_batch_row("OVERPAID", -5_000_000.0, past, idx),
    )
    return rows


def _build_report() -> InvoiceReport:
    return InvoiceReport(service=_FakeInvoiceService(_build_rows()))


# ----------------------------------------------------------------------
# Test 1 — format ringkas
# ----------------------------------------------------------------------
def test_format_ringkas() -> None:
    rpt = _build_report()
    out = rpt.outstanding_by_agent(page=1, page_size=10)
    msg = out["message"]
    assert "OUTSTANDING PER AGEN" in msg, msg
    for line in msg.splitlines():
        if not re.match(r"^\d+\.\s+\S", line):
            continue
        assert " inv" not in line, f"Masih ada 'inv' di line: {line!r}"
        assert " overdue" not in line, (
            f"Masih ada 'overdue' di line: {line!r}"
        )
    print("[OK] format ringkas — tidak ada 'inv'/'overdue' per line")


# ----------------------------------------------------------------------
# Test 2 — pagination
# ----------------------------------------------------------------------
def test_pagination() -> None:
    rpt = _build_report()
    out = rpt.outstanding_by_agent(page=1, page_size=10)
    msg = out["message"]
    assert "📄 Halaman 1/" in msg, msg
    assert "Ketik nomor halaman" in msg, msg
    assert out.get("compact_mode") == "outstanding_by_agent", out.keys()
    pag = out.get("compact_pagination") or {}
    assert pag.get("total_pages") >= 2, pag
    assert pag.get("total") == 12, pag  # overpaid tidak masuk ranking
    print(f"[OK] pagination — {pag}")


# ----------------------------------------------------------------------
# Test 3 — total = piutang berjalan
# ----------------------------------------------------------------------
def test_total_match_piutang() -> None:
    rpt = _build_report()
    out = rpt.outstanding_by_agent(page=1, page_size=10)
    msg = out["message"]
    # Σ semua batch = Σ positif + Σ negatif
    # 10..120 M = 780 M ; overpaid = −5 M → 775 M
    expected = (
        (10 + 20 + 30 + 40 + 50 + 60 + 70 + 80 + 90 + 100 + 110 + 120)
        * 1_000_000
        - 5_000_000
    )
    expected_str = f"Rp{expected:,}".replace(",", ".")
    assert expected_str in msg, (
        f"Total Outstanding tidak = {expected_str}\n{msg}"
    )
    assert "Termasuk kredit agen" in msg, msg
    print(f"[OK] total = piutang berjalan = {expected_str}")


if __name__ == "__main__":
    test_format_ringkas()
    test_pagination()
    test_total_match_piutang()
    print("\nSemua verifikasi LULUS.")
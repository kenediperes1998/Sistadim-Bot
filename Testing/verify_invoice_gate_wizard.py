# /home/nitesane98/Documents/Sistadim-ERP/scripts/verify_invoice_gate_wizard.py
"""Verifikasi wizard `pembuatan_invoice` menghasilkan output IDENTIK
dengan command `buatkan invoice agen <X> <start> sampai <end>`.

Jalankan:
    python -m scripts.verify_invoice_gate_wizard

Mematuhi constraint C.2 — script akan SKIP bila tidak ada agen di DB,
tidak mengarang data.

Yang diuji:
  T1 Happy path  : output wizard == output `_render_custom_range`
                   (URL download di-strip karena base_url dinamis).
  T2 Agen kosong : pesan "tidak ditemukan".
  T3 Format tgl  : "Format tanggal tidak valid".
  T4 End < Start : "harus >= tanggal mulai".
  T5 Wizard callable via registry (all_wizard_names()).

[FIX-T2-TEST] T2/T3/T4 memakai `_step` langsung, BUKAN `_run_wizard`.
`_run_wizard` hanya untuk skenario happy-path karena memuat assertion
`status == "PROMPT"` pada step 1 & 2. Bila dipakai untuk skenario
error, `AssertionError` menyembunyikan pesan error wizard yang
sebenarnya (regresi test, bukan regresi wizard).
"""
from __future__ import annotations

import sys
from pathlib import Path
from unittest.mock import MagicMock


_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))


# ---------------------------------------------------------------------------
# Mock handler — cukup context_manager, _authorize, _get_user_id.
# Setiap pemanggilan membuat handler baru agar state tidak bocor antar-test.
# ---------------------------------------------------------------------------
def _mock_handler() -> MagicMock:
    handler = MagicMock()
    ctx: dict = {}
    handler.context_manager = MagicMock()
    handler.context_manager.get = lambda s: ctx.get(s)
    handler.context_manager.set = lambda s, v: ctx.__setitem__(s, v)
    handler.context_manager.clear = lambda s: ctx.pop(s, None)
    handler._authorize = MagicMock(return_value=None)
    handler._get_user_id = MagicMock(return_value="USR0001")
    return handler


# ---------------------------------------------------------------------------
# Happy-path runner — HANYA untuk T1.
# Melempar AssertionError bila step 1/2 tidak PROMPT (mengindikasikan
# fixture/data uji bermasalah, BUKAN kegagalan wizard).
# ---------------------------------------------------------------------------
def _run_wizard_happy(sheet: str, start: str, end: str) -> dict:
    from src.whatsapp.wizards.invoice_gate import _start, _step

    handler = _mock_handler()
    sender = "verify-sender"
    user_id = "USR0001"

    r = _start(handler, sender, user_id)
    assert r.get("status") == "PROMPT", f"start status={r.get('status')}"

    r = _step(handler, sender, sheet, handler.context_manager.get(sender))
    assert r.get("status") == "PROMPT", (
        f"step1 status={r.get('status')} msg={r.get('message')!r}"
    )
    assert "Customer tersedia" in r.get("message", ""), (
        "step1 tidak menampilkan daftar customer"
    )

    r = _step(handler, sender, start, handler.context_manager.get(sender))
    assert r.get("status") == "PROMPT", (
        f"step2 status={r.get('status')} msg={r.get('message')!r}"
    )

    return _step(handler, sender, end, handler.context_manager.get(sender))


# ---------------------------------------------------------------------------
# Error-path helper — untuk T2/T3/T4.
# Mengembalikan respons step yang relevan TANPA assertion, agar pesan
# error wizard dapat diperiksa apa adanya.
# ---------------------------------------------------------------------------
def _run_until_error(sheet: str, start: str, end: str) -> dict:
    from src.whatsapp.wizards.invoice_gate import _start, _step

    handler = _mock_handler()
    sender = "verify-sender"
    user_id = "USR0001"

    _start(handler, sender, user_id)

    r1 = _step(handler, sender, sheet, handler.context_manager.get(sender))
    if r1.get("status") != "PROMPT":
        return r1  # agen tidak ditemukan / format salah

    r2 = _step(handler, sender, start, handler.context_manager.get(sender))
    if r2.get("status") != "PROMPT":
        return r2  # tanggal mulai invalid

    return _step(handler, sender, end, handler.context_manager.get(sender))


def _strip_dynamic(text: str) -> str:
    """Hapus URL download dari output — base_url dinamis per proses."""
    out_lines = []
    for line in str(text or "").split("\n"):
        if "Download Excel" in line or "http://" in line or "https://" in line:
            continue
        out_lines.append(line)
    return "\n".join(out_lines)


def main() -> int:
    from src.reports.invoice_report import InvoiceReport
    from src.services.invoice_service import InvoiceService
    from src.whatsapp.wizards import all_wizard_names

    # ---------------- T5 ----------------
    print("[T5] Wizard registered")
    if "pembuatan_invoice" not in all_wizard_names():
        print("  [FAIL] 'pembuatan_invoice' tidak terdaftar")
        return 1
    print("  [OK] 'pembuatan_invoice' terdaftar di registry")

    # ---------------- Sumber data ----------------
    service = InvoiceService()
    try:
        all_sheets = service.list_sheets()
    except Exception as exc:  # noqa: BLE001
        print(f"[SKIP] InvoiceService.list_sheets() gagal: {exc}")
        return 0
    if not all_sheets:
        print("[SKIP] Tidak ada agen di ledger B — data uji tidak tersedia.")
        return 0

    agen = all_sheets[0]
    start, end = "01-01-2025", "31-12-2027"

    # ---------------- T1 ----------------
    print(f"\n[T1] Happy path  agen={agen!r}  {start}..{end}")
    try:
        result = _run_wizard_happy(agen, start, end)
    except AssertionError as exc:
        print(f"  [FAIL] fixture: {exc}")
        return 1

    expected = InvoiceReport()._render_custom_range(
        agen, {"start_date": start, "end_date": end},
    )
    if result.get("status") != expected.get("status"):
        print(f"  [FAIL] status: expected={expected.get('status')!r} "
              f"got={result.get('status')!r}")
        return 1
    if _strip_dynamic(result.get("message")) != _strip_dynamic(expected.get("message")):
        print("  [FAIL] message berbeda (URL diabaikan)")
        print("  --- expected ---")
        print(_strip_dynamic(expected.get("message"))[:400])
        print("  --- got ---")
        print(_strip_dynamic(result.get("message"))[:400])
        return 1
    print(f"  [OK] output identik ({len(result.get('message', ''))} chars)")

    # ---------------- T2 ----------------
    # [FIX-T2-TEST] Gunakan `_run_until_error` — bukan `_run_wizard_happy`.
    # Agen tidak ditemukan → error di step 1, pesan asli wizard dipakai
    # untuk asersi.
    print("\n[T2] Agen tidak ditemukan")
    r = _run_until_error("TIDAK_ADA_AGEN_XYZ", start, end)
    ok = (
        r.get("status") == "ERROR"
        and "tidak ditemukan" in r.get("message", "").lower()
    )
    print(f"  {'[OK]' if ok else '[FAIL]'} {r.get('message', '')[:80]!r}")
    if not ok:
        return 1

    # ---------------- T3 ----------------
    print("\n[T3] Format tanggal tidak valid")
    r = _run_until_error(agen, "bukan-tanggal", end)
    ok = (
        r.get("status") == "ERROR"
        and "format tanggal" in r.get("message", "").lower()
    )
    print(f"  {'[OK]' if ok else '[FAIL]'} {r.get('message', '')[:80]!r}")
    if not ok:
        return 1

    # ---------------- T4 ----------------
    print("\n[T4] Tanggal selesai < mulai")
    r = _run_until_error(agen, "31-12-2026", "01-01-2026")
    ok = (
        r.get("status") == "ERROR"
        and "harus" in r.get("message", "").lower()
    )
    print(f"  {'[OK]' if ok else '[FAIL]'} {r.get('message', '')[:80]!r}")
    if not ok:
        return 1

    print("\n[ALL OK]  Wizard invoice_gate lulus seluruh verifikasi.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
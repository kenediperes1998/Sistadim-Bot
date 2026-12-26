"""Verifikasi perbaikan navigasi halaman + drill-down nomor item invoice.

Jalankan:
    python -m Testing.verify_invoice_compact_nav
atau:
    python Testing/verify_invoice_compact_nav.py
"""
from __future__ import annotations

import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from src.reports.invoice_report import (
    InvoiceReport,
    MAX_DISPLAY,
)


def _fake_rows(n: int = 25) -> list[dict]:
    return [
        {
            "no_inv": f"INV/TEST/{i:03d}",
            "jatuh_tempo": f"2026-10-{(i % 28) + 1:02d}",
            "total_invoice": 100_000 + i,
            "sheet": "TEST",
            "sub_agen": "TEST",
            "status": "LANCAR",
            "batch_index": 1,
            "kristal": 10,
            "serut": 0,
            "harga": 10_000,
            "catatan": "",
            "is_unpaid": True,
        }
        for i in range(1, n + 1)
    ]


def _assert(cond: bool, msg: str) -> None:
    if not cond:
        raise AssertionError(msg)


def test_page_1_of_25() -> None:
    rows = _fake_rows(25)
    result = InvoiceReport._render_compact_list(
        rows, "TEST INVOICE", "Belum Lunas", page=1, page_size=MAX_DISPLAY,
    )
    _assert(result["status"] == "SUCCESS", "status bukan SUCCESS")
    pag = result["compact_pagination"]
    _assert(pag["page"] == 1, f"page={pag['page']} != 1")
    _assert(pag["total"] == 25, f"total={pag['total']} != 25")
    _assert(pag["total_pages"] == 3, f"total_pages={pag['total_pages']} != 3")
    _assert(pag["start"] == 1, f"start={pag['start']} != 1")
    _assert(pag["end"] == 10, f"end={pag['end']} != 10")

    msg = result["message"]
    _assert("1. " in msg, "item 1 tidak muncul")
    _assert("10. " in msg, "item 10 tidak muncul")
    _assert("11. " not in msg, "item 11 seharusnya tidak muncul")
    _assert("Halaman 1/3" in msg, "hint halaman tidak muncul")
    _assert("Total 25 invoice" in msg, "total invoice tidak muncul")
    _assert("Ketik nomor halaman (1-3)" in msg, "hint format input halaman tidak ada")
    _assert("Ketik *detail <nomor>*" in msg, "hint detail tidak ada")
    print("[PASS] page 1 of 25")


def test_page_2_of_25() -> None:
    rows = _fake_rows(25)
    result = InvoiceReport._render_compact_list(
        rows, "TEST INVOICE", "Belum Lunas", page=2, page_size=MAX_DISPLAY,
    )
    pag = result["compact_pagination"]
    _assert(pag["page"] == 2, f"page={pag['page']} != 2")
    _assert(pag["start"] == 11, f"start={pag['start']} != 11")
    _assert(pag["end"] == 20, f"end={pag['end']} != 20")

    msg = result["message"]
    _assert("11. " in msg, "item 11 tidak muncul di halaman 2")
    _assert("20. " in msg, "item 20 tidak muncul di halaman 2")
    _assert("21. " not in msg, "item 21 tidak boleh muncul di halaman 2")
    _assert("Halaman 2/3" in msg, "hint halaman 2/3 tidak ada")
    print("[PASS] page 2 of 25")


def test_page_3_of_25() -> None:
    rows = _fake_rows(25)
    result = InvoiceReport._render_compact_list(
        rows, "TEST INVOICE", "Belum Lunas", page=3, page_size=MAX_DISPLAY,
    )
    pag = result["compact_pagination"]
    _assert(pag["page"] == 3, f"page={pag['page']} != 3")
    _assert(pag["start"] == 21, f"start={pag['start']} != 21")
    _assert(pag["end"] == 25, f"end={pag['end']} != 25")
    msg = result["message"]
    _assert("21. " in msg, "item 21 tidak muncul")
    _assert("25. " in msg, "item 25 tidak muncul")
    print("[PASS] page 3 of 25 (last page)")


def test_page_out_of_range_clamped() -> None:
    rows = _fake_rows(25)
    result = InvoiceReport._render_compact_list(
        rows, "TEST INVOICE", "Belum Lunas", page=99, page_size=MAX_DISPLAY,
    )
    pag = result["compact_pagination"]
    _assert(pag["page"] == 3, f"page clamp salah: {pag['page']} != 3")
    print("[PASS] page out-of-range clamped to last page")


def test_non_paginated_hint() -> None:
    rows = _fake_rows(6)
    result = InvoiceReport._render_compact_list(
        rows, "TEST INVOICE", "Belum Lunas",
    )
    pag = result["compact_pagination"]
    _assert(pag["total_pages"] == 1, f"total_pages={pag['total_pages']} != 1")
    msg = result["message"]
    _assert("Ketik nomor item (1-6)" in msg,
            "hint item untuk list tanpa paginasi tidak ada")
    _assert("Ketik nomor halaman" not in msg,
            "hint halaman tidak boleh muncul saat 1 halaman")
    print("[PASS] non-paginated hint (item selection)")


def test_empty_list() -> None:
    result = InvoiceReport._render_compact_list(
        [], "TEST INVOICE", "Belum Lunas",
    )
    _assert("Tidak ada invoice" in result["message"],
            "empty state tidak muncul")
    _assert("compact_pagination" not in result,
            "empty state tidak boleh punya pagination meta")
    print("[PASS] empty list")


def test_list_due_returns_metadata() -> None:
    """Smoke test: list_due mengembalikan metadata yang dibutuhkan."""
    report = InvoiceReport()
    # monkeypatch _invoice_filtered_rows agar tidak butuh DB
    report._invoice_filtered_rows = (  # type: ignore[method-assign]
        lambda mode, filters=None: _fake_rows(25)
    )
    result = report.list_due("outstanding", filters={}, page=2)
    _assert("compact_pagination" in result, "compact_pagination hilang")
    _assert(result["compact_pagination"]["page"] == 2, "page != 2")
    _assert(result["compact_mode"] == "outstanding", "compact_mode hilang")
    _assert("compact_filters" in result, "compact_filters hilang")
    print("[PASS] list_due returns metadata")


def test_handler_context_dispatch() -> None:
    """Verifikasi bahwa handler mengembalikan hasil berbeda untuk
    page-nav vs item-detail pada list terpaginasi."""
    from src.whatsapp.command_handler import WhatsAppCommandHandler

    class _StubUserService:
        def get_user_by_whatsapp(self, *_a, **_k):
            return None

    class _StubCrud:
        pass

    handler = WhatsAppCommandHandler(
        repository=None, user_service=_StubUserService(),
        access_manager=None, session_manager=None,
    )
    # stub authorize (invoice.read always allowed untuk test)
    handler._authorize = lambda user_id, perm: None  # type: ignore[method-assign]
    handler._resolve_active_user_id = lambda sender: "USR0001"  # type: ignore[method-assign]

    # Stub report — data palsu 25 item
    class _StubReport:
        lookahead_days = 30
        def list_due(self, mode="outstanding", *, filters=None,
                     page=1, page_size=10):
            rows = _fake_rows(25)
            return InvoiceReport._render_compact_list(
                rows, "STUB INVOICE", "Belum Lunas",
                page=page, page_size=page_size,
            ) | {
                "compact_mode": mode,
                "compact_filters": dict(filters or {}),
            }
        def _invoice_filtered_rows(self, mode, filters=None):
            return _fake_rows(25)
        def _render_row(self, row, *, base_url=""):
            return [f"ROW no_inv={row['no_inv']}"]
    handler._invoice_report = _StubReport()

    # Kasus A: paginated list → "2" = halaman 2
    page_result = handler._handle_invoice_compact_pending(
        sender="628xxx", raw="2",
        context={
            "action": "invoice_compact_pending",
            "user_id": "USR0001",
            "page": 1, "page_size": 10,
            "total_items": 25, "total_pages": 3,
            "mode": "outstanding",
            "filters": {},
        },
    )
    assert page_result is not None
    assert "Halaman 2/3" in page_result["message"], \
        f"page 2 tidak ter-render: {page_result['message'][:200]}"
    print("[PASS] context dispatch '2' → page 2 (paginated)")

    # Kasus B: non-paginated list → "2" = item 2 detail
    item_result = handler._handle_invoice_compact_pending(
        sender="628xxx", raw="2",
        context={
            "action": "invoice_compact_pending",
            "user_id": "USR0001",
            "page": 1, "page_size": 10,
            "total_items": 6, "total_pages": 1,
            "mode": "outstanding",
            "filters": {"nama_customer": "graha"},
        },
    )
    assert item_result is not None
    assert "DETAIL INVOICE #2" in item_result["message"], \
        f"detail item 2 tidak ter-render: {item_result['message'][:200]}"
    print("[PASS] context dispatch '2' → detail item 2 (non-paginated)")

    # Kasus C: prefix eksplisit `detail 5` → item detail
    detail_result = handler._handle_invoice_compact_pending(
        sender="628xxx", raw="detail 5",
        context={
            "action": "invoice_compact_pending",
            "user_id": "USR0001",
            "page": 1, "page_size": 10,
            "total_items": 25, "total_pages": 3,
            "mode": "outstanding",
            "filters": {},
        },
    )
    assert detail_result is not None
    assert "DETAIL INVOICE #5" in detail_result["message"], \
        f"detail 5 tidak ter-render: {detail_result['message'][:200]}"
    print("[PASS] context dispatch 'detail 5' → item 5 (paginated)")

    # Kasus D: prefix `hal 3` → halaman 3
    hal_result = handler._handle_invoice_compact_pending(
        sender="628xxx", raw="hal 3",
        context={
            "action": "invoice_compact_pending",
            "user_id": "USR0001",
            "page": 1, "page_size": 10,
            "total_items": 25, "total_pages": 3,
            "mode": "outstanding",
            "filters": {},
        },
    )
    assert hal_result is not None
    assert "Halaman 3/3" in hal_result["message"], \
        f"hal 3 tidak ter-render: {hal_result['message'][:200]}"
    print("[PASS] context dispatch 'hal 3' → page 3")

    # Kasus E: batal → menu utama
    cancel_result = handler._handle_invoice_compact_pending(
        sender="628xxx", raw="batal",
        context={"action": "invoice_compact_pending"},
    )
    assert cancel_result is not None
    assert cancel_result.get("status") == "MENU", \
        f"batal tidak kembali ke menu: {cancel_result}"
    print("[PASS] context dispatch 'batal' → MENU")


def main() -> int:
    tests = (
        test_page_1_of_25,
        test_page_2_of_25,
        test_page_3_of_25,
        test_page_out_of_range_clamped,
        test_non_paginated_hint,
        test_empty_list,
        test_list_due_returns_metadata,
        test_handler_context_dispatch,
    )
    failures = 0
    for fn in tests:
        try:
            fn()
        except AssertionError as exc:
            failures += 1
            print(f"[FAIL] {fn.__name__}: {exc}")
        except Exception as exc:  # noqa: BLE001
            failures += 1
            print(f"[ERROR] {fn.__name__}: {type(exc).__name__}: {exc}")
    print()
    if failures:
        print(f"❌ {failures} test(s) gagal.")
        return 1
    print(f"✅ Semua {len(tests)} test LULUS.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
"""Verifikasi Request A (Informasi_Request01.txt):
    "outstanding invoice agen menceng 3" → filter nama_customer="menceng 3".

Read-only. Tidak mengubah DB. Boleh dijalankan sebelum/sesudah re-seed:
- SEBELUM : FAIL (harapan)
- SESUDAH : OK

Jalankan:
    python -m scripts.verify_request01_outstanding_invoice_agent_number
"""
from __future__ import annotations

import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from src.services import query_filter as qf


_OK = 0
_FAIL = 0


def _check(label: str, condition: bool, detail: str = "") -> None:
    global _OK, _FAIL
    if condition:
        print(f"[OK]   {label}")
        _OK += 1
    else:
        print(f"[FAIL] {label}{(' — ' + detail) if detail else ''}")
        _FAIL += 1


# ============================================================
# 1. Pattern capture: nama diakhiri angka di akhir string
# ============================================================
def test_capture_trailing_digit() -> None:
    text = "outstanding invoice agen menceng 3"
    filters = qf.find_filters(text)
    nc = filters.get("nama_customer")
    _check(
        f"find_filters({text!r})['nama_customer'] == 'menceng 3'",
        nc == "menceng 3",
        f"got {nc!r}",
    )


# ============================================================
# 2. Regresi: nama tanpa angka tetap tertangkap
# ============================================================
def test_capture_plain_name() -> None:
    text = "outstanding invoice agen menceng"
    filters = qf.find_filters(text)
    nc = filters.get("nama_customer")
    _check(
        f"find_filters({text!r})['nama_customer'] == 'menceng'",
        nc == "menceng",
        f"got {nc!r}",
    )


# ============================================================
# 3. Regresi: keyword terminator masih menghentikan capture
# ============================================================
def test_capture_stops_at_keyword() -> None:
    text = "laporan invoice agen kamal hari ini"
    filters = qf.find_filters(text)
    nc = filters.get("nama_customer")
    _check(
        f"find_filters({text!r})['nama_customer'] == 'kamal'",
        nc == "kamal",
        f"got {nc!r}",
    )


# ============================================================
# 4. Regresi: multi-token nama tetap utuh
# ============================================================
def test_capture_multi_token() -> None:
    text = "laporan invoice agen pak ovral"
    filters = qf.find_filters(text)
    nc = filters.get("nama_customer")
    _check(
        f"find_filters({text!r})['nama_customer'] == 'pak ovral'",
        nc == "pak ovral",
        f"got {nc!r}",
    )


# ============================================================
# 5. CommandSpec.invoke meneruskan filters ke list_due
# ============================================================
def test_invoke_list_due_propagates_filters() -> None:
    from src.services.intent_registry import CommandSpec
    from src.reports.invoice_report import InvoiceReport

    captured: dict = {}

    def _spy(self, mode="outstanding", *, filters=None, **_kw):
        captured["mode"] = mode
        captured["filters"] = filters
        return {"status": "OK"}

    original = InvoiceReport.list_due
    InvoiceReport.list_due = _spy
    try:
        spec = CommandSpec(
            intent_key="outstanding",
            handler_class="src.reports.invoice_report:InvoiceReport",
            handler_method="list_due",
            permission_code="invoice.read",
            params_model=None,
            extra_kwargs={"mode": "outstanding"},
            audit_required=False,
        )
        spec.invoke(
            raw_text="outstanding invoice agen menceng 3",
            parameter="outstanding invoice",
            parameter_type="outstanding",
            filters={"nama_customer": "menceng 3"},
        )
    finally:
        InvoiceReport.list_due = original

    _check(
        "CommandSpec.invoke → list_due(mode='outstanding', "
        "filters={'nama_customer': 'menceng 3'})",
        captured.get("mode") == "outstanding"
        and captured.get("filters") == {"nama_customer": "menceng 3"},
        f"got mode={captured.get('mode')!r}, filters={captured.get('filters')!r}",
    )


# ============================================================
# 6. find_parameter tetap "outstanding" (bukan terpecah jadi name)
# ============================================================
def test_find_parameter_unchanged() -> None:
    result = qf.find_parameter("outstanding invoice agen menceng 3")
    # DB pattern `outstanding` (priority 22) → extract_group=0
    _check(
        "find_parameter(...) ptype == 'outstanding'",
        result is not None and result[1] == "outstanding",
        f"got {result!r}",
    )


def main() -> int:
    print("=== Verify Request A — outstanding invoice agen <name> <digit> ===")
    test_capture_trailing_digit()
    test_capture_plain_name()
    test_capture_stops_at_keyword()
    test_capture_multi_token()
    test_invoke_list_due_propagates_filters()
    test_find_parameter_unchanged()
    print()
    print(f"OK={_OK}  FAIL={_FAIL}")
    return 0 if _FAIL == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
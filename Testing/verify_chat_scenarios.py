"""Verifikasi DB-driven chat scenario dispatch tanpa menulis ke DB.

Menguji 5 skenario representatif (D) dari daftar_skenario_user.txt:
  1. "invoice batch 1"           → InvoiceReport.by_batch(1)
  2. "invoice terbesar 5"        → InvoiceReport.top_invoices(5)
  3. "penagihan prioritas"       → PenagihanReport.priority(...)
  4. "invoice overdue"           → InvoiceReport.overdue_only()
  5. "penagihan warna hijau"     → PenagihanReport.by_color("hijau")

Pakai:
    python -m scripts.verify_chat_scenarios
"""
from __future__ import annotations
import json
import sys
from pathlib import Path

_THIS = Path(__file__).resolve()
_ROOT = _THIS.parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from src.services.intent_registry import get_registry


CASES = [
    ("invoice batch 1",             "invoice_by_batch",            "by_batch",        1),
    ("invoice terbesar 5",          "invoice_top",                "top_invoices",    5),
    ("invoice overdue",             "invoice_overdue",            "overdue_only",    None),
    ("invoice dengan catatan",      "invoice_with_note",          "with_note",       None),
    ("invoice sudah lunas",         "invoice_paid",               "paid_invoices",   None),
    ("penagihan prioritas",         "penagihan_priority",         "priority",        None),
    ("penagihan overdue",           "penagihan_overdue",          "overdue_only",    None),
    ("penagihan warna hijau",       "penagihan_by_color",         "by_color",        "hijau"),
    ("penagihan batch 2",           "penagihan_by_batch",         "by_batch",        2),
    ("ringkasan invoice",           "invoice_summary",            "summary",         None),
    ("ringkasan invoice jatuh tempo","invoice_due_summary",       "due_summary",     None),
    ("total tagihan",               "penagihan_totals",           "totals",          None),
    ("kirim rekap penagihan",       "penagihan_send_recap",       "send_recap",      None),
]


def main() -> int:
    reg = get_registry()
    health = reg.health()
    print("=" * 72)
    print("REGISTRY HEALTH:", json.dumps(health, indent=2, default=str))
    print("=" * 72)

    if not health.get("db_ok"):
        print("❌ DB tidak tersedia; jalankan `python -m scripts.db.drive_watch_setup` dulu.")
        return 2

    failed = 0
    for text, want_ptype, want_method, want_arg in CASES:
        # [FIX-VERIFY-NONE-SAFE] `get_parameter` boleh return None;
        # jangan langsung unpack.
        parsed = reg.get_parameter(text)
        if parsed is None:
            param, ptype = None, None
        else:
            param, ptype = parsed
        spec = reg.get_command(ptype) if ptype else None
        ok = (
            ptype == want_ptype
            and spec is not None
            and spec.handler_method == want_method
        )
        mark = "✅" if ok else "❌"
        print(f"{mark} {text!r}")
        print(f"    parameter       = {param!r}")
        print(f"    parameter_type  = {ptype!r}  (want={want_ptype!r})")
        if spec:
            print(f"    handler         = {spec.handler_class}.{spec.handler_method}")
            print(f"    permission      = {spec.permission_code!r}")
            print(f"    extra_kwargs    = {spec.extra_kwargs}")
        else:
            print(f"    handler         = (NONE)")
        if not ok:
            failed += 1

    print("=" * 72)
    if failed:
        print(f"❌ {failed} dari {len(CASES)} skenario GAGAL")
        return 1
    print(f"✅ Semua {len(CASES)} skenario OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
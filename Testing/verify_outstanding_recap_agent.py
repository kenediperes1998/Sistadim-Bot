"""Verifikasi end-to-end fitur 'rekap outstanding semua agen'.

Menguji 4 aspek:
  1. Semua 9 trigger phrase dari rekap_outstanding_invoice_semua_agen.txt
     resolve ke ptype='outstanding_recap_agents'.
  2. Guard phrase (bukan fitur ini) TIDAK match ptype tersebut.
  3. get_command('outstanding_recap_agents') mengembalikan spec valid.
  4. spec.invoke() menghasilkan dict dengan marker yang diharapkan
     (dari InvoiceReport.outstanding_by_agent).

Requirement: PostgreSQL reachable (IntentRegistry reload + data fetch).

Penggunaan:
    python -m scripts.db.verify_outstanding_recap_agent
"""
from __future__ import annotations

import sys
from pathlib import Path

_ROOT = Path(__file__).resolve()
while _ROOT.parent != _ROOT and not (_ROOT / "src").is_dir():
    _ROOT = _ROOT.parent
if not (_ROOT / "src").is_dir():
    raise SystemExit("Tidak dapat menemukan root project.")
sys.path.insert(0, str(_ROOT))

_PTYPE = "outstanding_recap_agents"

_TRIGGER_PHRASES = [
    "rekap outstanding semua agen",
    "rekap outstanding semua invoice",
    "outstanding semua agen",
    "outstanding per agen",
    "ringkasan outstanding semua agen",
    "total outstanding semua agen",
    "list outstanding semua agen",
    "daftar outstanding semua agen",
    "sisa tagihan semua agen",
]

_GUARD_PHRASES = [
    "outstanding invoice",
    "outstanding kamal",
    "invoice jatuh tempo",
    "laporan piutang",
    "rekap penjualan",
]


def _test_trigger_phrases() -> int:
    from src.services.intent_registry import get_registry
    reg = get_registry()
    reg.reload()
    fail = 0
    for text in _TRIGGER_PHRASES:
        got = reg.get_parameter(text)
        if got is None or got[1] != _PTYPE:
            print(f"[FAIL] {text!r:50s} -> {got!r}")
            fail += 1
        else:
            print(f"[OK]   {text!r:50s} -> ptype={got[1]!r}")
    return fail


def _test_guard_phrases() -> int:
    from src.services.intent_registry import get_registry
    reg = get_registry()
    reg.reload()
    fail = 0
    for text in _GUARD_PHRASES:
        got = reg.get_parameter(text)
        if got is not None and got[1] == _PTYPE:
            print(f"[FAIL guard] {text!r:30s} -> {got!r} (should NOT match)")
            fail += 1
        else:
            print(f"[OK guard]   {text!r:30s} -> {got!r}")
    return fail


def _test_command_exists() -> int:
    from src.services.intent_registry import get_registry
    reg = get_registry()
    reg.reload()
    spec = reg.get_command(_PTYPE)
    if spec is None:
        print(f"[FAIL] get_command({_PTYPE!r}) = None")
        return 1
    if not spec.handler_class.endswith(":InvoiceReport"):
        print(f"[FAIL] handler_class = {spec.handler_class!r}")
        return 1
    if spec.handler_method != "outstanding_by_agent":
        print(f"[FAIL] handler_method = {spec.handler_method!r}")
        return 1
    print(f"[OK]   get_command({_PTYPE!r}) -> "
          f"{spec.handler_class}::{spec.handler_method}")
    return 0


def _test_invoke() -> int:
    from src.services.intent_registry import get_registry
    reg = get_registry()
    reg.reload()
    spec = reg.get_command(_PTYPE)
    if spec is None:
        print("[SKIP] command tidak ada — jalankan seed dulu.")
        return 1
    try:
        result = spec.invoke(
            raw_text="outstanding semua agen",
            parameter="outstanding semua agen",
            parameter_type=_PTYPE,
            filters={},
        )
    except Exception as exc:  # noqa: BLE001
        print(f"[FAIL] invoke() raised {type(exc).__name__}: {exc}")
        return 1
    if not isinstance(result, dict):
        print(f"[FAIL] invoke() returned {type(result).__name__}")
        return 1
    msg = str(result.get("message") or "")
    msg_upper = msg.upper()
    ok = ("OUTSTANDING PER AGEN" in msg_upper) or ("TIDAK ADA OUTSTANDING" in msg_upper)
    if not ok:
        print(f"[FAIL] unexpected message: {msg[:200]!r}")
        return 1
    print(f"[OK]   invoke() -> {msg[:100]!r}")
    return 0


def main() -> int:
    fails = 0
    print("=== Trigger phrases ===")
    fails += _test_trigger_phrases()
    print()
    print("=== Guard phrases (should NOT match) ===")
    fails += _test_guard_phrases()
    print()
    print("=== Command lookup ===")
    fails += _test_command_exists()
    print()
    print("=== Invoke end-to-end ===")
    fails += _test_invoke()
    print()
    if fails:
        print(f"FAILED: {fails} check(s) gagal.")
        return 1
    print("ALL OK — fitur 'rekap outstanding semua agen' aktif.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
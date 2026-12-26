# scripts/db/fix_invoice_request01.py
"""Perbaikan Request 01 (Informasi_Request01.txt) — invoice DB saja.

Dua perbaikan:
  1. outstanding   : pattern parameternya dibuat bidirectional
                     ("invoice outstanding" ATAU "outstanding invoice").
  2. invoice_list_agent: prefix "agen|customer|pelanggan" dibuat opsional
                     dengan negative lookahead agar sub-tipe lain
                     (jatuh tempo, terbesar, per batch, dll.) tidak
                     tertangkap.

Mode:
    --dry-run (default) : tampilkan diff, TIDAK menulis
    --commit            : tulis DB
    --revert            : hapus pattern yang dikelola file ini
                          (baris pattern lama dari seed / fix_laporan_invoice
                          TIDAK dipulihkan otomatis; jalankan seed ulang
                          atau fix_laporan_invoice.py --commit bila perlu)

Contoh:
    python -m scripts.db.fix_invoice_request01
    python -m scripts.db.fix_invoice_request01 --commit
    python -m scripts.db.fix_invoice_request01 --revert
"""
from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

_HERE = Path(__file__).resolve()
_ROOT = _HERE
while _ROOT.parent != _ROOT and not (_ROOT / "src").is_dir():
    _ROOT = _ROOT.parent
if not (_ROOT / "src").is_dir():
    raise SystemExit(f"Tidak menemukan root project dari {_HERE}")
sys.path.insert(0, str(_ROOT))

from sqlalchemy import text
from src.database.connection import pg_engine

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
log = logging.getLogger("fix_invoice_request01")


# ============================================================
# Definisi pola final (SETELAH fix) — sumber tunggal kebenaran
# ============================================================
_PARAM_GRAMMAR = [
    {
        "parameter_type": "outstanding",
        "pattern": (
            r"\binvoice\s+(?:outstanding|belum\s+lunas|belum\s+dibayar)\b"
            r"|\b(?:outstanding|belum\s+lunas|belum\s+dibayar)\s+invoice\b"
        ),
        "priority": 22,
        "transform": "identity",
        "extract_group": 0,
    },
    {
        "parameter_type": "invoice_list_agent",
        "pattern": (
            r"\blaporan\s+(?:faktur|invoice)\s+"
            r"(?:(?:agen|customer|pelanggan)\s+)?"
            r"(?!jatuh\s+tempo|outstanding|overdue|belum\s+lunas|"
            r"sudah\s+dibayar|bulan\s+ini|hari\s+ini|minggu\s+ini|"
            r"tanpa\s+jatuh\s+tempo|terbesar|terbaru|per\s+batch|"
            r"per\s+warna|per\s+status|dengan\s+catatan|status\b)"
            r"([a-zA-Z][a-zA-Z0-9 .&'/-]+?)\s*$"
        ),
        "priority": 5,
        "transform": "identity",
        "extract_group": 1,
    },
]


def _preview(conn):
    """Bandingkan pattern DB saat ini vs target."""
    current = {}
    for r in conn.execute(text(
        "SELECT parameter_type, pattern FROM security.parameter_grammar"
    )):
        current.setdefault(r[0], []).append(r[1])

    diff = []
    for e in _PARAM_GRAMMAR:
        pt = e["parameter_type"]
        old = current.get(pt, [])
        target = e["pattern"]
        if old == [target]:
            diff.append({"ptype": pt, "status": "OK", "old": old, "new": target})
        elif not old:
            diff.append({"ptype": pt, "status": "INSERT", "old": [], "new": target})
        else:
            diff.append({"ptype": pt, "status": "REPLACE", "old": old, "new": target})
    return diff


def _apply(conn):
    n = 0
    for e in _PARAM_GRAMMAR:
        pt = e["parameter_type"]
        conn.execute(
            text("DELETE FROM security.parameter_grammar "
                 "WHERE parameter_type = :pt"),
            {"pt": pt},
        )
        conn.execute(text("""
            INSERT INTO security.parameter_grammar
                (parameter_type, pattern, priority, transform,
                 extract_group, is_active, language)
            VALUES (:pt, :pat, :prio, :tr, :eg, TRUE, 'id')
        """), {
            "pt": pt, "pat": e["pattern"],
            "prio": e["priority"], "tr": e["transform"],
            "eg": e["extract_group"],
        })
        n += 1
    return n


def _revert(conn):
    n = 0
    for e in _PARAM_GRAMMAR:
        r = conn.execute(
            text("DELETE FROM security.parameter_grammar "
                 "WHERE parameter_type = :pt"),
            {"pt": e["parameter_type"]},
        )
        n += int(r.rowcount or 0)
    return n


def _reset_cache():
    try:
        from src.services.intent_registry import reset_registry
        reset_registry()
        log.info("IntentRegistry cache di-reset.")
    except Exception as e:  # noqa: BLE001
        log.warning("Reset cache gagal: %s", e)


def _verify() -> int:
    """Verifikasi Request 01 — cek behavior, bukan nilai parameter mentah.

    Alasan mengapa ekspektasi `(None, ptype)` SALAH untuk extract_group=0:
        `IntentRegistry.get_parameter()` mengembalikan
            (m.group(0), ptype)   # extract_group=0
        bukan (None, ptype). Nilai `parameter` (matched text) memang
        diabaikan oleh handler invoice:
            - list_due         → mode dari extra_kwargs, param diabaikan
            - due_soon         → int(parameter) ValueError → skipped
            - overdue_only     → parameter tidak dipakai
            - invoice_list_all → mode dari extra_kwargs, param diabaikan
    Karena itu pengecekan yang benar adalah memeriksa (a) ptype dan
    (b) HASIL spec.invoke() → marker header pada message.

    Setiap kasus di tabel menguji satu aspek `Informasi_Request01.txt`:
      - "outstanding invoice"          → ptype outstanding       → OUTSTANDING INVOICE
      - "invoice outstanding"          → idem                    → OUTSTANDING INVOICE
      - "laporan invoice <name>"       → ptype invoice_list_agent → "— <name>"
      - "laporan invoice agen <name>"  → idem (regresi)          → "— <name>"
    """
    from src.services.intent_registry import get_registry
    reg = get_registry()
    reg.reload()

    # (input, expected_ptype, marker_header_message, expected_parameter)
    checks: list[tuple[str, str, str | None, str | None]] = [
        # --- Request A: bidirectional outstanding ---
        ("outstanding invoice",             "outstanding",        "OUTSTANDING INVOICE", None),
        ("invoice outstanding",             "outstanding",        "OUTSTANDING INVOICE", None),
        ("invoice belum lunas",             "outstanding",        "OUTSTANDING INVOICE", None),
        # --- Request B: optional prefix (agen|customer|pelanggan) ---
        ("laporan invoice pak ovral",       "invoice_list_agent", "OUTSTANDING INVOICE", "pak ovral"),
        ("laporan invoice agen pak ovral",  "invoice_list_agent", "OUTSTANDING INVOICE", "pak ovral"),
        ("laporan invoice customer citra",  "invoice_list_agent", "OUTSTANDING INVOICE", "citra"),
        ("laporan invoice pelanggan budi",  "invoice_list_agent", "OUTSTANDING INVOICE", "budi"),
        # --- Regresi: sub-tipe TIDAK boleh tertangkap invoice_list_agent ---
        ("laporan invoice",                 "invoice_list_all",   "OUTSTANDING INVOICE", None),
        ("laporan invoice terbesar",        "invoice_top",        None,                  None),
        ("laporan invoice overdue",         "invoice_overdue",    None,                  None),
    ]

    ok, fail = 0, 0
    for text_in, expected_ptype, marker, expected_param in checks:
        got = reg.get_parameter(text_in)

        # (1) ptype harus sesuai
        if got is None or got[1] != expected_ptype:
            fail += 1
            log.info("[FAIL] %-32s ptype got=%r expected=%r",
                     text_in, got, expected_ptype)
            continue

        # (2) parameter untuk invoice_list_agent WAJIB nama (bukan
        #     matched text lengkap), karena InvoiceReport.list_due
        #     memakai parameter sebagai filter nama_customer.
        if expected_param is not None and got[0] != expected_param:
            fail += 1
            log.info("[FAIL] %-32s parameter got=%r expected=%r",
                     text_in, got[0], expected_param)
            continue

        # (3) Behavior — marker header pada message hasil spec.invoke()
        if marker:
            spec = reg.get_command(expected_ptype)
            if spec is None:
                fail += 1
                log.info("[FAIL] %-32s CommandSpec '%s' hilang",
                         text_in, expected_ptype)
                continue
            try:
                filters = (
                    {"nama_customer": expected_param}
                    if expected_param else {}
                )
                out = spec.invoke(
                    raw_text=text_in,
                    parameter=got[0],
                    parameter_type=got[1],
                    filters=filters,
                )
            except Exception as exc:  # noqa: BLE001
                fail += 1
                log.info("[FAIL] %-32s invoke error: %s", text_in, exc)
                continue
            if out is None or marker not in (out.get("message") or ""):
                fail += 1
                log.info("[FAIL] %-32s marker %r tidak ada di message",
                         text_in, marker)
                continue

        ok += 1
        log.info("[OK ] %-32s ptype=%s param=%r",
                 text_in, expected_ptype, got[0])

    log.info("Ringkasan: OK=%d FAIL=%d", ok, fail)
    return 0 if fail == 0 else 1


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    g = p.add_mutually_exclusive_group()
    g.add_argument("--commit", action="store_true",
                   help="Tulis DB.")
    g.add_argument("--revert", action="store_true",
                   help="Hapus pattern yang dikelola file ini.")
    g.add_argument("--verify", action="store_true",
                   help="Verifikasi runtime tanpa menulis DB.")
    args = p.parse_args(argv)

    if args.verify:
        return _verify()

    with pg_engine.begin() as conn:
        if args.revert:
            n = _revert(conn)
            log.info("REVERT — %d baris dihapus.", n)
            _reset_cache()
            return 0

        diff = _preview(conn)
        log.info("=== Preview diff ===")
        for d in diff:
            log.info("  [%s] %s", d["status"], d["ptype"])
            if d["status"] in ("INSERT", "REPLACE"):
                log.info("       OLD=%r", d["old"])
                log.info("       NEW=%r", d["new"])

        if not args.commit:
            log.info("=== DRY-RUN — tambahkan --commit untuk menulis ===")
            return 0

        n = _apply(conn)
        log.info("=== SELESAI — %d pattern ditulis ===", n)
        _reset_cache()

    log.info("Verifikasi cepat: python -m scripts.db.fix_invoice_request01 --verify")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
"""Perbaiki "laporan invoice" (dan "laporan invoice agen X") via DB saja.

Masalah:
    "laporan invoice" → kosong.
    Penyebab: `_dispatch_report_command` meneruskan `q` catch-all dari
    `qf._regex_parse_nlq` ke `qf.filter_rows` → semua row difilter keluar.

Solusi (Opsi A — tanpa ubah codebase):
    Manfaatkan jalur `_dispatch_chat_scenario` yang dipanggil DULUAN di
    `handle()` dan SUDAH punya fix `[FIX-SCENARIO-Q]` (buang `q` jika
    identik dengan raw text).

    Tambah 7 baris di 4 tabel:
      - parameter_grammar : 2 pola deteksi
      - filter_grammar    : 1 pola untuk nama_customer
      - intent            : 2 FK
      - intent_command    : 2 handler dispatch

Batasan yang disadari (jujur):
    ✅ "laporan invoice"               → terperbaiki (outstanding)
    ✅ "laporan faktur"                → terperbaiki (outstanding)
    ✅ "laporan invoice agen KAMAL"    → terperbaiki (outstanding KAMAL)
    ✅ "laporan invoice customer X"    → terperbaiki (outstanding X)
    ❌ "laporan invoice <filter lain>" → tetap kosong (butuh fix codebase)

Mode:
    --dry-run (default) : tampilkan diff, TIDAK menulis
    --commit            : tulis DB
    --revert            : hapus 7 baris yang ditambahkan (rollback)

Contoh:
    python -m Testing.fix_laporan_invoice             # preview
    python -m Testing.fix_laporan_invoice --commit    # apply
    python -m Testing.fix_laporan_invoice --revert    # rollback
"""
from __future__ import annotations

import argparse
import json
import logging
import sys
from pathlib import Path

_HERE = Path(__file__).resolve()
ROOT = _HERE
while ROOT.parent != ROOT and not (ROOT / "src").is_dir():
    ROOT = ROOT.parent
if not (ROOT / "src").is_dir():
    raise SystemExit(f"Tidak dapat menemukan root project dari {_HERE}")
sys.path.insert(0, str(ROOT))

from sqlalchemy import text
from src.database.connection import pg_engine

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
log = logging.getLogger("fix_laporan_invoice")


# ============================================================
# SEED DEFINITION (7 baris)
# ============================================================
_INTENTS = [
    ("invoice_list_all",   "INVOICE_LIST_ALL",
     "laporan invoice/faktur tanpa filter (outstanding)"),
    ("invoice_list_agent", "INVOICE_LIST_AGENT",
     "laporan invoice/faktur per agen/customer (outstanding)"),
]

# ptype custom (bukan standar) → lolos filter di _dispatch_chat_scenario.
_PARAM_GRAMMAR = [
    # Pattern A: "laporan invoice" / "laporan faktur" (tanpa nama)
    #   priority 10, extract_group=0 → whole match "laporan invoice"
    {
        "parameter_type": "invoice_list_all",
        "pattern": r"\blaporan\s+(?:faktur|invoice)\s*$",
        "priority": 10,
        "transform": "identity",
        "extract_group": 0,
    },
    # Pattern B: "laporan invoice agen X" / "laporan invoice customer Y"
    #   priority 5 (lebih spesifik, dievaluasi dulu), extract_group=1
    #   → return "X" sebagai parameter
    {
        "parameter_type": "invoice_list_agent",
        "pattern": (
            r"\blaporan\s+(?:faktur|invoice)\s+"
            r"(?:agen|customer|pelanggan)\s+"
            r"([a-zA-Z][a-zA-Z0-9 .&'/-]+?)\s*$"
        ),
        "priority": 5,
        "transform": "identity",
        "extract_group": 1,
    },
]

# Filter grammar: ambil nama dari "… agen X" / "… customer Y" setelah
# "laporan invoice/faktur". Pola sengaja spesifik (butuh prefix "laporan")
# agar tidak mengganggu skenario lain ("pengiriman agen X", "komisi agen X").
_FILTER_GRAMMAR = [
    {
        "filter_key": "nama_customer",
        "pattern": (
            r"\blaporan\s+(?:faktur|invoice)\s+"
            r"(?:agen|customer|pelanggan)\s+"
            r"([a-zA-Z][a-zA-Z0-9 .&'/-]+?)\s*$"
        ),
        "priority": 50,
        "transform": "identity",
        "extract_group": 1,
    },
]

# Handler dispatch.
_INTENT_COMMANDS = [
    # Tanpa filter → list_due("outstanding"), compact list bersih
    {
        "intent_key":     "invoice_list_all",
        "handler_class":  "src.reports.invoice_report:InvoiceReport",
        "handler_method": "list_due",
        "permission_code": "invoice.read",
        "extra_kwargs":   {"mode": "outstanding"},
    },
    # Dengan filter → generate("X", "invoice_list_agent", filters={nama_customer:X})
    #   ptype "invoice_list_agent" ≠ "name" tapi filters.nama_customer
    #   tetap difilter oleh qf.filter_rows → hanya baris sheet X yang lolos.
    #   generate() menyaring _is_unpaid=True → outstanding saja.
    {
        "intent_key":     "invoice_list_agent",
        "handler_class":  "src.reports.invoice_report:InvoiceReport",
        "handler_method": "generate",
        "permission_code": "invoice.read",
        "extra_kwargs":   {},
    },
]


# ============================================================
# ACTIONS
# ============================================================
def _preview(conn) -> dict:
    """Cek mana yang sudah ada / belum."""
    existing_intents = {
        r[0] for r in conn.execute(text(
            "SELECT intent_key FROM security.intent"
        ))
    }
    existing_commands = {
        r[0] for r in conn.execute(text(
            "SELECT intent_key FROM security.intent_command"
        ))
    }
    existing_params = {
        (r[0], r[1]) for r in conn.execute(text(
            "SELECT parameter_type, pattern "
            "  FROM security.parameter_grammar"
        ))
    }
    existing_filters = {
        (r[0], r[1]) for r in conn.execute(text(
            "SELECT filter_key, pattern FROM security.filter_grammar"
        ))
    }

    diff = {
        "intent_new": [
            (k, s, d) for k, s, d in _INTENTS if k not in existing_intents
        ],
        "intent_command_new": [
            e for e in _INTENT_COMMANDS
            if e["intent_key"] not in existing_commands
        ],
        "parameter_grammar_new": [
            e for e in _PARAM_GRAMMAR
            if (e["parameter_type"], e["pattern"]) not in existing_params
        ],
        "filter_grammar_new": [
            e for e in _FILTER_GRAMMAR
            if (e["filter_key"], e["pattern"]) not in existing_filters
        ],
    }
    return diff


def _apply(conn) -> int:
    n = 0
    for k, s, d in _INTENTS:
        conn.execute(text("""
            INSERT INTO security.intent
                (intent_key, claude_schema, command, description, is_active)
            VALUES (:k, :s, NULL, :d, TRUE)
            ON CONFLICT (intent_key) DO NOTHING
        """), {"k": k, "s": s, "d": d})
        n += 1

    for e in _INTENT_COMMANDS:
        conn.execute(text("""
            INSERT INTO security.intent_command
                (intent_key, handler_class, handler_method,
                 permission_code, extra_kwargs, audit_required, is_active)
            VALUES (:k, :hc, :hm, :perm, CAST(:kw AS JSONB), FALSE, TRUE)
            ON CONFLICT (intent_key) DO UPDATE SET
                handler_class   = EXCLUDED.handler_class,
                handler_method  = EXCLUDED.handler_method,
                permission_code = EXCLUDED.permission_code,
                extra_kwargs    = EXCLUDED.extra_kwargs,
                is_active       = TRUE
        """), {
            "k":    e["intent_key"],
            "hc":   e["handler_class"],
            "hm":   e["handler_method"],
            "perm": e["permission_code"],
            "kw":   json.dumps(e["extra_kwargs"]),
        })
        n += 1

    for e in _PARAM_GRAMMAR:
        # DELETE dulu untuk pattern+ptype sama (idempotent)
        conn.execute(text(
            "DELETE FROM security.parameter_grammar "
            " WHERE parameter_type = :pt AND pattern = :pat"
        ), {"pt": e["parameter_type"], "pat": e["pattern"]})
        conn.execute(text("""
            INSERT INTO security.parameter_grammar
                (parameter_type, pattern, priority, transform,
                 extract_group, is_active, language)
            VALUES (:pt, :pat, :prio, :tr, :eg, TRUE, 'id')
        """), {
            "pt": e["parameter_type"], "pat": e["pattern"],
            "prio": e["priority"], "tr": e["transform"],
            "eg": e["extract_group"],
        })
        n += 1

    for e in _FILTER_GRAMMAR:
        conn.execute(text(
            "DELETE FROM security.filter_grammar "
            " WHERE filter_key = :fk AND pattern = :pat"
        ), {"fk": e["filter_key"], "pat": e["pattern"]})
        conn.execute(text("""
            INSERT INTO security.filter_grammar
                (filter_key, pattern, priority, transform,
                 extract_group, is_active)
            VALUES (:fk, :pat, :prio, :tr, :eg, TRUE)
        """), {
            "fk": e["filter_key"], "pat": e["pattern"],
            "prio": e["priority"], "tr": e["transform"],
            "eg": e["extract_group"],
        })
        n += 1

    return n


def _revert(conn) -> int:
    n = 0
    for e in _FILTER_GRAMMAR:
        r = conn.execute(text(
            "DELETE FROM security.filter_grammar "
            " WHERE filter_key = :fk AND pattern = :pat"
        ), {"fk": e["filter_key"], "pat": e["pattern"]})
        n += int(r.rowcount or 0)
    for e in _PARAM_GRAMMAR:
        r = conn.execute(text(
            "DELETE FROM security.parameter_grammar "
            " WHERE parameter_type = :pt AND pattern = :pat"
        ), {"pt": e["parameter_type"], "pat": e["pattern"]})
        n += int(r.rowcount or 0)
    for e in _INTENT_COMMANDS:
        r = conn.execute(text(
            "DELETE FROM security.intent_command WHERE intent_key = :k"
        ), {"k": e["intent_key"]})
        n += int(r.rowcount or 0)
    for k, *_ in _INTENTS:
        r = conn.execute(text(
            "DELETE FROM security.intent WHERE intent_key = :k"
        ), {"k": k})
        n += int(r.rowcount or 0)
    return n


def _reset_cache() -> None:
    try:
        from src.services.intent_registry import reset_registry
        reset_registry()
        log.info("IntentRegistry cache di-reset.")
    except Exception as e:  # noqa: BLE001
        log.warning("Reset cache gagal: %s", e)


# ============================================================
# MAIN
# ============================================================
def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    g = p.add_mutually_exclusive_group()
    g.add_argument("--commit", action="store_true",
                   help="Tulis DB.")
    g.add_argument("--revert", action="store_true",
                   help="Hapus 7 baris yang ditambahkan (rollback).")
    args = p.parse_args(argv)

    with pg_engine.begin() as conn:
        if args.revert:
            n = _revert(conn)
            log.info("REVERT — %d baris dihapus.", n)
            _reset_cache()
            return 0

        diff = _preview(conn)
        total_new = (
            len(diff["intent_new"])
            + len(diff["intent_command_new"])
            + len(diff["parameter_grammar_new"])
            + len(diff["filter_grammar_new"])
        )

        log.info("=== Preview diff ===")
        log.info("intent baru            : %d", len(diff["intent_new"]))
        for k, s, d in diff["intent_new"]:
            log.info("  + %-22s → schema=%s  (%s)", k, s, d)
        log.info("intent_command baru    : %d",
                 len(diff["intent_command_new"]))
        for e in diff["intent_command_new"]:
            log.info("  + %-22s → %s::%s",
                     e["intent_key"],
                     e["handler_class"].split(":")[-1],
                     e["handler_method"])
        log.info("parameter_grammar baru : %d",
                 len(diff["parameter_grammar_new"]))
        for e in diff["parameter_grammar_new"]:
            log.info("  + %-22s prio=%d extract=%d ← %s",
                     e["parameter_type"], e["priority"],
                     e["extract_group"], e["pattern"][:60])
        log.info("filter_grammar baru    : %d",
                 len(diff["filter_grammar_new"]))
        for e in diff["filter_grammar_new"]:
            log.info("  + %-22s prio=%d extract=%d ← %s",
                     e["filter_key"], e["priority"],
                     e["extract_group"], e["pattern"][:60])
        log.info("Total baris akan ditulis: %d", total_new)

        if not args.commit:
            log.info("=== DRY-RUN — tambahkan --commit untuk menulis. ===")
            return 0

        if total_new == 0:
            log.info("=== Tidak ada gap — semua baris sudah ada di DB. ===")
            return 0

        n = _apply(conn)
        log.info("=== SELESAI — %d baris ditulis. ===", n)
        _reset_cache()

    log.info("")
    log.info("Verifikasi:")
    log.info("  psql -c \"SELECT parameter_type, pattern "
             "FROM security.parameter_grammar "
             "WHERE parameter_type LIKE 'invoice_list%%';\"")
    log.info("  psql -c \"SELECT intent_key, handler_method "
             "FROM security.intent_command "
             "WHERE intent_key LIKE 'invoice_list%%';\"")
    log.info("Uji di WhatsApp:")
    log.info("  - 'laporan invoice'")
    log.info("  - 'laporan invoice agen kamal'")
    log.info("  - 'laporan faktur'")
    log.info("Rollback:")
    log.info("  python -m Testing.fix_laporan_invoice --revert")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
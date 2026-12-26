"""Fix "laporan piutang [agen|customer|pelanggan] X" via DB saja — mirror pola invoice.

Masalah:
    "laporan piutang agen X" → kosong.
    Penyebab: `_dispatch_report_command` meneruskan `q` catch-all dari
    `qf._regex_parse_nlq` ke `qf.filter_rows` / `_search_sheets` → semua
    sheet difilter keluar (tidak ada nama sheet yang mengandung kata
    "laporan" atau "piutang").

    "piutang X" (tanpa "laporan") juga tidak dikenali handler manapun.

Solusi:
    Manfaatkan `_dispatch_chat_scenario` yang dipanggil DULUAN di
    `handle()` dan sudah punya fix `[FIX-SCENARIO-Q]` (buang `q` jika
    identik dengan raw text).

    Tambah 4 baris di 4 tabel:
      - parameter_grammar : 1 pola deteksi (single-agent, prefix
                            "laporan" opsional)
      - filter_grammar    : 1 pola untuk nama_customer
      - intent            : 1 FK
      - intent_command    : 1 handler dispatch

[FIX-PIUTANG-REQUEST01] 2026-10-21 — patch iterasi ini:
    * `_AGENT_RE` diubah dari
          `\\blaporan\\s+piutang\\s+...`  (mensyaratkan "laporan")
      menjadi
          `\\b(?:laporan\\s+)?piutang\\s+...`  (prefix opsional)
      sehingga `piutang pak ovral` dan `piutang balkot 1` juga
      tertangkap. Sesuai Informasi_Request01.txt poin 2 dan 3.
    * `_OLD_AGENT_RE` disimpan agar `_apply()` dan `_revert()` bisa
      membersihkan **pattern lama** yang masih aktif di DB akibat
      re-run script sebelumnya.
    * `_apply()` menghapus pattern lama + pattern baru sebelum insert
      (idempotent terhadap perubahan pattern).
    * Filter_grammar di-key on (filter_key, pattern ∈ {new, old}) agar
      tidak menghapus pattern milik `seed_intent_registry.py`
      (yang berbagi filter_key "nama_customer").
    * Ditambahkan `--verify` mode (mirror fix_invoice_request01.py).

Mode:
    python -m scripts.db.fix_laporan_piutang             # dry-run
    python -m scripts.db.fix_laporan_piutang --commit
    python -m scripts.db.fix_laporan_piutang --revert
    python -m scripts.db.fix_laporan_piutang --verify
"""
from __future__ import annotations
import argparse, json, logging, sys
from pathlib import Path

_HERE = Path(__file__).resolve()
ROOT = _HERE
while ROOT.parent != ROOT and not (ROOT / "src").is_dir():
    ROOT = ROOT.parent
sys.path.insert(0, str(ROOT))

from sqlalchemy import text
from src.database.connection import pg_engine

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
log = logging.getLogger("fix_laporan_piutang")


_INTENTS = [
    ("piutang_list_agent", "PIUTANG_LIST_AGENT",
     "laporan piutang / piutang per agen/customer (single agent)"),
]

# ---------------------------------------------------------------------------
# [FIX-PIUTANG-REQUEST01] Prefix "laporan" dibuat OPSIONAL.
#
# Pattern lama (masih mungkin ada di DB jika script sudah pernah di-run):
#     r"\\blaporan\\s+piutang\\s+..."
#     — HANYA match "laporan piutang X".
#
# Pattern baru:
#     r"\\b(?:laporan\\s+)?piutang\\s+..."
#     — match "laporan piutang X" DAN "piutang X".
#
# Negative lookahead WAJIB tetap ada agar tidak menabrak
# `parameter_type="summary"` / `"compact"` / `"today"` yang sudah ada.
# Daftar stopword mengikuti kebutuhan di `Informasi_Request01.txt`
# (semua/total/ringkasan/summary/list/daftar/compact/snapshot/temporal/
# lunas/outstanding/overdue).
# ---------------------------------------------------------------------------
_OLD_AGENT_RE = (
    r"\blaporan\s+piutang\s+"
    r"(?:(?:agen|customer|pelanggan)\s+)?"
    r"(?!semua\b|total\b|ringkasan\b|summary\b|list\b|daftar\b|"
    r"compact\b|snapshot\b|hari\b|bulan\b|tahun\b|terbaru\b|"
    r"lunas\b|outstanding\b|overdue\b)"
    r"([a-zA-Z][a-zA-Z0-9 .&'/-]+?)\s*$"
)

_AGENT_RE = (
    r"\b(?:laporan\s+)?piutang\s+"
    r"(?:(?:agen|customer|pelanggan)\s+)?"
    r"(?!semua\b|total\b|ringkasan\b|summary\b|list\b|daftar\b|"
    r"compact\b|snapshot\b|hari\b|bulan\b|tahun\b|terbaru\b|"
    r"lunas\b|outstanding\b|overdue\b)"
    r"([a-zA-Z][a-zA-Z0-9 .&'/-]+?)\s*$"
)

_PARAM_GRAMMAR = [
    {"parameter_type": "piutang_list_agent",
     "pattern": _AGENT_RE, "priority": 5,
     "transform": "identity", "extract_group": 1},
]

_FILTER_GRAMMAR = [
    {"filter_key": "nama_customer",
     "pattern": _AGENT_RE, "priority": 50,
     "transform": "identity", "extract_group": 1},
]

_INTENT_COMMANDS = [
    {"intent_key": "piutang_list_agent",
     "handler_class": "src.reports.piutang_report:PiutangReport",
     "handler_method": "generate",
     "permission_code": "invoice.read",
     "extra_kwargs": {}},
]


def _preview(conn):
    e_intents = {r[0] for r in conn.execute(text(
        "SELECT intent_key FROM security.intent"))}
    e_cmds = {r[0] for r in conn.execute(text(
        "SELECT intent_key FROM security.intent_command"))}
    e_params = {(r[0], r[1]) for r in conn.execute(text(
        "SELECT parameter_type, pattern FROM security.parameter_grammar"))}
    e_filters = {(r[0], r[1]) for r in conn.execute(text(
        "SELECT filter_key, pattern FROM security.filter_grammar"))}

    return {
        "intent_new":        [(k, s, d) for k, s, d in _INTENTS if k not in e_intents],
        "intent_command_new":[e for e in _INTENT_COMMANDS if e["intent_key"] not in e_cmds],
        "param_new":         [e for e in _PARAM_GRAMMAR if (e["parameter_type"], e["pattern"]) not in e_params],
        "filter_new":        [e for e in _FILTER_GRAMMAR if (e["filter_key"], e["pattern"]) not in e_filters],
    }


def _apply(conn):
    n = 0
    for k, s, d in _INTENTS:
        conn.execute(text("""
            INSERT INTO security.intent
                (intent_key, claude_schema, command, description, is_active)
            VALUES (:k, :s, NULL, :d, TRUE)
            ON CONFLICT (intent_key) DO NOTHING
        """), {"k": k, "s": s, "d": d}); n += 1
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
        """), {"k": e["intent_key"], "hc": e["handler_class"],
               "hm": e["handler_method"], "perm": e["permission_code"],
               "kw": json.dumps(e["extra_kwargs"])}); n += 1
    for e in _PARAM_GRAMMAR:
        # [FIX-PIUTANG-REQUEST01] Hapus kedua pattern (baru + lama) agar
        # re-run dengan pattern berubah tidak meninggalkan row usang.
        conn.execute(text(
            "DELETE FROM security.parameter_grammar "
            "WHERE parameter_type = :pt AND pattern IN (:new_pat, :old_pat)"
        ), {"pt": e["parameter_type"],
            "new_pat": e["pattern"], "old_pat": _OLD_AGENT_RE})
        conn.execute(text("""
            INSERT INTO security.parameter_grammar
                (parameter_type, pattern, priority, transform,
                 extract_group, is_active, language)
            VALUES (:pt, :pat, :prio, :tr, :eg, TRUE, 'id')
        """), {"pt": e["parameter_type"], "pat": e["pattern"],
               "prio": e["priority"], "tr": e["transform"],
               "eg": e["extract_group"]}); n += 1
    for e in _FILTER_GRAMMAR:
        # [FIX-PIUTANG-REQUEST01] Key on (filter_key, pattern pair) —
        # JANGAN delete by filter_key saja karena `seed_intent_registry.py`
        # juga memakai filter_key "nama_customer" dengan pattern berbeda.
        conn.execute(text(
            "DELETE FROM security.filter_grammar "
            "WHERE filter_key = :fk AND pattern IN (:new_pat, :old_pat)"
        ), {"fk": e["filter_key"],
            "new_pat": e["pattern"], "old_pat": _OLD_AGENT_RE})
        conn.execute(text("""
            INSERT INTO security.filter_grammar
                (filter_key, pattern, priority, transform, extract_group, is_active)
            VALUES (:fk, :pat, :prio, :tr, :eg, TRUE)
        """), {"fk": e["filter_key"], "pat": e["pattern"],
               "prio": e["priority"], "tr": e["transform"],
               "eg": e["extract_group"]}); n += 1
    return n


def _revert(conn):
    n = 0
    for e in _FILTER_GRAMMAR:
        r = conn.execute(text(
            "DELETE FROM security.filter_grammar "
            "WHERE filter_key = :fk AND pattern IN (:new_pat, :old_pat)"
        ), {"fk": e["filter_key"],
            "new_pat": e["pattern"], "old_pat": _OLD_AGENT_RE})
        n += int(r.rowcount or 0)
    for e in _PARAM_GRAMMAR:
        r = conn.execute(text(
            "DELETE FROM security.parameter_grammar "
            "WHERE parameter_type = :pt AND pattern IN (:new_pat, :old_pat)"
        ), {"pt": e["parameter_type"],
            "new_pat": e["pattern"], "old_pat": _OLD_AGENT_RE})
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


def _reset_cache():
    try:
        from src.services.intent_registry import reset_registry
        reset_registry(); log.info("IntentRegistry cache di-reset.")
    except Exception as e:  # noqa: BLE001
        log.warning("Reset cache gagal: %s", e)


def _verify() -> int:
    """[FIX-PIUTANG-REQUEST01] Verifikasi perilaku end-to-end.

    Langkah:
      1. Cek `security.parameter_grammar` mem-parse seluruh varian
         input sesuai `Informasi_Request01.txt`.
      2. Cek `PiutangReport.generate(parameter, "piutang_list_agent",
         filters=…)` menyaring ke satu agen saja.
      3. Cek `PiutangReport.generate(None, None, filters={})` TETAP
         menampilkan multi-agen (regresi — tidak boleh berubah).
    """
    from src.services.intent_registry import get_registry
    from src.reports.piutang_report import PiutangReport

    reg = get_registry()
    reg.reload()

    # ---------- 1. Pattern parsing ----------
    cases = [
        ("laporan piutang pak ovral",        "pak ovral"),
        ("piutang pak ovral",                "pak ovral"),
        ("laporan piutang agen pak ovral",   "pak ovral"),
        ("laporan piutang balkot 1",         "balkot 1"),
        ("laporan piutang agen balkot 1",    "balkot 1"),
        ("piutang balkot 1",                 "balkot 1"),
    ]
    fail = 0
    for text_in, exp_param in cases:
        got = reg.get_parameter(text_in)
        if got != (exp_param, "piutang_list_agent"):
            print(f"[FAIL pattern] {text_in!r} → {got!r} "
                  f"(expected {exp_param!r}, 'piutang_list_agent')")
            fail += 1
        else:
            print(f"[OK  pattern] {text_in!r} → {got!r}")

    # Guard: pattern baru TIDAK boleh menangkap mode lain.
    guard_cases = [
        ("laporan piutang",                None),
        ("laporan piutang semua",          "compact"),
        ("piutang semua",                  "compact"),
        ("ringkasan piutang",              "summary"),
    ]
    for text_in, expected_ptype in guard_cases:
        got = reg.get_parameter(text_in)
        got_ptype = got[1] if got else None
        if got_ptype != expected_ptype:
            print(f"[FAIL guard] {text_in!r} → {got!r} "
                  f"(expected ptype={expected_ptype!r})")
            fail += 1
        else:
            print(f"[OK  guard] {text_in!r} → ptype={got_ptype!r}")

    if fail:
        print(f"\nPATTERN CHECKS FAILED: {fail}")
        return 1

    # ---------- 2. Report single-agent ----------
    report = PiutangReport()
    for name in ("pak ovral", "balkot 1"):
        result = report.generate(
            name, "piutang_list_agent",
            filters={"nama_customer": name},
        )
        msg = str(result.get("message") or "")
        if name.upper() not in msg.upper():
            print(f"[FAIL report] {name!r}: nama agen tidak muncul")
            return 1
        # Pastikan TIDAK bocor agen lain
        for other in ("TEBET", "GROUP MAKSUM", "HAUS", "KEBAYORAN",
                      "KAMAL"):
            if other.lower() == name.lower():
                continue
            if other in msg.upper():
                print(f"[FAIL report] {name!r}: agen lain {other!r} "
                      f"bocor di output")
                return 1
        print(f"[OK  report] {name!r}: single-agent OK")

    # ---------- 3. Regresi: tanpa ptype, tetap multi-agent ----------
    result = report.generate(None, None, filters={})
    msg = str(result.get("message") or "")
    found_agents = sum(
        1 for a in ("TEBET", "PAK OVRAL", "HAUS", "KAMAL")
        if a in msg.upper()
    )
    if found_agents < 2:
        print(f"[FAIL regresi] multi-agent tidak berfungsi "
              f"(found={found_agents})")
        return 1
    print(f"[OK  regresi] multi-agent OK ({found_agents} agen terdeteksi)")

    print("\nSemua verifikasi LULUS.")
    return 0


def main(argv=None) -> int:
    p = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    g = p.add_mutually_exclusive_group()
    g.add_argument("--commit", action="store_true")
    g.add_argument("--revert", action="store_true")
    g.add_argument("--verify", action="store_true")
    args = p.parse_args(argv)

    if args.verify:
        return _verify()

    with pg_engine.begin() as conn:
        if args.revert:
            n = _revert(conn); log.info("REVERT — %d baris dihapus.", n)
            _reset_cache(); return 0

        diff = _preview(conn)
        total = (len(diff["intent_new"]) + len(diff["intent_command_new"])
                 + len(diff["param_new"]) + len(diff["filter_new"]))

        log.info("=== Preview diff ===")
        for k, s, d in diff["intent_new"]:
            log.info("  + intent %-22s schema=%s", k, s)
        for e in diff["intent_command_new"]:
            log.info("  + command %-22s → %s::%s", e["intent_key"],
                     e["handler_class"].split(":")[-1], e["handler_method"])
        for e in diff["param_new"]:
            log.info("  + param %-22s prio=%d", e["parameter_type"], e["priority"])
        for e in diff["filter_new"]:
            log.info("  + filter %-22s prio=%d", e["filter_key"], e["priority"])
        log.info("Total baris: %d", total)

        if not args.commit:
            log.info("=== DRY-RUN — --commit untuk menulis ===")
            return 0
        if total == 0:
            log.info("=== Tidak ada gap ===")
            return 0

        n = _apply(conn)
        log.info("=== SELESAI — %d baris ditulis ===", n)
        _reset_cache()

    log.info("Verifikasi: python -m scripts.db.fix_laporan_piutang --verify")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
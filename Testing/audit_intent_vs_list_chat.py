"""Audit READ-ONLY: bandingkan 8 tabel security.* vs Master Data/.../list_chat.txt.

Tidak menulis ke DB. Tidak mengimpor src.* kecuali untuk koneksi.
"""
from __future__ import annotations
import re, sys
from collections import defaultdict, Counter
from pathlib import Path
from sqlalchemy import text

_HERE = Path(__file__).resolve()
ROOT = _HERE
while ROOT.parent != ROOT and not (ROOT / "src").is_dir():
    ROOT = ROOT.parent
if not (ROOT / "src").is_dir():
    raise SystemExit(f"Tidak dapat menemukan root project dari {_HERE}")
sys.path.insert(0, str(ROOT))

from src.database.connection import pg_engine  # noqa: E402

LIST_TXT = ROOT / "Master Data" / "format Respon UI" / "list_chat.txt"

# Pemetaan file → report (hanya 01-10; 11-12 tidak ada di list_chat.txt)
FILE_TO_REPORT = {
    "01": "produksi",  "02": "pengiriman", "03": "penjualan",
    "04": "invoice_due", "05": "piutang",  "06": "pembayaran",
    "07": "invoice",   "08": "komisi",     "09": "penagihan",
    "10": "keterangan_agen",
}

RE_ROW = re.compile(r"^(\d{2}-\d+)\s*\|\s*(D|R)\s*\|\s*\"?([^\"]+?)\"?\s*\|\s*(.+?)\s*$")


def parse_list_chat() -> list[dict]:
    rows: list[dict] = []
    for raw in LIST_TXT.read_text(encoding="utf-8").splitlines():
        line = raw.rstrip()
        m = RE_ROW.match(line)
        if not m:
            continue
        code, typ, phrases, method = m.group(1), m.group(2), m.group(3), m.group(4)
        report = FILE_TO_REPORT.get(code.split("-")[0])
        if not report:
            continue
        rows.append({
            "code": code, "type": typ, "phrases": phrases,
            "method": method.strip(), "report": report,
        })
    return rows


def load_db() -> dict:
    out = {"intent": set(), "intent_command": {}, "parameter_grammar": [],
           "filter_grammar": [], "intent_trigger": [], "intent_synonym": {},
           "lexicon": {}, "intent_pattern": 0}
    with pg_engine.connect() as c:
        for r in c.execute(text("SELECT intent_key FROM security.intent")):
            out["intent"].add(r[0])
        for r in c.execute(text(
            "SELECT intent_key, handler_class, handler_method FROM security.intent_command")):
            out["intent_command"][r[0]] = (r[1], r[2])
        for r in c.execute(text(
            "SELECT parameter_type, pattern, priority FROM security.parameter_grammar "
            "WHERE is_active=TRUE ORDER BY priority")):
            out["parameter_grammar"].append((r[0], re.compile(r[1]), r[2]))
        for r in c.execute(text(
            "SELECT filter_key, pattern FROM security.filter_grammar WHERE is_active=TRUE")):
            out["filter_grammar"].append((r[0], re.compile(r[1])))
        for r in c.execute(text(
            "SELECT keyword, intent_keys FROM security.intent_trigger WHERE is_active=TRUE")):
            out["intent_trigger"].append((r[0], list(r[1] or [])))
        for r in c.execute(text(
            "SELECT phrase, canonical_intent FROM security.intent_synonym WHERE is_active=TRUE")):
            out["intent_synonym"][r[0].lower()] = r[1]
        for r in c.execute(text(
            "SELECT phrase, intent FROM security.lexicon WHERE is_active=TRUE AND status='APPROVED'")):
            out["lexicon"][r[0].lower()] = r[1]
        out["intent_pattern"] = int(c.execute(text(
            "SELECT count(*) FROM security.intent_pattern")).scalar() or 0)
    return out


def resolve_via_db(text_in: str, db: dict) -> tuple[str | None, str]:
    """Coba resolve frasa via DB; return (route, source_label)."""
    low = " ".join(text_in.lower().split())
    # 1) parameter_grammar → parameter_type
    for ptype, rx, _prio in db["parameter_grammar"]:
        if rx.search(low):
            return ptype, "parameter_grammar"
    # 2) intent_synonym → canonical intent
    if low in db["intent_synonym"]:
        return db["intent_synonym"][low], "intent_synonym"
    # 3) lexicon (APPROVED)
    if low in db["lexicon"]:
        return db["lexicon"][low], "lexicon"
    return None, ""


def main() -> int:
    rows = parse_list_chat()
    db = load_db()
    print(f"Total skenario ter-parse: {len(rows)}")
    print(f"D: {sum(1 for r in rows if r['type']=='D')}  "
          f"R: {sum(1 for r in rows if r['type']=='R')}")
    print()

    # --- baseline: method yang punya intent_command ---
    db_methods = {m for _k, (h, m) in db["intent_command"].items()}
    print("Method ter-seed di intent_command (via handler_method):")
    print("  ", sorted(db_methods))
    print()

    # --- coverage matrix per report ---
    per_report = defaultdict(lambda: Counter())
    for row in rows:
        per_report[row["report"]]["total"] += 1
        per_report[row["report"]][row["type"]] += 1
        if row["type"] != "D":
            continue
        # ekstrak method dari "generate(parameter_type=\"today\")"
        m = re.search(r"([A-Za-z_][A-Za-z0-9_]*)\(", row["method"])
        method_name = m.group(1) if m else row["method"]
        covered_by_db = (
            method_name in db_methods
            or method_name == "generate"  # generic: dianggap "handled by fallback"
        )
        per_report[row["report"]]["covered_by_db" if covered_by_db
                                  else "UNSEEDED"] += 1

    print(f"{'report':18} {'total':>5} {'D':>3} {'R':>3} {'D in DB':>8} {'D UNSEEDED':>11}")
    print("-" * 60)
    for report, c in sorted(per_report.items()):
        print(f"{report:18} {c['total']:>5} {c['D']:>3} {c['R']:>3} "
              f"{c.get('covered_by_db',0):>8} {c.get('UNSEEDED',0):>11}")

    # --- gap deteksi: frasa D yang TIDAK match parameter_grammar ---
    print("\n== Contoh D yang TIDAK match parameter_grammar (sampai 40 baris) ==")
    n = 0
    for row in rows:
        if row["type"] != "D":
            continue
        first_phrase = row["phrases"].split("/")[0].strip().strip('"')
        route, source = resolve_via_db(first_phrase, db)
        if route is None:
            n += 1
            print(f"  {row['code']:8} {first_phrase!r:55} → {row['method']}")
            if n >= 40:
                break

    # --- ringkasan akhir ---
    print("\n== Ringkasan tabel DB ==")
    print(f"  intent              : {len(db['intent'])}")
    print(f"  intent_command      : {len(db['intent_command'])}")
    print(f"  parameter_grammar   : {len(db['parameter_grammar'])}")
    print(f"  filter_grammar      : {len(db['filter_grammar'])}")
    print(f"  intent_trigger      : {len(db['intent_trigger'])}")
    print(f"  intent_synonym      : {len(db['intent_synonym'])}")
    print(f"  lexicon (APPROVED)  : {len(db['lexicon'])}")
    print(f"  intent_pattern      : {db['intent_pattern']} (dinamis)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
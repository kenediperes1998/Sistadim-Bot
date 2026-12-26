"""Audit v2 — parse lengkap + kategorisasi coverage yang jujur.

Perbaikan v1:
  - Regex parser menangkap semua baris (multi-phrase, R, A/B suffix).
  - Strip marker [xxx]/(xxx) sebelum ekstrak method_name.
  - Kategori D:
      D-DB       : match parameter_grammar ATAU intent_command method
      D-QF       : match static qf._regex_parse_nlq
      D-HTTP     : export_excel/export_csv (endpoint, bukan intent)
      D-INVALID  : input invalid (bukan skenario)
      D-EMPTY    : marker kondisi data kosong (bukan gap)
      D-GAP      : TRUE GAP (harus 0)
    R rows = info saja (belum diimplementasi).
"""
from __future__ import annotations
import re, sys
from collections import Counter, defaultdict
from pathlib import Path
from sqlalchemy import text

_HERE = Path(__file__).resolve()
ROOT = _HERE
while ROOT.parent != ROOT and not (ROOT / "src").is_dir():
    ROOT = ROOT.parent
sys.path.insert(0, str(ROOT))

from src.database.connection import pg_engine                  # noqa: E402
from src.services.query_filter import _regex_parse_nlq         # noqa: E402

LIST_TXT = ROOT / "Master Data" / "format Respon UI" / "list_chat.txt"

FILE_TO_REPORT = {
    "01": "produksi", "02": "pengiriman", "03": "penjualan",
    "04": "invoice_due", "05": "piutang", "06": "pembayaran",
    "07": "invoice", "08": "komisi", "09": "penagihan",
    "10": "keterangan_agen",
}

# (\d{2}-\d+[A-Z]? | R\d+)  |  [DR]  |  phrase(s)  |  method
RE_ROW = re.compile(
    r"^\s*([0-9]{2}-[0-9]+[A-Z]?|R[0-9]+)\s*\|\s*([DR])\s*\|\s*(.+?)\s*\|\s*(.+?)\s*$"
)
RE_PHRASES_SPLIT = re.compile(r'"\s*/\s*"')
RE_MARKER = re.compile(r"\s*[\[\(][^\]\)]*[\]\)]\s*$")
RE_METHOD_CALL = re.compile(r"([A-Za-z_][A-Za-z0-9_]*)\s*\(")

HTTP_METHODS = {"export_excel", "export_csv", "send_recap",
                "send_reminder", "send_invoice_to_customer"}


def _split_phrases(raw: str) -> list[str]:
    parts = RE_PHRASES_SPLIT.split(raw)
    return [p.strip().strip('"').strip() for p in parts if p.strip().strip('"').strip()]


def _strip_marker(method: str) -> str:
    return RE_MARKER.sub("", method).strip()


def _method_name(method: str) -> str | None:
    m = RE_METHOD_CALL.search(_strip_marker(method))
    return m.group(1) if m else None


def parse_list_chat() -> list[dict]:
    rows: list[dict] = []
    for line in LIST_TXT.read_text(encoding="utf-8").splitlines():
        m = RE_ROW.match(line)
        if not m:
            continue
        code, typ, raw_phrases, method = m.groups()
        report = FILE_TO_REPORT.get(code.split("-")[0]) if "-" in code else None
        if not report:
            continue
        rows.append({
            "code": code, "type": typ,
            "phrases": _split_phrases(raw_phrases),
            "method": method.strip(), "report": report,
        })
    return rows


def load_db() -> dict:
    out = {"intent_grammar": [], "db_methods": set(),
           "qf_ptypes": set()}
    with pg_engine.connect() as c:
        for r in c.execute(text(
            "SELECT parameter_type, pattern FROM security.parameter_grammar "
            "WHERE is_active ORDER BY priority"
        )):
            out["intent_grammar"].append((r[0], re.compile(r[1], re.I)))
        for r in c.execute(text(
            "SELECT handler_method FROM security.intent_command WHERE is_active"
        )):
            out["db_methods"].add(r[0])
    return out


def _classify(row: dict, db: dict) -> str:
    if row["type"].startswith("R"):
        return "R-INFO"
    if not row["phrases"]:
        return "D-INVALID"
    method_stripped = _strip_marker(row["method"]).lower()
    if "invalid" in method_stripped:
        return "D-INVALID"

    phrase = row["phrases"][0]
    low = " ".join(phrase.lower().split())

    # 1) DB grammar (parameter_grammar)
    for ptype, rx in db["intent_grammar"]:
        if rx.search(low):
            return "D-DB"
    # 2) intent_command method
    mname = _method_name(row["method"])
    if mname and (mname == "generate" or mname in db["db_methods"]):
        return "D-DB"
    # 3) HTTP endpoint
    if mname and mname in HTTP_METHODS:
        return "D-HTTP"
    # 4) static qf
    try:
        qf = _regex_parse_nlq(phrase)
        if qf.get("parameter_type") or qf.get("filters"):
            return "D-QF"
    except Exception:
        pass
    # 5) data-empty markers (valid scenario, but not a gap)
    if any(k in method_stripped for k in
           ("fallback", "kosong", "empty", "paging", "lunas", "lebih bayar")):
        return "D-EMPTY"
    return "D-GAP"


def main() -> int:
    rows = parse_list_chat()
    db = load_db()

    per_report = defaultdict(Counter)
    cats = Counter()
    gaps: list[dict] = []

    for row in rows:
        cat = _classify(row, db)
        cats[cat] += 1
        per_report[row["report"]][cat] += 1
        if cat == "D-GAP":
            gaps.append(row)

    print(f"Total skenario: {len(rows)}  (D={sum(1 for r in rows if r['type'].startswith('D'))}  "
          f"R={sum(1 for r in rows if r['type'].startswith('R'))})")
    print()
    print(f"{'report':18} " +
          " ".join(f"{c:>8}" for c in
                   ["D-DB","D-QF","D-HTTP","D-EMPTY","D-INVALID","R-INFO","D-GAP"]))
    print("-" * 82)
    for report, c in sorted(per_report.items()):
        print(f"{report:18} " +
              " ".join(f"{c.get(k,0):>8}" for k in
                       ["D-DB","D-QF","D-HTTP","D-EMPTY","D-INVALID","R-INFO","D-GAP"]))

    print()
    print("== Total kategori ==")
    for cat, n in cats.most_common():
        print(f"  {cat:12} {n}")

    print()
    if gaps:
        print(f"== TRUE GAP ({len(gaps)}) ==")
        for g in gaps:
            print(f"  {g['code']:10} {g['phrases'][0]!r:50} → {g['method']}")
    else:
        print("✅ Tidak ada TRUE GAP — semua skenario D tertangani.")
    return 0 if not gaps else 1


if __name__ == "__main__":
    raise SystemExit(main())
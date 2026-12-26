#!/usr/bin/env python3
"""Verifikasi FORMAT output KomisiReport terhadap 08_laporan_komisi.txt.

Pendekatan:
  1. Muat file referensi `08_laporan_komisi.txt`.
  2. Ekstrak blok output per skenario (baris ber-indentasi TAB).
  3. Normalisasi nilai spesifik (Rp, qty, tanggal, nama agen/customer)
     di KEDUA sisi → sehingga perbandingan murni struktural.
  4. Bandingkan baris-demi-baris.

Tidak menyentuh DB. Fixture diinjeksi lewat engine palsu.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT))

from src.reports.komisi_report import KomisiReport
from src.ui import SEPARATOR_LIGHT, CLIP, USER, CAL, ID, BOX, CRYSTAL, \
    BANKNOTE, RECEIPT, MONEY, CARD, CHART, PAGE, TREND


# ============================================================
# Fixture — hanya untuk memberi data ke render; bukan hardcode output
# ============================================================
FIXTURE_ROWS = [
    {"master_id": 1, "tanggal": "14-10-2026",
     "nama_agen": "PUSPITEX", "nama_customer": "TOKO PUSPITEX",
     "kristal": "100", "serut": "0", "harga": "8000", "jumlah": "800000",
     "debit": "40000", "kredit": "40000", "saldo": "0",
     "batch_id": "BATCH-PUSPITEX-1", "batch_seq": 1},
    {"master_id": 2, "tanggal": "15-10-2026",
     "nama_agen": "CITRA", "nama_customer": "TOKO MAKMUR",
     "kristal": "80", "serut": "20", "harga": "10000", "jumlah": "1000000",
     "debit": "50000", "kredit": "0", "saldo": "50000",
     "batch_id": "BATCH-CITRA-1", "batch_seq": 1},
    {"master_id": 3, "tanggal": "16-10-2026",
     "nama_agen": "KAMAL", "nama_customer": "TOKO JAYA",
     "kristal": "150", "serut": "50", "harga": "10000", "jumlah": "2000000",
     "debit": "100000", "kredit": "75000", "saldo": "25000",
     "batch_id": "BATCH-KAMAL-1", "batch_seq": 1},
]


class _FakeRow(dict):
    @property
    def _mapping(self):
        return self


class _FakeResult:
    def __init__(self, rows):
        self._rows = rows
    def fetchall(self):
        return [_FakeRow(r) for r in self._rows]


class _FakeConn:
    def __init__(self, rows):
        self._rows = rows
    def __enter__(self):
        return self
    def __exit__(self, *a):
        return False
    def execute(self, sql):
        return _FakeResult(self._rows)


class _FakeEngine:
    def __init__(self, rows):
        self._rows = rows
    def connect(self):
        return _FakeConn(self._rows)


# ============================================================
# Parser file referensi
# ============================================================
def parse_reference(path: Path) -> dict[int, list[str]]:
    """Kembalikan {scenario_id: [baris expected (indent TAB di-strip)]}.

    Aturan:
      * `# N. ...`      → mulai skenario baru.
      * baris diawali TAB → bagian output skenario.
      * baris kosong setelah blok TAB → tetap dipertahankan.
    """
    scenarios: dict[int, list[str]] = {}
    current: int | None = None
    buf: list[str] = []
    in_block = False

    for raw in path.read_text(encoding="utf-8").splitlines():
        m = re.match(r"^#\s*(\d+)\.", raw)
        if m:
            if current is not None and buf:
                scenarios[current] = buf
            current = int(m.group(1))
            buf, in_block = [], False
            continue

        if raw.startswith("\t"):
            in_block = True
            buf.append(raw[1:])
        elif in_block and raw == "":
            buf.append("")
        elif in_block and not raw.startswith("\t"):
            if current is not None and buf:
                scenarios[current] = buf
            buf, in_block = [], False

    if current is not None and buf:
        scenarios[current] = buf
    return scenarios


# ============================================================
# Normalizer — nilai spesifik → placeholder struktural
# ============================================================
_EMOJI_TO_KIND = {
    "📎": "block", "👤": "field", "🆔": "field", "📦": "field",
    "💎": "field", "💵": "field", "🧾": "field", "💰": "field",
    "💳": "field", "📊": "field", "📄": "footer", "📅": "header",
    "🔎": "filter",
}


def normalize(text: str) -> list[str]:
    out: list[str] = []
    for raw in text.split("\n"):
        line = raw.rstrip()

        if line == SEPARATOR_LIGHT:
            out.append("<SEP>")
            continue

        # Block header `📎 *NAME*`
        if line.startswith(f"{CLIP} *"):
            out.append(f"{CLIP} *<NAME>*")
            continue

        # Header utama
        if line.startswith(f"{MONEY} *LAPORAN KOMISI*"):
            out.append(f"{MONEY} *LAPORAN KOMISI*")
            continue

        # Header periode: pertahankan bentuk label (Semua / Hari Ini / dst)
        if line.startswith(f"{CAL} "):
            lbl = line[len(CAL) + 1:]
            if lbl == "Semua":
                out.append(f"{CAL} Semua")
            elif lbl.startswith("Hari Ini"):
                out.append(f"{CAL} Hari Ini (<DATE>)")
            elif re.fullmatch(r"\d{2}-\d{2}-\d{4}", lbl):
                out.append(f"{CAL} <DATE>")
            elif lbl.startswith("Tanggal "):
                out.append(f"{CAL} Tanggal <RANGE>")
            else:
                out.append(f"{CAL} <LABEL>")
            continue

        # Filter line: `🔎 A | B | C`
        if line.startswith("🔎 "):
            parts = line[2:].split(" | ")
            norm_parts = []
            for p in parts:
                if ": " in p:
                    head, _, _ = p.partition(": ")
                    norm_parts.append(f"{head}: <VAL>")
                else:
                    norm_parts.append(p)
            out.append("🔎 " + " | ".join(norm_parts))
            continue

        # Empty state
        if line.startswith("📭 "):
            out.append("📭 <EMPTY>")
            continue

        # Field lines: `EMOJI Label : value`
        if " : " in line:
            head, _, _ = line.partition(" : ")
            out.append(f"{head} : <VAL>")
            continue

        # Footer
        if line.startswith(f"{CHART} Total Saldo: "):
            out.append(f"{CHART} Total Saldo: <VAL>")
            continue
        if line.startswith(f"{PAGE} Halaman "):
            m = re.match(
                rf"^{re.escape(PAGE)} Halaman (\d+) · (\d+) dari (\d+) agen$",
                line,
            )
            if m:
                out.append(
                    f"{PAGE} Halaman <P> · <N> dari <T> agen")
            else:
                out.append(line)
            continue

        # Baris kosong dan baris lain dipertahankan
        out.append(line)
    return out


# ============================================================
# Runner
# ============================================================
def _check_constants() -> bool:
    """Verifikasi konstanta UI cocok dengan yang muncul di referensi."""
    expected = {
        "SEPARATOR_LIGHT": (SEPARATOR_LIGHT, "──────────"),
        "CLIP": (CLIP, "📎"),
        "USER": (USER, "👤"),
        "CAL": (CAL, "📅"),
        "ID": (ID, "🆔"),
        "BOX": (BOX, "📦"),
        "CRYSTAL": (CRYSTAL, "💎"),
        "BANKNOTE": (BANKNOTE, "💵"),
        "RECEIPT": (RECEIPT, "🧾"),
        "MONEY": (MONEY, "💰"),
        "CARD": (CARD, "💳"),
        "CHART": (CHART, "📊"),
        "PAGE": (PAGE, "📄"),
        "TREND": (TREND, "📈"),
    }
    ok = True
    print("─── Konstanta UI vs referensi ───")
    for name, (actual, expect) in expected.items():
        match = actual == expect
        ok = ok and match
        print(f"{'✅' if match else '❌'} {name:<16} = {actual!r}"
              f" (expect {expect!r})")
    return ok


def _run_one(name: str, actual_msg: str, ref_lines: list[str]) -> bool:
    a = normalize(actual_msg)
    e = normalize("\n".join(ref_lines))
    # Buang baris kosong trailing/leading agar perbandingan stabil
    while a and not a[-1]:
        a.pop()
    while e and not e[-1]:
        e.pop()
    ok = a == e
    print(f"{'✅' if ok else '❌'} {name}")
    if not ok:
        for i, (x, y) in enumerate(zip(a, e)):
            if x != y:
                print(f"   baris {i+1}:")
                print(f"     aktual  : {x!r}")
                print(f"     expected: {y!r}")
                break
        if len(a) != len(e):
            print(f"   panjang: aktual={len(a)} expected={len(e)}")
    return ok


def main() -> int:
    ref_path = ROOT / "/home/nitesane98/Documents/Sistadim-ERP/Master Data/format Respon UI08_laporan_komisi.txt"
    if not ref_path.exists():
        ref_path = Path("/home/nitesane98/Documents/Sistadim-ERP/Master Data/format Respon UI08_laporan_komisi.txt")
    if not ref_path.exists():
        print(f"❌ Referensi tidak ditemukan: {ref_path}")
        print("   Sediakan file 08_laporan_komisi.txt di repo root.")
        return 2

    scenarios = parse_reference(ref_path)
    print(f"📄 Dimuat {len(scenarios)} skenario dari {ref_path.name}\n")

    report = KomisiReport(engine=_FakeEngine(FIXTURE_ROWS))
    fails = 0
    checks = [
        (1, "default", lambda: report.generate()),
        (2, "agen=KAMAL",
         lambda: report.generate("KAMAL", "name")),
        (3, "sub_agent=KAMAL",
         lambda: report.generate(filters={"sub_agent": "KAMAL"})),
        (4, "unpaid_list",
         lambda: report.unpaid_list()),
        (5, "status=lunas",
         lambda: report.generate(filters={"status": "lunas"})),
        (6, "status=semua",
         lambda: report.generate(filters={"status": "semua"})),
        (7, "min_saldo=50000",
         lambda: report.generate(filters={"min_saldo": 50000})),
        (8, "max_saldo=30000",
         lambda: report.generate(filters={"max_saldo": 30000})),
        (9, "range 20000..60000",
         lambda: report.generate(
             filters={"min_saldo": 20000, "max_saldo": 60000})),
        (13, "sort saldo desc",
         lambda: report.generate(
             filters={"sort_by": "saldo", "sort_dir": "desc"})),
        (14, "paginate p2s1",
         lambda: report.generate(filters={"page": 2, "size": 1})),
        (15, "search q=KAMAL",
         lambda: report.generate(filters={"q": "KAMAL"})),
        (16, "no match",
         lambda: report.generate("ZZZNOTEXIST", "name")),
    ]

    print("─── Konstanta UI ───")
    if not _check_constants():
        fails += 1
    print()

    print("─── Skenario struktural ───")
    for sid, label, fn in checks:
        if sid not in scenarios:
            print(f"⚠️  skenario {sid} ({label}) tidak ada di referensi")
            continue
        result = fn()
        if not _run_one(f"[{sid:>2}] {label}", result["message"],
                        scenarios[sid]):
            fails += 1

    print("\n" + "=" * 60)
    if fails:
        print(f"❌ {fails} pemeriksaan gagal")
        return 1
    print("✅ SEMUA PEMERIKSAAN LULUS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
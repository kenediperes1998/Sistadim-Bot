# /home/nitesane98/Documents/Sistadim-ERP/scripts/db/audit_spreadsheet_vs_pg.py
"""Audit lengkap: bandingkan isi Spreadsheet A/B/C dengan PostgreSQL.

Penggunaan:
    python -m scripts.db.audit_spreadsheet_vs_pg
    python -m scripts.db.audit_spreadsheet_vs_pg --source A
    python -m scripts.db.audit_spreadsheet_vs_pg --source B --verbose
    python -m scripts.db.audit_spreadsheet_vs_pg --source all -v

Cakupan pemeriksaan:
- Source A (schema security.*):
    * Header setiap tab dB_* dibandingkan dengan A_SCHEMA (kolom hilang /
      kolom ekstra dilaporkan terpisah).
    * Jumlah baris EFEKTIF per sheet dihitung dengan semantik yang SAMA
      seperti UpsertEngine.pull_sheet():
          - baris dengan kolom logical_key kosong → di-skip;
          - baris dengan tuple logical_key duplikat → hanya 1 yang di-upsert.
      Hasil hitung dibandingkan dengan count(*) tabel security.<tabel>.
      Detail "skip_kosong=N" dan "skip_duplikat=M" ditampilkan bila ada.
- Source B (schema transaksi.*):
    * Setiap tab agen di Spreadsheet B dijalankan melalui transform
      spreadsheet_b (stateful per sub_agen), lalu jumlah baris hasil
      transform dijumlahkan lintas agen per tabel target:
      penjualan, piutang, invoice, pembayaran, pendapatan, komisi.
    * Hasil transform dibandingkan dengan count(*) tabel transaksi.*.
    * Cross-check konsistensi antar tabel (penjualan = pendapatan = komisi).
- Source C (schema operasional.*):
    * Setiap tab shift '<DD> S#' dijalankan melalui transform
      spreadsheet_c dengan judul spreadsheet (sumber bulan & tahun),
      lalu jumlah baris per tabel target: produksi, cctv, pengiriman,
      riject.
    * Hasil transform dibandingkan dengan count(*) operasional.*.
    * Tab yang tidak mengikuti pola '<DD> S#' dilaporkan (di-skip).

Exit code:
    0  → semua pemeriksaan OK (tidak ada status BEDA).
    1  → minimal satu pemeriksaan berstatus BEDA.
    2  → error fatal (kredensial hilang, dsb.).
"""
from __future__ import annotations

import argparse
import logging
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from dotenv import load_dotenv

_ROOT = Path(__file__).resolve().parents[2]
load_dotenv(_ROOT / ".env")

from sqlalchemy import text

from src.config.database_schema import A_SCHEMA
from src.sync.config import SOURCE_TO_ID, validate_credentials
from src.sync.mapping import MAPPINGS, B_TARGETS, C_TARGETS
from src.sync.sheets_client import SheetsClient
from src.sync.transforms import spreadsheet_b as tx_b
from src.sync.transforms import spreadsheet_c as tx_c
from src.sync.upsert_engine import _split_b_rows


log = logging.getLogger("audit_sheets_pg")


# Timestamp tetap untuk transform B (nilai tidak memengaruhi jumlah baris;
# hanya mengisi kolom create_at/update_at pada baris hasil transform).
_TRANSFORM_AUDIT_NOW = "1970-01-01T00:00:00+00:00"


# ============================================================
# Struktur hasil audit
# ============================================================
@dataclass(frozen=True)
class AuditRow:
    """Satu baris hasil audit (satu pemeriksaan).

    Fields:
        source   : "A" | "B" | "C"
        scope    : label pemeriksaan (nama sheet / tabel target / judul)
        expected : nilai dari sisi Sheets (hasil transform / hitung efektif)
        actual   : nilai dari sisi PostgreSQL (count(*))
        status   : "OK" | "BEDA" | "INFO" | "SKIP" | "ERROR"
        detail   : catatan tambahan opsional
    """
    source: str
    scope: str
    expected: Any
    actual: Any
    status: str
    detail: str = ""


# ============================================================
# Helper PostgreSQL
# ============================================================
def _pg_count(schema: str, table: str) -> int:
    """Hitung jumlah baris di schema.table PostgreSQL.

    [FIX P1-32] Identifier schema/table divalidasi dengan whitelist regex
    sebelum di-quote. SQLAlchemy tidak mendukung bind param untuk
    identifier, sehingga kombinasi whitelist + quote adalah praktik
    yang benar.
    """
    import re as _re

    from sqlalchemy import text

    from src.database.connection import pg_engine

    if not _re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", str(schema)):
        raise ValueError(f"Schema identifier tidak valid: {schema!r}")
    if not _re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", str(table)):
        raise ValueError(f"Table identifier tidak valid: {table!r}")

    with pg_engine.connect() as conn:
        return int(
            conn.execute(
                text(f'SELECT count(*) FROM "{schema}"."{table}"')
            ).scalar_one()
        )


# ============================================================
# Helper Source A — hitung baris EFEKTIF
# ============================================================
def _count_expected_a_rows(
    values: list[list[Any]],
    header: list[str],
    logical_key: tuple[str, ...],
) -> tuple[int, int, int]:
    """Hitung baris yang BENAR-BENAR akan masuk PG untuk source A.

    Mengikuti semantik UpsertEngine.pull_sheet():
      - Baris dengan kolom logical_key kosong di-skip.
      - Baris dengan tuple logical_key duplikat → hanya 1 yang di-upsert.

    Return (expected_pg_rows, empty_rows, duplicate_rows).
    """
    if len(values) < 2:
        return 0, 0, 0

    # Bangun indeks kolom logical_key (case-insensitive)
    header_upper = {str(h).strip().upper(): i for i, h in enumerate(header)}
    idx: list[int] = []
    for k in logical_key:
        pos = header_upper.get(str(k).strip().upper())
        if pos is None:
            # Salah satu kolom logical_key tidak ada di header → anggap 0
            return 0, 0, 0
        idx.append(pos)

    seen: set[tuple[str, ...]] = set()
    empty = 0
    dup = 0

    for raw in values[1:]:
        vals = tuple(
            str(raw[i]).strip()
            if i < len(raw) and raw[i] is not None
            else ""
            for i in idx
        )
        if any(v == "" for v in vals):
            empty += 1
            continue
        if vals in seen:
            dup += 1
        else:
            seen.add(vals)

    return len(seen), empty, dup


# ============================================================
# SOURCE A — 1 sheet = 1 tabel (schema security.*)
# ============================================================
def audit_a(
    client: SheetsClient | None,
    *,
    verbose: bool = False,
) -> list[AuditRow]:
    """Audit source A: header & jumlah baris efektif per sheet dB_*."""
    if client is None:
        return [AuditRow("A", "(client)", "-", "-", "SKIP",
                         "SOURCE_TO_ID['A'] kosong")]

    out: list[AuditRow] = []

    for m in MAPPINGS:
        if m.source != "A":
            continue

        # ----------------------------------------------------------
        # Baca seluruh isi tab
        # ----------------------------------------------------------
        try:
            values = client.read_tab(m.sheet)
        except Exception as exc:  # noqa: BLE001
            out.append(AuditRow(
                "A", m.sheet, "-", "-", "ERROR", str(exc),
            ))
            continue

        expected_cols = list(A_SCHEMA.get(m.sheet, []))

        # ----------------------------------------------------------
        # 0) Sheet kosong / tidak ada → SKIP
        # ----------------------------------------------------------
        if not values:
            out.append(AuditRow(
                "A",
                f"{m.sheet} [header]",
                f"{len(expected_cols)} kolom",
                "0 kolom",
                "SKIP",
                "sheet kosong / tidak ada",
            ))
            continue

        # ----------------------------------------------------------
        # 1) Cek header vs A_SCHEMA
        # ----------------------------------------------------------
        sheet_header = [str(c).strip() for c in values[0]]
        missing = [c for c in expected_cols if c not in sheet_header]
        extra = [c for c in sheet_header if c not in expected_cols]

        if missing or extra:
            detail_parts: list[str] = []
            if missing:
                detail_parts.append(f"missing=[{','.join(missing)}]")
            if extra:
                detail_parts.append(f"extra=[{','.join(extra)}]")
            out.append(AuditRow(
                "A",
                f"{m.sheet} [header]",
                f"{len(expected_cols)} kolom",
                f"{len(sheet_header)} kolom",
                "BEDA",
                " | ".join(detail_parts),
            ))
        else:
            out.append(AuditRow(
                "A",
                f"{m.sheet} [header]",
                f"{len(expected_cols)} kolom",
                f"{len(sheet_header)} kolom",
                "OK",
            ))

        # ----------------------------------------------------------
        # 2) Bandingkan baris EFEKTIF (sesuai semantik UpsertEngine)
        # ----------------------------------------------------------
        expected_rows, empty_rows, dup_rows = _count_expected_a_rows(
            values, sheet_header, m.logical_key,
        )
        pg_rows = _pg_count(m.schema, m.table)

        status = "OK" if expected_rows == pg_rows else "BEDA"
        detail_parts: list[str] = []
        if empty_rows:
            detail_parts.append(f"skip_kosong={empty_rows}")
        if dup_rows:
            detail_parts.append(f"skip_duplikat={dup_rows}")
        detail = ", ".join(detail_parts) if detail_parts else ""

        out.append(AuditRow(
            "A",
            f"{m.sheet} → {m.schema}.{m.table}",
            expected_rows,
            pg_rows,
            status,
            detail,
        ))

        if verbose:
            log.info(
                "A/%s: expected=%d (skip_kosong=%d, skip_dup=%d) "
                "pg=%d status=%s",
                m.sheet, expected_rows, empty_rows, dup_rows,
                pg_rows, status,
            )

    return out


# ============================================================
# SOURCE B — N sheet agen → 6 tabel transaksi
# ============================================================
def audit_b(
    client: SheetsClient | None,
    *,
    verbose: bool = False,
) -> list[AuditRow]:
    """Audit source B: jalankan transform per agen, bandingkan per tabel."""
    if client is None:
        return [AuditRow("B", "(client)", "-", "-", "SKIP",
                         "SOURCE_TO_ID['B'] kosong")]

    try:
        sheets = client.list_tabs()
    except Exception as exc:  # noqa: BLE001
        return [AuditRow("B", "(list_tabs)", "-", "-", "ERROR", str(exc))]

    # Akumulasi lintas agen:
    #   expected_per_table[table] = jumlah baris hasil transform
    expected_per_table: dict[str, int] = {name: 0 for name in B_TARGETS}
    per_agen_breakdown: list[tuple[str, int, dict[str, int]]] = []

    for agen in sheets:
        try:
            values = client.read_tab(agen)
        except Exception as exc:  # noqa: BLE001
            log.warning("B/READ %s gagal: %s", agen, exc)
            continue

        if len(values) < 2:
            per_agen_breakdown.append((agen, 0, {}))
            continue

        # Split header A–S + rows + catatan luar A–S
        header, rows, extra_catatan = _split_b_rows(values)

        rows_by_table, anomalies = tx_b.transform_sheet(
            header,
            rows,
            agen_name=agen,
            audit_now=_TRANSFORM_AUDIT_NOW,
            extra_catatan=extra_catatan,
        )

        counts = {t: len(r) for t, r in rows_by_table.items()}
        for t, n in counts.items():
            expected_per_table[t] = expected_per_table.get(t, 0) + n
        per_agen_breakdown.append((agen, len(rows), counts))

        for a in anomalies:
            log.info("B/ANOMALI: %s", a)
        if verbose:
            log.info(
                "B/%s: source_rows=%d expected=%s",
                agen, len(rows), counts,
            )

    # ----------------------------------------------------------
    # Bandingkan per tabel target: expected vs actual
    # ----------------------------------------------------------
    out: list[AuditRow] = []
    for name, info in B_TARGETS.items():
        schema = info["schema"]
        table = info["table"]
        exp_rows = expected_per_table.get(name, 0)
        pg_rows = _pg_count(schema, table)
        status = "OK" if exp_rows == pg_rows else "BEDA"
        out.append(AuditRow(
            "B",
            f"<agen> → {schema}.{table}",
            exp_rows,
            pg_rows,
            status,
        ))

    # ----------------------------------------------------------
    # Cross-check konsistensi antar tabel (sanity check transform)
    # ----------------------------------------------------------
    pj = expected_per_table.get("penjualan", 0)
    pd = expected_per_table.get("pendapatan", 0)
    km = expected_per_table.get("komisi", 0)
    if not (pj == pd == km):
        out.append(AuditRow(
            "B",
            "(sanity) penjualan = pendapatan = komisi",
            f"{pj}={pd}={km}",
            "(lihat kolom ACTUAL)",
            "BEDA",
            "transform B tidak konsisten antar tabel",
        ))
    else:
        out.append(AuditRow(
            "B",
            "(sanity) penjualan = pendapatan = komisi",
            pj, pd, "OK",
            f"komisi={km}",
        ))

    # ----------------------------------------------------------
    # Ringkasan cakupan agen
    # ----------------------------------------------------------
    total_source_rows = sum(r for _, r, _ in per_agen_breakdown)
    out.append(AuditRow(
        "B",
        "(ringkasan) agen diperiksa",
        len(per_agen_breakdown),
        len(sheets),
        "INFO",
        f"source_rows_total={total_source_rows}",
    ))

    # ----------------------------------------------------------
    # Rincian per agen (verbose)
    # ----------------------------------------------------------
    if verbose:
        for agen, src_rows, counts in per_agen_breakdown:
            breakdown = ", ".join(
                f"{k}={v}" for k, v in counts.items()
            ) or "-"
            out.append(AuditRow(
                "B",
                f"  ├─ {agen}",
                src_rows,
                breakdown,
                "INFO",
            ))

    return out


# ============================================================
# SOURCE C — N sheet shift "<DD> S#" → 4 tabel operasional
# ============================================================
def audit_c(
    client: SheetsClient | None,
    *,
    verbose: bool = False,
) -> list[AuditRow]:
    """Audit source C: jalankan transform per shift, bandingkan per tabel."""
    if client is None:
        return [AuditRow("C", "(client)", "-", "-", "SKIP",
                         "SOURCE_TO_ID['C'] kosong")]

    try:
        sheets = client.list_tabs()
    except Exception as exc:  # noqa: BLE001
        return [AuditRow("C", "(list_tabs)", "-", "-", "ERROR", str(exc))]

    # Pisahkan tab shift valid vs tab lain (master, sheet2, dll.)
    valid_shifts: list[str] = []
    invalid_shifts: list[str] = []
    for s in sheets:
        try:
            day, shift_label = tx_c.parse_sheet_day_shift(s)
        except Exception:  # noqa: BLE001
            day, shift_label = None, None
        if day is not None and shift_label is not None:
            valid_shifts.append(s)
        else:
            invalid_shifts.append(s)

    # Judul spreadsheet: sumber bulan & tahun untuk transform C
    try:
        spreadsheet_title: str | None = client.title()
    except Exception as exc:  # noqa: BLE001
        log.warning("C: gagal ambil judul spreadsheet: %s", exc)
        spreadsheet_title = None

    expected_per_table: dict[str, int] = {name: 0 for name in C_TARGETS}
    per_shift_breakdown: list[tuple[str, dict[str, int]]] = []

    for sheet in valid_shifts:
        try:
            values = client.read_tab(sheet)
        except Exception as exc:  # noqa: BLE001
            log.warning("C/READ %s gagal: %s", sheet, exc)
            continue

        if not values:
            per_shift_breakdown.append((sheet, {}))
            continue

        rows_by_table, anomalies = tx_c.transform_sheet(
            sheet,
            values,
            spreadsheet_title=spreadsheet_title,
        )

        counts = {t: len(r) for t, r in rows_by_table.items()}
        for t, n in counts.items():
            expected_per_table[t] = expected_per_table.get(t, 0) + n
        per_shift_breakdown.append((sheet, counts))

        for a in anomalies:
            log.info("C/ANOMALI: %s", a)
        if verbose:
            log.info("C/%s: expected=%s", sheet, counts)

    # ----------------------------------------------------------
    # Bandingkan per tabel target
    # ----------------------------------------------------------
    out: list[AuditRow] = []
    for name, info in C_TARGETS.items():
        schema = info["schema"]
        table = info["table"]
        exp_rows = expected_per_table.get(name, 0)
        pg_rows = _pg_count(schema, table)
        status = "OK" if exp_rows == pg_rows else "BEDA"
        out.append(AuditRow(
            "C",
            f"<DD S#> → {schema}.{table}",
            exp_rows,
            pg_rows,
            status,
        ))

    # ----------------------------------------------------------
    # Ringkasan cakupan shift
    # ----------------------------------------------------------
    out.append(AuditRow(
        "C",
        "(ringkasan) shift diperiksa",
        len(per_shift_breakdown),
        len(valid_shifts),
        "INFO",
        f"judul={spreadsheet_title!r}" if spreadsheet_title else "judul=-",
    ))

    # Tab yang di-skip (bukan pola shift)
    if invalid_shifts:
        preview = ", ".join(invalid_shifts[:20])
        if len(invalid_shifts) > 20:
            preview += f" ... (+{len(invalid_shifts) - 20})"
        out.append(AuditRow(
            "C",
            "(tab di-skip, bukan pola '<DD> S#')",
            len(invalid_shifts),
            "-",
            "INFO",
            preview,
        ))

    # ----------------------------------------------------------
    # Rincian per shift (verbose)
    # ----------------------------------------------------------
    if verbose:
        for sheet, counts in per_shift_breakdown:
            breakdown = ", ".join(
                f"{k}={v}" for k, v in counts.items()
            ) or "-"
            out.append(AuditRow(
                "C",
                f"  ├─ {sheet}",
                "-",
                breakdown,
                "INFO",
            ))

    return out


# ============================================================
# Printing
# ============================================================
_STATUS_MARK: dict[str, str] = {
    "OK":    "✅ OK",
    "BEDA":  "❌ BEDA",
    "INFO":  "ℹ️  INFO",
    "SKIP":  "⏭️  SKIP",
    "ERROR": "⚠️  ERROR",
}


def _print_section(title: str, rows: list[AuditRow]) -> int:
    """Cetak satu section tabel. Return jumlah baris berstatus BEDA."""
    print()
    print("=" * 78)
    print(title)
    print("=" * 78)

    if not rows:
        print("  (kosong)")
        return 0

    # Hitung lebar kolom agar output rapi (alignment monotonik).
    w_src = max(len("SRC"), max(len(r.source) for r in rows))
    w_scope = max(len("SCOPE"), max(len(r.scope) for r in rows))
    w_exp = max(len("EXPECTED"), max(len(str(r.expected)) for r in rows))
    w_act = max(len("ACTUAL"), max(len(str(r.actual)) for r in rows))

    header = (
        f"{'SRC':<{w_src}} | "
        f"{'SCOPE':<{w_scope}} | "
        f"{'EXPECTED':>{w_exp}} | "
        f"{'ACTUAL':>{w_act}} | "
        f"STATUS"
    )
    print("  " + header)
    print("  " + "-" * len(header))

    beda_count = 0
    for r in rows:
        mark = _STATUS_MARK.get(r.status, r.status)
        if r.status == "BEDA":
            beda_count += 1
        line = (
            f"{r.source:<{w_src}} | "
            f"{r.scope:<{w_scope}} | "
            f"{str(r.expected):>{w_exp}} | "
            f"{str(r.actual):>{w_act}} | "
            f"{mark}"
        )
        if r.detail:
            line += f"  ({r.detail})"
        print("  " + line)

    return beda_count


# ============================================================
# CLI / MAIN
# ============================================================
def _parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Audit lengkap: bandingkan isi Spreadsheet A/B/C "
            "dengan tabel PostgreSQL."
        ),
    )
    parser.add_argument(
        "--source",
        choices=["A", "B", "C", "all"],
        default="all",
        help="Pilih source yang diaudit (default: all).",
    )
    parser.add_argument(
        "--verbose", "-v",
        action="store_true",
        help="Tampilkan rincian per sheet/agen/shift.",
    )
    return parser.parse_args(argv)


def _build_clients(
    sources: list[str],
) -> dict[str, SheetsClient | None]:
    """Bangun SheetsClient per source yang diminta. None bila tidak aktif."""
    clients: dict[str, SheetsClient | None] = {}
    for s in sources:
        sid = SOURCE_TO_ID.get(s, "")
        if not sid:
            log.warning("SOURCE_TO_ID['%s'] kosong; source %s di-skip.", s, s)
            clients[s] = None
            continue
        try:
            clients[s] = SheetsClient(sid)
        except Exception as exc:  # noqa: BLE001
            log.error("Gagal membuat client untuk source %s: %s", s, exc)
            clients[s] = None
    return clients


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv if argv is not None else sys.argv[1:])

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )

    # ----------------------------------------------------------
    # Validasi kredensial (fail-fast)
    # ----------------------------------------------------------
    try:
        validate_credentials()
    except Exception as exc:  # noqa: BLE001
        log.error("Validasi kredensial gagal: %s", exc)
        return 2

    # ----------------------------------------------------------
    # Tentukan source & bangun client
    # ----------------------------------------------------------
    sources = ["A", "B", "C"] if args.source == "all" else [args.source]
    clients = _build_clients(sources)

    print("=" * 78)
    print("  AUDIT SPREADSHEET (A/B/C) vs POSTGRESQL")
    print(f"  Source: {', '.join(sources)} | Verbose: {args.verbose}")
    print("=" * 78)

    total_beda = 0

    if "A" in sources:
        total_beda += _print_section(
            "A — 1 sheet = 1 tabel (schema security.*)",
            audit_a(clients.get("A"), verbose=args.verbose),
        )

    if "B" in sources:
        total_beda += _print_section(
            "B — N sheet agen → 6 tabel transaksi (schema transaksi.*)",
            audit_b(clients.get("B"), verbose=args.verbose),
        )

    if "C" in sources:
        total_beda += _print_section(
            "C — N sheet shift → 4 tabel operasional "
            "(schema operasional.*)",
            audit_c(clients.get("C"), verbose=args.verbose),
        )

    # ----------------------------------------------------------
    # Ringkasan akhir + exit code
    # ----------------------------------------------------------
    print()
    print("=" * 78)
    if total_beda == 0:
        print("  ✅ Semua cek OK — tidak ada selisih antara Sheets dan PostgreSQL.")
        return 0

    print(f"  ❌ Ditemukan {total_beda} pemeriksaan dengan status BEDA.")
    print("     Jalankan `python -m scripts.db.sync_bidirectional --pull-only`")
    print("     lalu ulangi audit untuk menyegarkan mirror PostgreSQL.")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
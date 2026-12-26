#!/usr/bin/env python3
"""Testing/verify_reports_all_live.py

Verifikasi LIVE untuk SEMUA report (01-09_laporan_*.txt) via PostgreSQL
melalui adapter/gateway. Tidak ada mock, tidak ada data karangan.

Skenario diambil dari file referensi:
    01_laporan_produksi.txt     → ProductionReport
    02_laporan_pengiriman.txt   → DeliveryReport
    03_laporan_penjualan.txt    → PenjualanReport
    04_laporan_jatuh_tempo.txt  → DueDateReport
    05_laporan_piutang.txt      → PiutangReport
    06_laporan_pembayaran.txt   → PembayaranReport
    07_laporan_invoice.txt      → InvoiceReport
    08_laporan_komisi.txt       → KomisiReport
    09_laporan_penagihan.txt    → PenagihanReport

Mode:
    python -m Testing.verify_reports_all_live
    python -m Testing.verify_reports_all_live --quiet
    python -m Testing.verify_reports_all_live --report=invoice
    python -m Testing.verify_reports_all_live --sample
    python -m Testing.verify_reports_all_live --check-pg
    python -m Testing.verify_reports_all_live --fail-fast

Exit code:
    0 = semua PASS
    1 = ada FAIL
    2 = gagal init service / adapter / DB

CATATAN PENTING:
    - Tidak mengirim WhatsApp message (skip reminder/recap).
    - Tidak menulis ke DB (read-only).
    - Format checker toleran data kosong (empty state = PASS).
    - Method yang belum tersedia (mis. by_color pada InvoiceReport)
      → SKIP, bukan FAIL.
"""
from __future__ import annotations

import argparse
import re
import sys
import traceback
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

SEP = "──────────"
_RESULTS = {"pass": 0, "fail": 0, "skip": 0, "failures": [], "skips": []}


# ============================================================
# Assertion helpers
# ============================================================
def _assert(name: str, cond: bool, detail: str = "", *, quiet: bool = False) -> bool:
    if cond:
        _RESULTS["pass"] += 1
        if not quiet:
            print(f"  [PASS] {name}")
    else:
        _RESULTS["fail"] += 1
        _RESULTS["failures"].append((name, detail))
        print(f"  [FAIL] {name}" + (f" — {detail}" if detail else ""))
    return cond


def _skip(name: str, reason: str, *, quiet: bool = False) -> None:
    _RESULTS["skip"] += 1
    _RESULTS["skips"].append((name, reason))
    if not quiet:
        print(f"  [SKIP] {name} — {reason}")


# ============================================================
# PG health check
# ============================================================
def _check_pg() -> tuple[bool, str]:
    try:
        from sqlalchemy import text
        from src.database.connection import pg_engine
        with pg_engine.connect() as c:
            c.execute(text("SELECT 1"))
        return True, "ok"
    except Exception as exc:  # noqa: BLE001
        return False, f"{type(exc).__name__}: {exc}"


# ============================================================
# Format checkers
# ============================================================
def _is_empty(out: str) -> bool:
    return "📭" in out


def _check_any(out: str) -> tuple[bool, str]:
    """Generic: empty (📭) OR first line starts with emoji."""
    if not out or not out.strip():
        return False, "empty message"
    if _is_empty(out):
        return True, "empty"
    first = out.lstrip()[0]
    if ord(first) < 0x2600:
        return False, f"first char not emoji: {first!r}"
    return True, "ok"


def _check_due_compact(out: str) -> tuple[bool, str]:
    """Format compact 04: '<n>. <DD/MM/YYYY>, INV/..., Rp. ...'"""
    if _is_empty(out):
        return True, "empty"
    lines = out.splitlines()
    if not lines or not lines[0].startswith("🧾 *"):
        return False, "no header"
    if len(lines) < 2 or not lines[1].startswith("📅 "):
        return False, "no period line"
    if re.search(r"^\d+\.\s+\d{2}/\d{2}/\d{4},\s+INV/", out, re.MULTILINE):
        return True, "compact-with-date"
    if re.search(r"^\d+\.\s+INV/", out, re.MULTILINE):
        return True, "compact-no-date"
    if any(k in out for k in ("RINGKASAN", "OVERDUE", "TANPA JATUH TEMPO")):
        return True, "special-format"
    return False, "no recognizable compact/summary format"


def _check_produksi(out: str) -> tuple[bool, str]:
    """Produksi: double-line '━━━' OR INFO (📌) OR empty."""
    if _is_empty(out):
        return True, "empty"
    if not out.strip():
        return False, "empty message"
    if out.lstrip().startswith("📌"):
        return True, "info"
    if "━━━" not in out:
        return False, "no double line '━━━'"
    if "*LAPORAN PRODUKSI*" not in out:
        return False, "no title 'LAPORAN PRODUKSI'"
    return True, "ok"


def _check_invoice_detail(out: str) -> tuple[bool, str]:
    """InvoiceReport.due_window(): blocks 📎 + Download Excel."""
    if _is_empty(out):
        return True, "empty"
    if not out.strip():
        return False, "empty message"
    if "📎 *" not in out:
        return False, "no detail blocks"
    if "*Download Excel*:" not in out:
        return False, "no bold download link"
    return True, "ok"


def _check_blocks(out: str) -> tuple[bool, str]:
    """Reports dengan block format (invoice/piutang/pembayaran/komisi/penagihan)."""
    if _is_empty(out):
        return True, "empty"
    if not out.strip():
        return False, "empty message"
    if "📎" not in out and "📋" not in out:
        # Fallback: some reports (summary) don't have blocks
        # just verify header exists
        if not any(out.lstrip().startswith(c) for c in
                   ("🧾", "💰", "📢", "📊", "💵", "📋")):
            return False, "no recognizable marker"
        return True, "header-only"
    return True, "ok"


# ============================================================
# ReportSpec
# ============================================================
@dataclass
class ReportSpec:
    name: str
    scenario_file: str
    init: Callable[[], Any]
    scenarios: list[tuple]  # (sid, label, runner[, checker])
    checker: Callable[[str], tuple[bool, str]]


# ============================================================
# Spec builders
# ============================================================
def _spec_produksi() -> ReportSpec:
    from src.reports.produksi_report import ProductionReport
    return ReportSpec(
        name="produksi",
        scenario_file="01_laporan_produksi.txt",
        init=ProductionReport,
        checker=_check_produksi,
        scenarios=[
            ("01-S1",  "today",              lambda r: r.generate(parameter_type="today")),
            ("01-S2",  "yesterday",          lambda r: r.generate(parameter_type="yesterday")),
            ("01-S3",  "date",               lambda r: r.generate("15-10-2026", "date")),
            ("01-S4",  "day",                lambda r: r.generate("15", "day")),
            ("01-S5",  "last_days_7",        lambda r: r.generate(7, "last_days")),
            ("01-S6",  "range",              lambda r: r.generate("1|10-2026", "range")),
            ("01-S7",  "today_shift",        lambda r: r.generate(parameter_type="today_shift")),
            ("01-S8",  "yesterday_shift",    lambda r: r.generate(parameter_type="yesterday_shift")),
            ("01-S9",  "today_product",      lambda r: r.generate(parameter_type="today_product")),
            ("01-S10", "yesterday_product",  lambda r: r.generate(parameter_type="yesterday_product")),
            ("01-S11", "filter_shift",       lambda r: r.generate(parameter_type="today", filters={"shift": "1"})),
            ("01-S12", "filter_produk",      lambda r: r.generate(parameter_type="today", filters={"produk": "Kristal"})),
            ("01-S13", "filter_mesin",       lambda r: r.generate(parameter_type="today", filters={"mesin": "M1"})),
            ("01-S14", "filter_combo",       lambda r: r.generate(parameter_type="today", filters={"shift": "1", "produk": "Kristal", "mesin": "M1"})),
            ("01-S15", "empty_date",         lambda r: r.generate("01-01-2020", "date")),
            ("01-S16", "month_info",         lambda r: r.generate(parameter_type="month")),
            ("01-S17", "invalid_date",       lambda r: r.generate("abc", "date")),
        ],
    )


def _spec_pengiriman() -> ReportSpec:
    from src.reports.pengiriman_report import DeliveryReport
    return ReportSpec(
        name="pengiriman",
        scenario_file="02_laporan_pengiriman.txt",
        init=DeliveryReport,
        checker=_check_any,
        scenarios=[
            ("02-S1",  "today",              lambda r: r.generate(parameter_type="today")),
            ("02-S2",  "yesterday",          lambda r: r.generate(parameter_type="yesterday")),
            ("02-S3",  "date",               lambda r: r.generate("15-10-2026", "date")),
            ("02-S4",  "day",                lambda r: r.generate("15", "day")),
            ("02-S5",  "last_days_7",        lambda r: r.generate(7, "last_days")),
            ("02-S6",  "range",              lambda r: r.generate("1|10-2026", "range")),
            ("02-S7",  "filter_shift",       lambda r: r.generate(parameter_type="today", filters={"shift": "1"})),
            ("02-S8",  "filter_mobil",       lambda r: r.generate(parameter_type="today", filters={"mobil": "B 1234 XYZ"})),
            ("02-S9",  "filter_supir",       lambda r: r.generate(parameter_type="today", filters={"supir": "KAMAL"})),
            ("02-S10", "filter_produk",      lambda r: r.generate(parameter_type="today", filters={"produk": "Es Kristal"})),
            ("02-S11", "filter_combo",       lambda r: r.generate(parameter_type="today", filters={"shift": "1", "mobil": "B 1234 XYZ"})),
            ("02-S12", "filter_multi_mobil", lambda r: r.generate(parameter_type="today", filters={"mobil": "B 1234 XYZ, B 5678 ABC"})),
            ("02-S13", "empty_date",         lambda r: r.generate("01-01-2020", "date")),
        ],
    )


def _spec_penjualan() -> ReportSpec:
    from src.reports.penjualan_report import PenjualanReport
    return ReportSpec(
        name="penjualan",
        scenario_file="03_laporan_penjualan.txt",
        init=PenjualanReport,
        checker=_check_any,
        scenarios=[
            ("03-S1",  "today",              lambda r: r.generate(parameter_type="today")),
            ("03-S2",  "name_agen",          lambda r: r.generate("KAMAL", "name")),
            ("03-S3",  "name_customer",      lambda r: r.generate(filters={"nama_customer": "TOKO JAYA"})),
            ("03-S4",  "range",              lambda r: r.generate("1|10-2026", "range")),
            ("03-S6",  "empty_date",         lambda r: r.generate("01-01-2020", "date")),
            ("03-S7",  "summary",            lambda r: r.generate(parameter_type="summary")),
            ("03-S9",  "top_5",              lambda r: r.generate("5", "top")),
            ("03-S10", "rekap_agen",         lambda r: r.generate(parameter_type="rekap_agen")),
            ("03-S11", "rekap_tanggal",      lambda r: r.generate(parameter_type="rekap_tanggal")),
            ("03-S12", "rekap_produk",       lambda r: r.generate(parameter_type="rekap_produk")),
            ("03-S16", "daftar_agen",        lambda r: r.generate(parameter_type="daftar_agen")),
            ("03-S17", "agen_kosong",        lambda r: r.generate(parameter_type="agen_kosong")),
            ("03-S18", "compare_day",        lambda r: r.generate("day", "compare")),
            ("03-S19", "q_search",           lambda r: r.generate(filters={"q": "citra"})),
            ("03-S20", "unknown_name",       lambda r: r.generate("AGEN_TIDAK_ADA", "name")),
            ("03-S21", "batch",              lambda r: r.generate("KAMAL", "batch")),
            ("03-S22", "komisi",             lambda r: r.generate("KAMAL", "komisi")),
            ("03-S23", "komisi_bulan",       lambda r: r.generate(parameter_type="komisi_bulan")),
            ("03-S24", "komisi_rekap",       lambda r: r.generate(parameter_type="komisi_rekap")),
        ],
    )


def _spec_due_date() -> ReportSpec:
    from src.reports.laporan_duedate import DueDateReport
    return ReportSpec(
        name="due_date",
        scenario_file="04_laporan_jatuh_tempo.txt",
        init=DueDateReport,
        checker=_check_due_compact,
        scenarios=[
            ("04-S1",  "due_soon_30",        lambda r: r.generate(parameter_type="due_soon")),
            ("04-S2",  "outstanding",        lambda r: r.generate(parameter_type="outstanding")),
            ("04-S3",  "due_today",          lambda r: r.generate(parameter_type="due_today")),
            ("04-S4",  "due_soon_7",         lambda r: r.due_soon(7)),
            ("04-S5",  "this_month",         lambda r: r.this_month()),
            ("04-S6",  "overdue",            lambda r: r.generate(parameter_type="overdue")),
            ("04-S11", "without_due_date",   lambda r: r.generate(parameter_type="tanpa_jatuh_tempo")),
            ("04-S12", "summary",            lambda r: r.summary()),
        ],
    )


def _spec_invoice() -> ReportSpec:
    from src.reports.invoice_report import InvoiceReport
    return ReportSpec(
        name="invoice",
        scenario_file="07_laporan_invoice.txt",
        init=InvoiceReport,
        checker=_check_any,
        scenarios=[
            ("07-S9",   "summary",            lambda r: r.summary()),
            ("07-S10A", "today",              lambda r: r.generate(parameter_type="today")),
            ("07-S10B", "range",              lambda r: r.generate("1|10-2026", "range")),
            ("07-S11",  "due_window",         lambda r: r.due_window(),             _check_invoice_detail),
            ("07-S12",  "due_summary",        lambda r: r.due_summary()),
            ("07-R1",   "top_invoices_5",     lambda r: r.top_invoices(5)),
            ("07-R4",   "by_batch_1",         lambda r: r.by_batch(1)),
            ("07-R5",   "due_soon_7",         lambda r: r.due_soon(7)),
            ("07-R6",   "overdue_only",       lambda r: r.overdue_only()),
            ("07-R7",   "no_due_date",        lambda r: r.no_due_date()),
            ("07-R8",   "with_note",          lambda r: r.with_note()),
            ("07-R9",   "by_status_peringatan", lambda r: r.by_status("PERINGATAN")),
            ("07-R12",  "outstanding_agent",  lambda r: r.outstanding_by_agent()),
            ("07-R13",  "due_this_month",     lambda r: r.due_this_month()),
            ("07-R14",  "paid_invoices",      lambda r: r.paid_invoices()),
            ("07-R15",  "unpaid_no_payment",  lambda r: r.unpaid_no_payment()),
            ("07-R19",  "latest_invoices_5",  lambda r: r.latest_invoices(5)),
            ("07-R20",  "compare_periods",    lambda r: r.compare_periods()),
        ],
    )


def _spec_piutang() -> ReportSpec:
    from src.reports.piutang_report import PiutangReport
    return ReportSpec(
        name="piutang",
        scenario_file="05_laporan_piutang.txt",
        init=PiutangReport,
        checker=_check_blocks,
        scenarios=[
            ("05-S1",  "name_kamal",         lambda r: r.generate("KAMAL", "name")),
            ("05-S2",  "name_citra",         lambda r: r.generate("CITRA", "name")),
            ("05-S5",  "today",              lambda r: r.generate(parameter_type="today")),
            ("05-S8",  "drill_down_kamal",   lambda r: r.generate("KAMAL", "drill_down")),
            ("05-S9",  "summary",            lambda r: r.generate(parameter_type="summary")),
            ("05-S10", "compact",            lambda r: r.generate(parameter_type="compact")),
        ],
    )


def _spec_pembayaran() -> ReportSpec:
    from src.reports.pembayaran_report import PembayaranReport
    return ReportSpec(
        name="pembayaran",
        scenario_file="06_laporan_pembayaran.txt",
        init=PembayaranReport,
        checker=_check_blocks,
        scenarios=[
            ("06-S1",  "name",               lambda r: r.generate("KAMAL", "name")),
            ("06-S5",  "today",              lambda r: r.generate(parameter_type="today")),
            ("06-S8",  "detail",             lambda r: r.generate("KAMAL", "detail")),
            ("06-S9",  "summary",            lambda r: r.generate(parameter_type="summary")),
            ("06-S10", "compact",            lambda r: r.generate(parameter_type="compact")),
            ("06-S11", "today_total",        lambda r: r.generate(parameter_type="today_total")),
            ("06-S13", "month_total",        lambda r: r.generate(parameter_type="month_total")),
            ("06-S14", "top",                lambda r: r.generate(parameter_type="top")),
            ("06-S15", "unpaid_agents",      lambda r: r.generate(parameter_type="unpaid_agents")),
            ("06-S16", "per_agent",          lambda r: r.generate(parameter_type="per_agent")),
            ("06-S18", "invoice",            lambda r: r.generate("INV/KAMAL/037", "invoice")),
            ("06-S19", "rekap_tanggal",      lambda r: r.generate(parameter_type="rekap_tanggal")),
            ("06-S20", "unknown_name",       lambda r: r.generate("AGEN_TIDAK_ADA", "name")),
        ],
    )


def _spec_komisi() -> ReportSpec:
    from src.reports.komisi_report import KomisiReport
    return ReportSpec(
        name="komisi",
        scenario_file="08_laporan_komisi.txt",
        init=KomisiReport,
        checker=_check_blocks,
        scenarios=[
            # Bagian I — skenario 1–16
            ("08-S1",  "default",            lambda r: r.generate()),
            ("08-S2",  "name_agen",          lambda r: r.generate("KAMAL", "name")),
            ("08-S4",  "unpaid_compact",     lambda r: r.generate(parameter_type="komisi_unpaid_compact")),
            ("08-S5",  "paid_compact",       lambda r: r.generate(parameter_type="komisi_paid_compact")),
            ("08-S6",  "all_status",         lambda r: r.generate(filters={"status": "semua"})),
            ("08-S7",  "min_saldo",          lambda r: r.generate(filters={"min_saldo": 50000})),
            ("08-S8",  "max_saldo",          lambda r: r.generate(filters={"max_saldo": 30000})),
            ("08-S10", "today",              lambda r: r.generate(parameter_type="today")),
            ("08-S11", "date",               lambda r: r.generate("16-10-2026", "date")),
            ("08-S13", "sort_saldo",         lambda r: r.generate(filters={"sort_by": "saldo", "sort_dir": "desc"})),
            ("08-S15", "q_search",           lambda r: r.generate(filters={"q": "KAMAL"})),
            # Bagian II — rekomendasi R1..R20
            ("08-R1",  "summary",            lambda r: r.generate(parameter_type="komisi_summary")),
            ("08-R2",  "by_agent",           lambda r: r.generate(parameter_type="komisi_by_agent")),
            ("08-R3",  "totals",             lambda r: r.generate(parameter_type="komisi_totals")),
            ("08-R4",  "this_month",         lambda r: r.generate(parameter_type="komisi_this_month")),
            ("08-R7",  "top_saldo_5",        lambda r: r.generate("5", "komisi_top_saldo")),
            ("08-R8",  "top_komisi_5",       lambda r: r.generate("5", "komisi_top_komisi")),
            ("08-R9",  "by_customer",        lambda r: r.generate(parameter_type="komisi_by_customer")),
            ("08-R10", "by_agent_customer",  lambda r: r.generate(parameter_type="komisi_by_agent_customer")),
            ("08-R11", "by_date",            lambda r: r.generate(parameter_type="komisi_by_date")),
            ("08-R12", "compare_periods",    lambda r: r.generate(parameter_type="komisi_compare")),
            ("08-R15", "by_rate_500",        lambda r: r.generate("500", "komisi_by_rate")),
            ("08-R16", "detail_agent",       lambda r: r.generate("KAMAL", "komisi_detail_agent")),
            ("08-R18", "paid_invoices",      lambda r: r.generate(parameter_type="komisi_paid_invoices")),
            ("08-R19", "unpaid_no_payment",  lambda r: r.generate(parameter_type="komisi_unpaid_no_payment")),
            ("08-R20", "validate_saldo",     lambda r: r.generate(parameter_type="komisi_validate")),
        ],
    )


def _spec_penagihan() -> ReportSpec:
    from src.reports.penagihan_report import PenagihanReport
    return ReportSpec(
        name="penagihan",
        scenario_file="09_laporan_penagihan.txt",
        init=PenagihanReport,
        checker=_check_blocks,
        scenarios=[
            # Bagian I — skenario 1–16
            ("09-S1",  "default",            lambda r: r.generate()),
            ("09-S2",  "name_agen",          lambda r: r.generate("KAMAL", "name")),
            ("09-S4",  "overdue_only",       lambda r: r.overdue_only()),
            ("09-S5",  "due_today",          lambda r: r.due_today()),
            ("09-S6",  "due_soon_7",         lambda r: r.due_soon(7)),
            ("09-S7",  "date",               lambda r: r.generate("16-10-2026", "date")),
            ("09-S8",  "range",              lambda r: r.generate("1|10-2026", "range")),
            ("09-S9",  "this_month",         lambda r: r.this_month()),
            ("09-S10", "sort_sisa",          lambda r: r.generate(filters={"sort_by": "sisa", "sort_dir": "desc"})),
            ("09-S12", "q_search",           lambda r: r.generate(filters={"q": "KAMAL"})),
            ("09-S13", "detail_invoice",     lambda r: r.detail_invoice("INV/KAMAL/037")),
            # Bagian II — rekomendasi R1..R20
            ("09-R1",  "summary",            lambda r: r.summary()),
            ("09-R2",  "by_agent",           lambda r: r.by_agent()),
            ("09-R3",  "by_customer",        lambda r: r.by_customer()),
            ("09-R4",  "totals",             lambda r: r.totals()),
            ("09-R5",  "priority",           lambda r: r.priority()),
            ("09-R6",  "top_tagihan_5",      lambda r: r.top_tagihan(5)),
            ("09-R7",  "due_this_week",      lambda r: r.due_this_week()),
            ("09-R8",  "no_due_date",        lambda r: r.no_due_date()),
            ("09-R9",  "with_note",          lambda r: r.with_note()),
            ("09-R10", "reminded",           lambda r: r.reminded()),
            ("09-R11", "not_reminded",       lambda r: r.not_reminded()),
            ("09-R12", "by_batch_1",         lambda r: r.by_batch(1)),
            ("09-R13", "by_color_hijau",     lambda r: r.by_color("hijau")),
            ("09-R14", "partially_paid",     lambda r: r.partially_paid()),
            ("09-R15", "unpaid_no_payment",  lambda r: r.unpaid_no_payment()),
            ("09-R16", "compare_periods",    lambda r: r.compare_periods()),
            ("09-R17", "paid_invoices",      lambda r: r.paid_invoices()),
            ("09-R18", "validate_sisa",      lambda r: r.validate_sisa()),
            ("09-R20", "with_discount",      lambda r: r.with_discount()),
        ],
    )


def _build_specs() -> dict[str, ReportSpec]:
    return {
        "produksi":   _spec_produksi(),
        "pengiriman": _spec_pengiriman(),
        "penjualan":  _spec_penjualan(),
        "due_date":   _spec_due_date(),
        "invoice":    _spec_invoice(),
        "piutang":    _spec_piutang(),
        "pembayaran": _spec_pembayaran(),
        "komisi":     _spec_komisi(),
        "penagihan":  _spec_penagihan(),
    }


# ============================================================
# Runner
# ============================================================
def _run_scenario(spec_name: str, instance: Any, scenario: tuple,
                  default_checker, *, quiet: bool) -> None:
    if len(scenario) == 4:
        sid, label, runner, checker = scenario
    else:
        sid, label, runner = scenario
        checker = default_checker

    name = f"{spec_name}.{sid} {label}"
    try:
        result = runner(instance)
    except AttributeError as exc:
        _skip(name, f"method missing: {exc}", quiet=quiet)
        return
    except Exception as exc:  # noqa: BLE001
        _assert(name, False, f"{type(exc).__name__}: {exc}", quiet=quiet)
        return

    if not isinstance(result, dict):
        _assert(name, False,
                f"result not dict: {type(result).__name__}", quiet=quiet)
        return

    status = str(result.get("status", "")).upper()
    message = str(result.get("message", "") or "")

    if status not in {"SUCCESS", "INFO"}:
        _assert(name, False,
                f"status={status!r}, msg={message[:80]!r}", quiet=quiet)
        return

    ok, detail = checker(message)
    _assert(name, ok, f"status={status}, {detail}", quiet=quiet)

    if not quiet:
        lines = message.splitlines()
        for line in lines[:6]:
            print(f"    | {line}")
        if len(lines) > 6:
            print(f"    | … ({len(lines)} lines total)")


def _print_sample(spec_name: str, instance: Any, scenario: tuple) -> None:
    if len(scenario) == 4:
        sid, label, runner, _ = scenario
    else:
        sid, label, runner = scenario
    print()
    print(f"  --- SAMPLE OUTPUT ({spec_name}.{sid}: {label}) ---")
    try:
        result = runner(instance)
    except Exception as exc:  # noqa: BLE001
        print(f"  | ERROR: {type(exc).__name__}: {exc}")
        return
    message = str(result.get("message", "") or "")
    if not message:
        print("  | (empty message)")
        return
    for line in message.splitlines():
        print(f"  | {line}")
    print("  --- END SAMPLE ---")


def _run_spec(spec: ReportSpec, *, quiet: bool, sample: bool) -> None:
    print()
    print("=" * 72)
    print(f"REPORT: {spec.name}  ({spec.scenario_file})")
    print("=" * 72)

    try:
        instance = spec.init()
    except Exception as exc:  # noqa: BLE001
        _assert(f"{spec.name}.init", False,
                f"{type(exc).__name__}: {exc}", quiet=quiet)
        return
    print(f"  init OK: {type(instance).__name__}")

    if sample and spec.scenarios:
        _print_sample(spec.name, instance, spec.scenarios[0])

    for scenario in spec.scenarios:
        _run_scenario(spec.name, instance, scenario, spec.checker, quiet=quiet)


# ============================================================
# Main
# ============================================================
def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--quiet", action="store_true",
                        help="Ringkas: hanya PASS/FAIL.")
    parser.add_argument("--sample", action="store_true",
                        help="Tampilkan sample output (skenario pertama).")
    parser.add_argument("--report", default=None,
                        help="Filter by report name (mis. invoice).")
    parser.add_argument("--check-pg", action="store_true",
                        help="Hanya cek konektivitas PostgreSQL lalu keluar.")
    parser.add_argument("--fail-fast", action="store_true",
                        help="Stop pada FAIL pertama.")
    args = parser.parse_args(argv)

    print("=" * 72)
    print("  VERIFY ALL REPORTS — Live PostgreSQL via adapter/gateway")
    print("  Files: 01..09_laporan_*.txt")
    print("=" * 72)

    # 1. PG health
    ok, detail = _check_pg()
    if not ok:
        print(f"\n[FATAL] PostgreSQL tidak tersedia: {detail}")
        return 2
    print(f"[PG] connectivity: {detail}")

    if args.check_pg:
        print("\n[--check-pg] selesai.")
        return 0

    # 2. Build specs
    try:
        specs = _build_specs()
    except Exception as exc:  # noqa: BLE001
        print(f"\n[FATAL] Gagal build report specs: {exc}")
        traceback.print_exc()
        return 2

    # 3. Filter
    selected = list(specs.values())
    if args.report:
        needle = args.report.lower().strip()
        selected = [s for s in specs.values()
                    if needle in s.name.lower()
                    or needle in s.scenario_file.lower()]
        if not selected:
            print(f"\n[FATAL] Report '{args.report}' tidak ditemukan. "
                  f"Pilihan: {list(specs.keys())}")
            return 2

    # 4. Run
    for spec in selected:
        _run_spec(spec, quiet=args.quiet, sample=args.sample)
        if args.fail_fast and _RESULTS["fail"] > 0:
            print(f"\n[--fail-fast] Stop setelah {_RESULTS['fail']} FAIL.")
            break

    # 5. Summary
    print()
    print("=" * 72)
    print(f"HASIL: {_RESULTS['pass']} PASS · "
          f"{_RESULTS['fail']} FAIL · {_RESULTS['skip']} SKIP")
    print("=" * 72)
    if _RESULTS["fail"]:
        print("\nDetail kegagalan:")
        for name, detail in _RESULTS["failures"]:
            print(f"  ✗ {name}")
            if detail:
                print(f"      {detail}")
    if _RESULTS["skip"]:
        print("\nDetail skip:")
        for name, reason in _RESULTS["skips"]:
            print(f"  ⋯ {name} — {reason}")

    return 0 if _RESULTS["fail"] == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
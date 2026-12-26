"""Seed tabel Intent Registry dari data statis existing.

Tujuan:
    Membuat `security.intent` + `security.intent_command` +
    `security.intent_trigger` + `security.parameter_grammar` +
    `security.filter_grammar` + `security.intent_synonym` terisi dari
    data Python existing sehingga DB menjadi sumber kebenaran.

Penggunaan:
    python -m scripts.seed_intent_registry             # idempotent upsert
    python -m scripts.seed_intent_registry --dry-run
    python -m scripts.seed_intent_registry --reset
"""
from __future__ import annotations

import argparse
import json
import logging
import sys
from pathlib import Path

_THIS = Path(__file__).resolve()
_ROOT = _THIS.parents[2]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from sqlalchemy import text
from src.database.connection import pg_engine

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
log = logging.getLogger("seed_intent_registry")


# ============================================================
# 1. CHECK constraint handler_method — perluasan (idempotent)
# ============================================================
_HANDLER_METHODS_ALLOWED: tuple[str, ...] = (
    # baseline (verified di 002_security_tables.sql)
    "generate", "due_window", "try_handle_chat",
    "summary", "unpaid_list", "list_due",
    # InvoiceReport
    "top_invoices", "by_batch", "overdue_only", "no_due_date",
    "with_note", "by_status", "outstanding_by_agent",
    "due_this_month", "paid_invoices", "unpaid_no_payment",
    "latest_invoices", "compare_periods", "due_today",
    "due_soon", "due_summary", "overdue_reminder_response",
    "overdue_reminder_text", "find_invoice",
    # PenagihanReport
    "by_agent", "by_customer", "totals", "priority",
    "top_tagihan", "due_this_week", "reminded",
    "not_reminded", "by_color", "partially_paid",
    "validate_sisa", "send_recap", "send_reminder",
    "detail_invoice", "with_discount", "this_month",
    # KeteranganAgenReport
    "by_status", "with_arrears", "overdue_3days",
    "rekap_status", "triggered", "by_termin",
    "top_arrears", "compare_periods", "detail_agen",
    "escalated", "without_arrears",
)


def _alter_handler_method_check(conn) -> None:
    allowed_sql = ", ".join(f"'{m}'" for m in _HANDLER_METHODS_ALLOWED)
    conn.execute(text(
        "ALTER TABLE security.intent_command "
        "DROP CONSTRAINT IF EXISTS intent_command_handler_method_check"
    ))
    conn.execute(text(
        "ALTER TABLE security.intent_command "
        "ADD CONSTRAINT intent_command_handler_method_check "
        f"CHECK (handler_method IN ({allowed_sql}))"
    ))


# ============================================================
# 2. Sumber data statis (baseline)
# ============================================================
def _static_intents() -> list[dict]:
    from src.ai.response_validator import _INTENT_SPEC
    out: list[dict] = []
    for upper, lower, cmd in _INTENT_SPEC:
        out.append({
            "intent_key": lower,
            "claude_schema": upper,
            "command": cmd,
            "description": "",
        })
    return out


def _static_commands() -> list[tuple]:
    return [
        ("laporan_penjualan",     "src.reports.penjualan_report:PenjualanReport",   "generate",   "penjualan.read"),
        ("laporan_pengiriman",    "src.reports.pengiriman_report:DeliveryReport",   "generate",   "pengiriman.read"),
        ("laporan_produksi",      "src.reports.produksi_report:ProductionReport",   "generate",   "produksi.read"),
        ("laporan_piutang",       "src.reports.piutang_report:PiutangReport",       "generate",   "invoice.read"),
        ("laporan_komisi",        "src.reports.komisi_report:KomisiReport",         "generate",   "komisi.read"),
        ("laporan_pembayaran",    "src.reports.pembayaran_report:PembayaranReport", "generate",   "pembayaran.read"),
        ("laporan_riject",        "src.reports.riject_report:RijectReport",         "generate",   "riject.read"),
        ("laporan_cctv",          "src.reports.cctv_report:CCTVReport",             "generate",   "pengiriman.verify"),
        ("invoice_jatuh_tempo",   "src.reports.invoice_report:InvoiceReport",       "due_window", "invoice.read"),
        ("list_belum_pembayaran", "src.reports.pendapatan_report:ReceivableReport", "generate",   "pembayaran.read"),
    ]


def _static_triggers() -> list[dict]:
    from src.whatsapp.klarifikasi import KLARIFIKASI_TRIGGERS
    return [
        {"keyword": kw, "intent_keys": list(labels)}
        for kw, labels in KLARIFIKASI_TRIGGERS
    ]


# ============================================================
# 3a. PARAMETER_GRAMMAR — ptype → regex (keyword_sistem.txt §3)
# ============================================================
_PARAM_GRAMMAR_SEED: list[dict] = [
    {
        "parameter_type": "invoice_custom_range",
        "pattern": (
            r"\bbuat(?:kan)?\s+(?:saya\s+)?invoice\s+"
            r"(?:agen|customer|pelanggan)?\s*"
            r"([a-zA-Z][a-zA-Z0-9 .&'/-]+?)\s+"
            r"(?:dari\s+(?:tanggal\s+)?)?"
            r"\d{1,2}[/-]\d{1,2}[/-]\d{4}\s+"
            r"(?:sampai(?:\s+dengan)?|s/d|s\.d\.?|hingga)\b"
        ),
        "priority": 8,
        "transform": "identity",
        "extract_group": 1,
    },
    # ---------------- PENJUALAN ----------------
    {"parameter_type": "rekap_agen",
     "pattern": r"\brekap\s+penjualan\s+(?:per|berdasarkan)\s+agen\b|\bpenjualan\s+(?:per|berdasarkan)\s+agen\b",
     "priority": 20, "transform": "identity", "extract_group": 0},
    {"parameter_type": "rekap_tanggal",
     "pattern": r"\brekap\s+penjualan\s+(?:per|berdasarkan)\s+tanggal\b|\bpenjualan\s+harian\b",
     "priority": 21, "transform": "identity", "extract_group": 0},
    {"parameter_type": "outstanding",
     "pattern": (
        r"\binvoice\s+(?:outstanding|belum\s+lunas|belum\s+dibayar)\b"
        r"|\b(?:outstanding|belum\s+lunas|belum\s+dibayar)\s+invoice\b"
     ),
     "priority": 22, "transform": "identity", "extract_group": 0},
    {"parameter_type": "daftar_agen",
     "pattern": r"\bdaftar\s+agen\s+(?:penjualan)?\b",
     "priority": 23, "transform": "identity", "extract_group": 0},
    {"parameter_type": "agen_kosong",
     "pattern": r"\bagen\s+(?:yang\s+)?(?:belum|tanpa|kosong)\s+(?:ada\s+)?penjualan\b",
     "priority": 24, "transform": "identity", "extract_group": 0},
    {"parameter_type": "compare",
     "pattern": r"\b(?:bandingkan|perbandingan|compare)\s+penjualan\b|\bpenjualan\s+naik\s+atau\s+turun\b",
     "priority": 25, "transform": "identity", "extract_group": 0},
    {"parameter_type": "batch",
     "pattern": r"\b(?:info\s+)?batch\s+penjualan\s+([a-z0-9 _/-]+?)\s*$",
     "priority": 26, "transform": "identity", "extract_group": 1},
    {"parameter_type": "top",
     "pattern": r"\btop\s+(\d{1,3})\s+penjualan\b|\bpenjualan\s+terbesar(?:\s+(\d{1,3}))?\b|\b(\d{1,3})\s+penjualan\s+terbesar\b",
     "priority": 27, "transform": "identity", "extract_group": 1},
    {"parameter_type": "summary",
     "pattern": r"\b(?:ringkasan|summary)\s+penjualan\b|\btotal\s+penjualan\b(?!\s+(?:bulan|kemarin|hari|tahun|per|terbesar))",
     "priority": 28, "transform": "identity", "extract_group": 0},

    # ---------------- INVOICE ----------------
    {"parameter_type": "invoice_due_summary",
     "pattern": r"\b(?:ringkasan|summary|total)\s+invoice\s+jatuh\s+tempo\b",
     "priority": 30, "transform": "identity", "extract_group": 0},
    {"parameter_type": "due_soon",
     "pattern": r"\binvoice\s+jatuh\s+tempo\s*$",
     "priority": 55, "transform": "identity", "extract_group": 0},
    {"parameter_type": "invoice_summary",
     "pattern": r"\b(?:ringkasan|summary)\s+invoice\b|\b(?:total)\s+invoice\s+(?:semua|keseluruhan)\b",
     "priority": 35, "transform": "identity", "extract_group": 0},
    {"parameter_type": "invoice_due_month",
     "pattern": r"\binvoice\s+jatuh\s+tempo\s+bulan\s+ini\b",
     "priority": 36, "transform": "identity", "extract_group": 0},
    # [FIX-BUG-DUE-TODAY] keyword.xlsx 04-3: "invoice jatuh tempo
    # hari ini" → parameter_type="due_today". Sebelumnya pattern
    # ini TIDAK ADA sehingga query jatuh ke fallback static
    # `due_soon` (default 30 hari) — BUG.
    # Prioritas 34 < invoice_due_month (36) < due_soon (55) agar
    # sub-tipe dieksekusi lebih dulu sebelum fallback due_soon.
    {"parameter_type": "invoice_due_today",
     "pattern": r"\binvoice\s+jatuh\s+tempo\s+hari\s+ini\b",
     "priority": 34, "transform": "identity", "extract_group": 0},
    {"parameter_type": "invoice_due_week",
     "pattern": r"\binvoice\s+jatuh\s+tempo\s+(?:minggu\s+ini|7\s+hari)\b",
     "priority": 37, "transform": "identity", "extract_group": 0},
    {"parameter_type": "invoice_top",
     "pattern": r"\b(?:top\s+(\d{1,3})\s+invoice|invoice\s+terbesar(?:\s+(\d{1,3}))?|(\d{1,3})\s+invoice\s+terbesar)\b",
     "priority": 40, "transform": "identity", "extract_group": 1},
    {"parameter_type": "invoice_by_batch",
     "pattern": r"\binvoice\s+batch\s+(\d{1,4})\b",
     "priority": 41, "transform": "identity", "extract_group": 1},
    {"parameter_type": "invoice_compare",
     "pattern": r"\bbandingkan\s+invoice\b|\binvoice\s+(?:bulan\s+ini|this\s+month)\s+vs\b",
     "priority": 42, "transform": "identity", "extract_group": 0},
    {"parameter_type": "invoice_outstanding_agent",
     "pattern": r"\binvoice\s+outstanding\s+(?:per\s+agen|per\s+agent)\b|\boutstanding\s+per\s+agen\b|\binvoice\s+per\s+agen\b",
     "priority": 43, "transform": "identity", "extract_group": 0},
    {"parameter_type": "invoice_overdue",
     "pattern": r"\binvoice\s+(?:overdue|sudah\s+lewat\s+jatuh\s+tempo)\b",
     "priority": 45, "transform": "identity", "extract_group": 0},
    {"parameter_type": "invoice_no_due",
     "pattern": r"\binvoice\s+(?:tanpa|belum\s+ada)\s+jatuh\s+tempo\b",
     "priority": 46, "transform": "identity", "extract_group": 0},
    {"parameter_type": "invoice_with_note",
     "pattern": r"\binvoice\s+(?:dengan|ada)\s+catatan\b",
     "priority": 47, "transform": "identity", "extract_group": 0},
    {"parameter_type": "invoice_paid",
     "pattern": r"\binvoice\s+(?:yang\s+)?(?:sudah\s+dibayar|sudah\s+lunas)\b",
     "priority": 48, "transform": "identity", "extract_group": 0},
    {"parameter_type": "invoice_by_status",
     "pattern": r"\binvoice\s+(?:status\s+)?(peringatan|lancar|lunas|cash|cpb)\b",
     "priority": 49, "transform": "upper", "extract_group": 1},
    {"parameter_type": "invoice_unpaid_no_payment",
     "pattern": r"\binvoice\s+(?:belum\s+ada\s+pembayaran|belum\s+dibayar\s+sama\s+sekali)\b",
     "priority": 50, "transform": "identity", "extract_group": 0},
    {"parameter_type": "invoice_latest",
     "pattern": r"\binvoice\s+terbaru\b|\b(\d{1,3})\s+invoice\s+terakhir\b",
     "priority": 51, "transform": "identity", "extract_group": 1},
    {"parameter_type": "outstanding",
     "pattern": r"\binvoice\s+(?:outstanding|belum\s+lunas|belum\s+dibayar)\b",
     "priority": 22, "transform": "identity", "extract_group": 0},

    # ---------------- PENAGIHAN ----------------
    {"parameter_type": "penagihan_summary",
     "pattern": r"\bringkasan\s+penagihan\b",
     "priority": 60, "transform": "identity", "extract_group": 0},
    {"parameter_type": "penagihan_compare",
     "pattern": r"\bbandingkan\s+penagihan\b",
     "priority": 61, "transform": "identity", "extract_group": 0},
    {"parameter_type": "penagihan_by_agent",
     "pattern": r"\brekap\s+penagihan\s+per\s+agen\b",
     "priority": 62, "transform": "identity", "extract_group": 0},
    {"parameter_type": "penagihan_by_customer",
     "pattern": r"\brekap\s+penagihan\s+per\s+customer\b",
     "priority": 63, "transform": "identity", "extract_group": 0},
    {"parameter_type": "penagihan_totals",
     "pattern": r"\btotal\s+tagihan\b",
     "priority": 64, "transform": "identity", "extract_group": 0},
    {"parameter_type": "penagihan_validate_sisa",
     "pattern": r"\bvalidasi\s+sisa\s+tagihan\b|\bcek\s+sisa\s+tagihan\b",
     "priority": 65, "transform": "identity", "extract_group": 0},
    {"parameter_type": "penagihan_send_recap",
     "pattern": r"\bkirim\s+rekap\s+penagihan\b",
     "priority": 66, "transform": "identity", "extract_group": 0},
    {"parameter_type": "penagihan_overdue",
     "pattern": r"\bpenagihan\s+overdue\b|\btagihan\s+lewat\s+jatuh\s+tempo\b",
     "priority": 70, "transform": "identity", "extract_group": 0},
    {"parameter_type": "penagihan_priority",
     "pattern": r"\b(?:penagihan|tagihan)\s+prioritas\b",
     "priority": 79, "transform": "identity", "extract_group": 0},
    {"parameter_type": "penagihan_due_today",
     "pattern": r"\bpenagihan\s+hari\s+ini\b",
     "priority": 71, "transform": "identity", "extract_group": 0},
    {"parameter_type": "penagihan_due_week",
     "pattern": r"\bpenagihan\s+minggu\s+ini\b",
     "priority": 72, "transform": "identity", "extract_group": 0},
    {"parameter_type": "penagihan_due_soon",
     "pattern": r"\bpenagihan\s+(\d{1,3})\s+hari\s+ke\s+depan\b",
     "priority": 73, "transform": "identity", "extract_group": 1},
    {"parameter_type": "penagihan_by_batch",
     "pattern": r"\bpenagihan\s+batch\s+(\d{1,4})\b",
     "priority": 74, "transform": "identity", "extract_group": 1},
    {"parameter_type": "penagihan_by_color",
     "pattern": r"\bpenagihan\s+(?:warna\s+)?(hijau|pink|biru|merah|kuning|orange|ungu)\b",
     "priority": 75, "transform": "lower", "extract_group": 1},
    {"parameter_type": "penagihan_partial",
     "pattern": r"\bpenagihan\s+sudah\s+dibayar\s+sebagian\b",
     "priority": 76, "transform": "identity", "extract_group": 0},
    {"parameter_type": "penagihan_unpaid_no_payment",
     "pattern": r"\bpenagihan\s+belum\s+dibayar\b|\bpenagihan\s+nol\s+pembayaran\b",
     "priority": 77, "transform": "identity", "extract_group": 0},
    {"parameter_type": "penagihan_paid",
     "pattern": r"\bpenagihan\s+sudah\s+lunas\b|\btagihan\s+lunas\b",
     "priority": 78, "transform": "identity", "extract_group": 0},
    {"parameter_type": "penagihan_reminded",
     "pattern": r"\b(?:penagihan|tagihan)\s+sudah\s+diingatkan\b",
     "priority": 80, "transform": "identity", "extract_group": 0},
    {"parameter_type": "penagihan_not_reminded",
     "pattern": r"\b(?:penagihan|tagihan)\s+belum\s+diingatkan\b",
     "priority": 81, "transform": "identity", "extract_group": 0},
    {"parameter_type": "penagihan_detail_invoice",
     "pattern": r"\bdetail\s+penagihan\s+(INV/[A-Z0-9 _./-]+)",
     "priority": 82, "transform": "upper", "extract_group": 1},
    {"parameter_type": "penagihan_send_reminder",
     "pattern": r"\b(?:kirim\s+)?reminder\s+(?:penagihan|tagihan)\b",
     "priority": 83, "transform": "identity", "extract_group": 0},
    {"parameter_type": "penagihan_this_month",
     "pattern": r"\b(?:penagihan|tagihan)\s+bulan\s+ini\b",
     "priority": 84, "transform": "identity", "extract_group": 0},

    # ---------------- KOMISI ----------------
    {"parameter_type": "komisi_by_agent_customer",
     "pattern": r"\bkomisi\s+(?:per|berdasarkan)\s+agen\s+dan\s+customer\b",
     "priority": 90, "transform": "identity", "extract_group": 0},
    {"parameter_type": "komisi_by_customer",
     "pattern": r"\bkomisi\s+(?:per|berdasarkan)\s+customer\b|\brekap\s+komisi\s+(?:per\s+)?customer\b",
     "priority": 91, "transform": "identity", "extract_group": 0},
    {"parameter_type": "komisi_by_agent",
     "pattern": r"\bkomisi\s+(?:semua\s+agen|per\s+agen)\b|\brekap\s+komisi\s+(?:per\s+)?agen\b",
     "priority": 92, "transform": "identity", "extract_group": 0},
    {"parameter_type": "komisi_by_date",
     "pattern": r"\bkomisi\s+(?:per|berdasarkan)\s+tanggal\b|\brekap\s+komisi\s+harian\b",
     "priority": 93, "transform": "identity", "extract_group": 0},
    {"parameter_type": "komisi_top_saldo",
     "pattern": r"\btop\s+(\d{1,3})\s+saldo\s+komisi\b|\btop\s+saldo\s+komisi\b|\bsaldo\s+komisi\s+(?:terbesar|tertinggi)\b",
     "priority": 94, "transform": "identity", "extract_group": 1},
    {"parameter_type": "komisi_top_komisi",
     "pattern": r"\btop\s+(\d{1,3})\s+komisi\b|\bkomisi\s+terbesar\b",
     "priority": 95, "transform": "identity", "extract_group": 1},
    {"parameter_type": "komisi_unpaid_no_payment",
     "pattern": r"\bkomisi\s+(?:belum|nol)\s+(?:ada\s+)?(?:dibayar|bayar|kredit)\b",
     "priority": 96, "transform": "identity", "extract_group": 0},
    {"parameter_type": "komisi_paid_invoices",
     "pattern": r"\bkomisi\s+(?:sudah|lunas)\s+dibayar\b",
     "priority": 97, "transform": "identity", "extract_group": 0},
    {"parameter_type": "komisi_validate",
     "pattern": r"\b(?:validasi|cek)\s+saldo\s+komisi\b",
     "priority": 98, "transform": "identity", "extract_group": 0},
    {"parameter_type": "komisi_send_recap",
     "pattern": r"\b(?:kirim|reminder)\s+(?:rekap\s+)?komisi\b",
     "priority": 99, "transform": "identity", "extract_group": 0},
    {"parameter_type": "komisi_export",
     "pattern": r"\b(?:download|export|unduh)\s+(?:excel|csv)\s+komisi\b",
     "priority": 100, "transform": "identity", "extract_group": 0},
    {"parameter_type": "komisi_compare",
     "pattern": r"\b(?:bandingkan|perbandingan)\s+komisi\b|\bkomisi\s+naik\s+atau\s+turun\b",
     "priority": 101, "transform": "identity", "extract_group": 0},
    {"parameter_type": "komisi_by_rate",
     "pattern": r"\bkomisi\s+rate\s+(?:rp\s*)?([\d.,]+)",
     "priority": 102, "transform": "identity", "extract_group": 1},
    {"parameter_type": "komisi_detail_agent",
     "pattern": r"\b(?:detail|riwayat)\s+komisi\s+(?:agen\s+)?([a-z][a-z0-9 .&'/-]+?)\s*$",
     "priority": 103, "transform": "identity", "extract_group": 1},
    {"parameter_type": "komisi_unpaid_compact",
     "pattern": r"\bkomisi\s+belum\s+cair\b|\bdaftar\s+komisi\s+belum\s+cair\b",
     "priority": 104, "transform": "identity", "extract_group": 0},
    {"parameter_type": "komisi_paid_compact",
     "pattern": r"\bkomisi\s+(?:sudah\s+cair|lunas)\b",
     "priority": 105, "transform": "identity", "extract_group": 0},
    {"parameter_type": "komisi_this_month",
     "pattern": r"\bkomisi\s+bulan\s+ini\b",
     "priority": 106, "transform": "identity", "extract_group": 0},
    {"parameter_type": "komisi_totals",
     "pattern": r"\btotal\s+(?:debit|kredit|saldo)\s+komisi\b|\btotal\s+komisi\b(?!\s+(?:bulan|per|terbesar|belum|sudah))",
     "priority": 107, "transform": "identity", "extract_group": 0},
    {"parameter_type": "komisi_summary",
     "pattern": r"\b(?:ringkasan|summary|rekap)\s+komisi\b",
     "priority": 108, "transform": "identity", "extract_group": 0},

    # ---------------- PEMBAYARAN ----------------
    {"parameter_type": "today_total",
     "pattern": r"\bberapa\s+(?:jumlah\s+)?pembayaran\s+(?:yang\s+)?masuk\s+hari\s+ini\b",
     "priority": 120, "transform": "identity", "extract_group": 0},
    {"parameter_type": "month_total",
     "pattern": r"\bpembayaran\s+bulan\s+ini\b|\b(?:rekap\s+)?pembayaran\s+(januari|februari|maret|april|mei|juni|juli|agustus|september|oktober|november|desember)\b",
     "priority": 121, "transform": "identity", "extract_group": 0},
    {"parameter_type": "top",
     "pattern": r"\bpembayaran\s+terbesar\b",
     "priority": 122, "transform": "identity", "extract_group": 0},
    {"parameter_type": "unpaid_agents",
     "pattern": r"\b(?:siapa\s+)?agen\s+yang\s+belum\s+bayar\b|\bagen\s+belum\s+bayar\b",
     "priority": 123, "transform": "identity", "extract_group": 0},
    {"parameter_type": "per_agent",
     "pattern": r"\btotal\s+pembayaran\s+(?:per|berdasarkan)\s+agen\b",
     "priority": 124, "transform": "identity", "extract_group": 0},
    {"parameter_type": "summary",
     "pattern": r"\b(?:ringkasan|summary)\s+pembayaran\b|\btotal\s+pembayaran\s+semua\s+agen\b",
     "priority": 125, "transform": "identity", "extract_group": 0},
    {"parameter_type": "compact",
     "pattern": r"\b(?:daftar|list)\s+pembayaran\b|\blaporan\s+pembayaran\s+semua\s+agen\b",
     "priority": 126, "transform": "identity", "extract_group": 0},
    {"parameter_type": "rekap_tanggal",
     "pattern": r"\brekap\s+pembayaran\s+(?:per|berdasarkan)\s+tanggal\b",
     "priority": 127, "transform": "identity", "extract_group": 0},
    {"parameter_type": "invoice",
     "pattern": r"\bpembayaran\s+invoice\s+(INV/[A-Z0-9 _.\-]+?/\d{1,4})\b",
     "priority": 128, "transform": "upper", "extract_group": 1},

    # ---------------- PIUTANG ----------------
    {"parameter_type": "summary",
     "pattern": r"\b(?:ringkasan|total)\s+(?:piutang|penerimaan)\b|\b(?:piutang|penerimaan)\s+(?:total|ringkasan|summary)\b",
     "priority": 130, "transform": "identity", "extract_group": 0},
    {"parameter_type": "compact",
     "pattern": r"\bpiutang\s+(?:semua(?:\s+agen)?|compact|snapshot|list|daftar)\b|\b(?:semua|list|daftar|compact|snapshot)\s+piutang\b",
     "priority": 131, "transform": "identity", "extract_group": 0},

    # ---------------- KETERANGAN AGEN ----------------
    {"parameter_type": "keterangan_agen_detail",
     "pattern": r"\bdetail\s+keterangan\s+(?:agen\s+)?([a-z][a-z0-9 .&'/-]+?)\s*$",
     "priority": 180, "transform": "identity", "extract_group": 1},
    {"parameter_type": "keterangan_agen_by_color",
     "pattern": r"\bketerangan\s+agen\s+(?:warna\s+)?(hijau|pink|biru|merah|kuning|orange|ungu)\b",
     "priority": 182, "transform": "lower", "extract_group": 1},
    {"parameter_type": "keterangan_agen_escalated",
     "pattern": r"\bagen\s+cash\s+naik\s+peringatan\b",
     "priority": 185, "transform": "identity", "extract_group": 0},
    {"parameter_type": "keterangan_agen_triggered",
     "pattern": r"\bagen\s+invoice\s+baru\s+belum\s+lunas\b",
     "priority": 186, "transform": "identity", "extract_group": 0},
    {"parameter_type": "keterangan_agen_send_reminder",
     "pattern": r"\bkirim\s+(?:reminder|peringatan)\b",
     "priority": 187, "transform": "identity", "extract_group": 0},
    {"parameter_type": "keterangan_agen_send_recap",
     "pattern": r"\bkirim\s+rekap\s+keterangan\b|\breminder\s+keterangan\b",
     "priority": 188, "transform": "identity", "extract_group": 0},
    {"parameter_type": "keterangan_agen_rekap_status",
     "pattern": r"\brekap\s+keterangan\b|\bketerangan\s+per\s+status\b",
     "priority": 189, "transform": "identity", "extract_group": 0},
    {"parameter_type": "keterangan_agen_summary",
     "pattern": r"\bringkasan\s+keterangan\b|\bsummary\s+peringatan\b",
     "priority": 190, "transform": "identity", "extract_group": 0},
    {"parameter_type": "keterangan_agen_overdue",
     "pattern": r"\bagen\s+(?:lewat\s+jatuh\s+tempo|overdue\s+3\s+hari)\b",
     "priority": 191, "transform": "identity", "extract_group": 0},
    {"parameter_type": "keterangan_agen_with_arrears",
     "pattern": r"\bagen\s+(?:ada\s+)?tunggakan\b",
     "priority": 192, "transform": "identity", "extract_group": 0},
    {"parameter_type": "keterangan_agen_by_termin",
     "pattern": r"\bketerangan\s+agen\s+per\s+termin\b",
     "priority": 195, "transform": "identity", "extract_group": 0},
    {"parameter_type": "keterangan_agen_compare",
     "pattern": r"\bbandingkan\s+keterangan\b",
     "priority": 196, "transform": "identity", "extract_group": 0},
    {"parameter_type": "keterangan_agen_by_status",
     "pattern": r"\bagen\s+(peringatan|lancar|cash\s+cpb)\b",
     "priority": 197, "transform": "upper", "extract_group": 1},
    {"parameter_type": "keterangan_agen_list",
     "pattern": r"\blaporan\s+keterangan\b|\bketerangan\s+agen\b|\bstatus\s+agen\b",
     "priority": 200, "transform": "identity", "extract_group": 0},
    {"parameter_type": "today",
     "pattern": (r"\b(?:laporan\s+)?produksi\s+hari\s+ini\b"
                 r"(?!\s+(?:per|berdasarkan)\s+(?:shift|produk|mesin))"),
     "priority": 30, "transform": "identity", "extract_group": 0},
    # 01-2: "laporan produksi kemarin" / "produksi kemarin"
    #       → generate(parameter_type="yesterday")
    {"parameter_type": "yesterday",
     "pattern": (r"\b(?:laporan\s+)?produksi\s+kemarin\b"
                 r"(?!\s+(?:per|berdasarkan)\s+(?:shift|produk))"),
     "priority": 30, "transform": "identity", "extract_group": 0},
    # 01-3: "produksi 15-10-2026" / "laporan produksi tanggal 15-10-2026"
    #       → generate("15-10-2026","date")
    {"parameter_type": "date",
     "pattern": (r"\b(?:laporan\s+)?produksi\s+(?:tanggal\s+)?"
                 r"(\d{1,2}-\d{1,2}-\d{4})\b"),
     "priority": 30, "transform": "identity", "extract_group": 1},
    # 01-4: "produksi tanggal 15" / "produksi day 15"
    #       → generate("15","day")
    {"parameter_type": "day",
     "pattern": r"\bproduksi\s+(?:tanggal|day)\s+(\d{1,2})\b",
     "priority": 30, "transform": "identity", "extract_group": 1},
    # 01-5: "produksi 7 hari terakhir" / "produksi 30 hari terakhir"
    #       → generate(7,"last_days")
    {"parameter_type": "last_days",
     "pattern": r"\bproduksi\s+(\d{1,3})\s+hari\s+terakhir\b",
     "priority": 30, "transform": "identity", "extract_group": 1},
    # 01-6: "produksi 01-10-2026 s/d 16-10-2026"
    #       → generate("1|10-2026","range")
    {"parameter_type": "range",
     "pattern": (r"\bproduksi\s+"
                 r"(\d{1,2}-\d{1,2}-\d{4}\s+(?:s\/d|sampai|hingga)\s+"
                 r"\d{1,2}-\d{1,2}-\d{4})\b"),
     "priority": 25, "transform": "identity", "extract_group": 1},
    # 01-7: "produksi hari ini per shift" / "laporan produksi shift hari ini"
    #       → generate(parameter_type="today_shift")
    {"parameter_type": "today_shift",
     "pattern": (r"\bproduksi\s+hari\s+ini\s+(?:per|berdasarkan)\s+shift\b"
                 r"|\blaporan\s+produksi\s+shift\s+hari\s+ini\b"),
     "priority": 22, "transform": "identity", "extract_group": 0},
    # 01-8: "produksi kemarin per shift"
    #       → generate(parameter_type="yesterday_shift")
    {"parameter_type": "yesterday_shift",
     "pattern": (r"\bproduksi\s+kemarin\s+(?:per|berdasarkan)\s+shift\b"
                 r"|\blaporan\s+produksi\s+shift\s+kemarin\b"),
     "priority": 22, "transform": "identity", "extract_group": 0},
    # 01-9: "produksi hari ini per produk" / "rekap produksi per produk hari ini"
    #       → generate(parameter_type="today_product")
    {"parameter_type": "today_product",
     "pattern": (r"\bproduksi\s+hari\s+ini\s+(?:per|berdasarkan)\s+produk\b"
                 r"|\brekap\s+produksi\s+per\s+produk\s+hari\s+ini\b"),
     "priority": 22, "transform": "identity", "extract_group": 0},
    # 01-10: "produksi kemarin per produk"
    #       → generate(parameter_type="yesterday_product")
    {"parameter_type": "yesterday_product",
     "pattern": (r"\bproduksi\s+kemarin\s+(?:per|berdasarkan)\s+produk\b"),
     "priority": 22, "transform": "identity", "extract_group": 0},
    # 01-16: "laporan produksi bulan ini" / "produksi tahun 2026"
    #       → generate(parameter_type="month")  (keyword.xlsx menyebut
    #       time=month|year → parameter_type="month" sebagai default;
    #       "tahun" ditangani static date_preset)
    {"parameter_type": "month",
     "pattern": r"\b(?:laporan\s+)?produksi\s+bulan\s+ini\b",
     "priority": 30, "transform": "identity", "extract_group": 0},
    {"parameter_type": "today",
     "pattern": (r"\b(?:laporan\s+)?pengiriman\s+hari\s+ini\b"
                 r"(?!\s+(?:shift|per\s+shift|mobil|supir|per\s+mobil|per\s+supir))"),
     "priority": 30, "transform": "identity", "extract_group": 0},
    # 02-2: "pengiriman kemarin" / "laporan pengiriman kemarin"
    {"parameter_type": "yesterday",
     "pattern": r"\b(?:laporan\s+)?pengiriman\s+kemarin\b",
     "priority": 30, "transform": "identity", "extract_group": 0},
    # 02-3: "pengiriman 15-10-2026" / "laporan pengiriman tanggal 15-10-2026"
    {"parameter_type": "date",
     "pattern": (r"\b(?:laporan\s+)?pengiriman\s+(?:tanggal\s+)?"
                 r"(\d{1,2}-\d{1,2}-\d{4})\b"),
     "priority": 30, "transform": "identity", "extract_group": 1},
    # 02-4: "pengiriman tanggal 15" / "pengiriman day 15"
    {"parameter_type": "day",
     "pattern": r"\bpengiriman\s+(?:tanggal|day)\s+(\d{1,2})\b",
     "priority": 30, "transform": "identity", "extract_group": 1},
    # 02-5: "pengiriman 7 hari terakhir" / "pengiriman 30 hari terakhir"
    {"parameter_type": "last_days",
     "pattern": r"\bpengiriman\s+(\d{1,3})\s+hari\s+terakhir\b",
     "priority": 30, "transform": "identity", "extract_group": 1},
    # 02-6: "pengiriman 01-10-2026 s/d 16-10-2026"
    {"parameter_type": "range",
     "pattern": (r"\bpengiriman\s+"
                 r"(\d{1,2}-\d{1,2}-\d{4}\s+(?:s\/d|sampai|hingga)\s+"
                 r"\d{1,2}-\d{1,2}-\d{4})\b"),
     "priority": 25, "transform": "identity", "extract_group": 1},
    # 02-14: "pengiriman hari ini" (sheet kosong) → waktu saja
    # (tidak ada parameter_type tambahan; ditangani pola today di atas)
]


# ============================================================
# 3b. FILTER_GRAMMAR — filter_key → regex (keyword_sistem.txt §4)
# ============================================================
_FILTER_GRAMMAR_SEED: list[dict] = [
    # ---------------- [FITUR-INVOICE-CUSTOM-RANGE] ----------------
    {
        "filter_key": "start_date",
        "pattern": (
            r"\bdari\s+(?:tanggal\s+)?(\d{1,2}[/-]\d{1,2}[/-]\d{4})\b"
        ),
        "priority": 8,
        "transform": "date_dd_mm_yyyy",
        "extract_group": 1,
    },
    {
        "filter_key": "end_date",
        "pattern": (
            r"\b(?:sampai(?:\s+dengan)?|s/d|s\.d\.?|hingga)\s+"
            r"(?:tanggal\s+)?(\d{1,2}[/-]\d{1,2}[/-]\d{4})\b"
        ),
        "priority": 8,
        "transform": "date_dd_mm_yyyy",
        "extract_group": 1,
    },
    # §4.1 IDENTITAS — nama customer/agen (mirror _regex_parse_nlq)
    {"filter_key": "nama_customer",
    "pattern": r"\b(?:customer|pelanggan|agen|agent)\s+(?:bernama\s+)?([a-z0-9][a-z0-9 .&'/-]*?)(?=(?:\s+(?:yang|yg|dan|atau|dengan|periode|bulan|tahun|hari|tanggal|status|belum|sudah|mobil|kendaraan|supir|driver|shift|produk|barang|diatas|dibawah|lebih|kurang|min(?:imal)?|maksimal|urutkan|sort)\b|$))",
    "priority": 45, "transform": "identity", "extract_group": 1},
    {"filter_key": "sub_agent",
     "pattern": r"\bsub\s*[- ]?agen\s+([a-z0-9 .&'/-]+?)(?=\s+(?:di|periode|bulan|tahun|hari|tanggal|status|$))",
     "priority": 50, "transform": "identity", "extract_group": 1},
    # §4.2 PRODUK
    {"filter_key": "produk",
     "pattern": r"\b(?:produk|barang)\s+([a-z0-9][a-z0-9 .&'/-]{1,50}?)(?=\s+(?:mobil|kendaraan|supir|driver|shift|tanggal|hari|bulan|tahun|status|$))",
     "priority": 55, "transform": "identity", "extract_group": 1},
    # §4.3 KENDARAAN
    {"filter_key": "mobil",
     "pattern": r"\b(?:mobil|kendaraan|no\.?\s*mobil|nomor\s*mobil)\s+([a-z]{1,2}[ .]?\s*\d{1,4}\s*[a-z]{0,3})\b",
     "priority": 55, "transform": "upper", "extract_group": 1},
    {"filter_key": "supir",
     "pattern": r"\b(?:supir|driver)\s+([a-z][a-z .']{1,40}?)(?=\s+(?:mobil|kendaraan|shift|produk|barang|tanggal|hari|bulan|tahun|status|$))",
     "priority": 55, "transform": "identity", "extract_group": 1},
    # §4.8 WARNA
    {"filter_key": "warna",
     "pattern": r"\bwarna\s+(hijau|pink|biru|merah|kuning|orange|ungu)\b",
     "priority": 60, "transform": "lower", "extract_group": 1},
    # §4.9 BATCH
    {"filter_key": "batch_index",
     "pattern": r"\bbatch\s+(\d{1,4})\b",
     "priority": 65, "transform": "identity", "extract_group": 1},
    # §4.11 SORTING — sort_by (satu pola per canonical; substring "sisa
    # tagihan" tetap match lewat pola "sisa"; "invoice" TIDAK di-seed agar
    # static fallback mengembalikan canonical "total_invoice")
    {"filter_key": "sort_by",
     "pattern": r"\b(?:urutkan|sort|sortir)\s+(?:berdasarkan\s+)?(tanggal)\b",
     "priority": 80, "transform": "identity", "extract_group": 1},
    {"filter_key": "sort_by",
     "pattern": r"\b(?:urutkan|sort|sortir)\s+(?:berdasarkan\s+)?(piutang|outstanding)\b",
     "priority": 81, "transform": "identity", "extract_group": 1},
    {"filter_key": "sort_by",
     "pattern": r"\b(?:urutkan|sort|sortir)\s+(?:berdasarkan\s+)?(sisa)\b",
     "priority": 82, "transform": "identity", "extract_group": 1},
    {"filter_key": "sort_by",
     "pattern": r"\b(?:urutkan|sort|sortir)\s+(?:berdasarkan\s+)?(total)\b",
     "priority": 83, "transform": "identity", "extract_group": 1},
    # sort_dir: hanya bentuk pendek "asc"/"desc" di-seed. Varian
    # "ascending"/"descending"/"menaik"/dst. ditangani static regex
    # (`\b` fails pada prefiks) → static yang mengembalikan canonical
    # "asc"/"desc". Ini mencegah DB mengembalikan "descending" verbatim
    # (yang tidak akan match `sort_dir == "desc"` di sort_rows).
    {"filter_key": "sort_dir",
     "pattern": r"\b(desc)\b",
     "priority": 84, "transform": "lower", "extract_group": 1},
    {"filter_key": "sort_dir",
     "pattern": r"\b(asc)\b",
     "priority": 85, "transform": "lower", "extract_group": 1},
    # §4.12 PAGINATION
    {"filter_key": "page",
     "pattern": r"\b(?:halaman|page)\s+(\d{1,3})\b",
     "priority": 90, "transform": "identity", "extract_group": 1},
    {"filter_key": "page_size",
     "pattern": r"\b(\d{1,3})\s+per\s+halaman\b",
     "priority": 90, "transform": "identity", "extract_group": 1},
]


# ============================================================
# 3c. INTENT_SYNONYM — phrase → canonical (SPACE format)
# ============================================================
# Target WAJIB sama dengan key di `_report_map` (`command_handler.py::
# _execute_nlu_result`) atau sama dengan `_INTENT_SYNONYM_MAP`
# (`pipeline.py`). Keduanya memakai FORMAT SPASI (bukan underscore),
# karena `_report_map` lookup memakai string apa adanya.
#
# Contoh: `_canonical_intent("penjualan")` → resolve_synonym("penjualan")
# → "laporan penjualan" (space) → `_report_map["laporan penjualan"]`
# → `PenjualanReport.generate`. Jika target salah (underscore), lookup
# `_report_map` MISS dan dispatch jatuh ke assistant_reply.
# ============================================================
_INTENT_SYNONYM_SEED: list[tuple[str, str, int]] = [
    # §7.1 INVOICE
    ("invoice",              "invoice jatuh tempo", 50),
    ("faktur",               "invoice jatuh tempo", 50),
    ("nota",                 "invoice jatuh tempo", 60),
    ("tagihan",              "invoice jatuh tempo", 60),
    ("bill",                 "invoice jatuh tempo", 60),
    ("kwitansi",             "invoice jatuh tempo", 60),
    ("invoice jatuh tempo",  "invoice jatuh tempo", 30),  # self-map canonical
    # §7.2 PENJUALAN
    ("penjualan",            "laporan penjualan", 50),
    ("sales",                "laporan penjualan", 60),
    ("transaksi",            "laporan penjualan", 60),
    ("trx",                  "laporan penjualan", 60),
    ("laporan penjualan",    "laporan penjualan", 30),
    # §7.3 PENGIRIMAN
    ("pengiriman",           "laporan pengiriman", 50),
    ("delivery",             "laporan pengiriman", 60),
    ("kirim",                "laporan pengiriman", 60),
    ("laporan pengiriman",   "laporan pengiriman", 30),
    # §7.4 PRODUKSI
    ("produksi",             "laporan produksi", 50),
    ("production",           "laporan produksi", 60),
    ("pabrik",               "laporan produksi", 60),
    ("laporan produksi",     "laporan produksi", 30),
    # §7.5 PIUTANG
    ("piutang",              "laporan piutang", 50),
    ("receivable",           "laporan piutang", 60),
    ("outstanding",          "laporan piutang", 60),
    ("penerimaan",           "laporan piutang", 60),
    ("pendapatan",           "laporan piutang", 60),
    ("laporan piutang",      "laporan piutang", 30),
    # §7.6 PEMBAYARAN
    ("pembayaran",           "laporan pembayaran", 50),
    ("payment",              "laporan pembayaran", 60),
    ("pelunasan",            "laporan pembayaran", 60),
    ("laporan pembayaran",   "laporan pembayaran", 30),
    # §7.7 KOMISI
    ("komisi",               "laporan komisi", 50),
    ("commission",           "laporan komisi", 60),
    ("fee",                  "laporan komisi", 60),
    ("laporan komisi",       "laporan komisi", 30),
    # §7.8 RIJEct / REJECT
    ("riject",               "laporan riject", 50),
    ("reject",               "laporan riject", 60),
    ("retur",                "laporan riject", 60),
    ("pengembalian",         "laporan riject", 60),
    ("laporan riject",       "laporan riject", 30),
    # §7.9 CCTV
    ("cctv",                 "laporan cctv", 50),
    ("kamera",               "laporan cctv", 60),
    ("validasi",             "laporan cctv", 60),
    ("laporan cctv",         "laporan cctv", 30),
    ("penagihan",            "laporan penagihan", 50),
    ("laporan penagihan",    "laporan penagihan", 30),
    # §7.10 KETERANGAN AGEN — target "laporan keterangan" adalah key
    # di `_report_map` (command_handler.py). Dikonfirmasi lewat
    # `_report_map["laporan keterangan"] = ("invoice.read",
    #  self.keterangan_agen_report)`.
    ("keterangan agen",      "laporan keterangan", 40),
    ("status agen",          "laporan keterangan", 40),
    ("agen peringatan",      "laporan keterangan", 40),
    ("laporan keterangan",   "laporan keterangan", 30),
    # §6.1 INPUT WIZARD — input wrapper (bukan §7, tapi §6.1)
    ("pembuatan invoice",    "input invoice", 40),
    ("penerbitan invoice",   "input invoice", 40),
    ("terbitkan invoice",    "input invoice", 40),
    ("buat invoice",         "input invoice", 40),
    ("input invoice",        "input invoice", 30),
    ("pencairan komisi",     "input komisi", 40),
    ("cairkan komisi",       "input komisi", 40),
    ("input komisi",         "input komisi", 30),
]


# ============================================================
# 4. INTENT_COMMAND — dispatch map
# ============================================================
_EXTRA_COMMANDS: list[tuple] = [
    ("invoice_custom_range",
     "src.reports.invoice_report:InvoiceReport",
     "generate",
     "invoice.read",
     {}),
    # ---------------- INVOICE ----------------
    ("invoice_due_summary",       "src.reports.invoice_report:InvoiceReport", "due_summary",         "invoice.read", {}),
    ("due_soon",                  "src.reports.invoice_report:InvoiceReport", "due_soon",            "invoice.read",
                                   {"param_name": "days", "param_transform": "int"}),
    ("invoice_summary",           "src.reports.invoice_report:InvoiceReport", "summary",             "invoice.read", {}),
    ("invoice_due_month",         "src.reports.invoice_report:InvoiceReport", "due_this_month",      "invoice.read", {}),
    # [FIX-BUG-DUE-TODAY] Dispatch due_today. `due_today` sudah
    # ada di `_HANDLER_METHODS_ALLOWED` (baseline) → CHECK constraint
    # tidak perlu diubah. Mengikuti pola `invoice_due_month`
    # (parameter_type == intent_key, dispatch method spesifik).
    ("invoice_due_today",         "src.reports.invoice_report:InvoiceReport", "due_today",           "invoice.read", {}),
    ("invoice_due_week",          "src.reports.invoice_report:InvoiceReport", "due_soon",            "invoice.read", {"days": 7}),
    ("invoice_top",               "src.reports.invoice_report:InvoiceReport", "top_invoices",        "invoice.read",
                                   {"param_name": "limit", "param_transform": "int"}),
    ("invoice_by_batch",          "src.reports.invoice_report:InvoiceReport", "by_batch",            "invoice.read",
                                   {"param_name": "batch_index", "param_transform": "int"}),
    ("invoice_compare",           "src.reports.invoice_report:InvoiceReport", "compare_periods",     "invoice.read", {}),
    ("invoice_outstanding_agent", "src.reports.invoice_report:InvoiceReport", "outstanding_by_agent","invoice.read", {}),
    ("invoice_overdue",           "src.reports.invoice_report:InvoiceReport", "overdue_only",        "invoice.read", {}),
    ("invoice_no_due",            "src.reports.invoice_report:InvoiceReport", "no_due_date",         "invoice.read", {}),
    ("invoice_with_note",         "src.reports.invoice_report:InvoiceReport", "with_note",           "invoice.read", {}),
    ("invoice_paid",              "src.reports.invoice_report:InvoiceReport", "paid_invoices",       "invoice.read", {}),
    ("invoice_by_status",         "src.reports.invoice_report:InvoiceReport", "by_status",           "invoice.read",
                                   {"param_name": "status", "param_transform": "identity"}),
    ("invoice_unpaid_no_payment", "src.reports.invoice_report:InvoiceReport", "unpaid_no_payment",   "invoice.read", {}),
    ("invoice_latest",            "src.reports.invoice_report:InvoiceReport", "latest_invoices",     "invoice.read",
                                   {"param_name": "limit", "param_transform": "int"}),
    ("outstanding",               "src.reports.invoice_report:InvoiceReport", "list_due", "invoice.read",   {"mode": "outstanding"}),

    # ---------------- PENAGIHAN ----------------
    ("penagihan_summary",           "src.reports.penagihan_report:PenagihanReport", "summary",             "invoice.read", {}),
    ("penagihan_compare",           "src.reports.penagihan_report:PenagihanReport", "compare_periods",     "invoice.read", {}),
    ("penagihan_by_agent",          "src.reports.penagihan_report:PenagihanReport", "by_agent",            "invoice.read", {}),
    ("penagihan_by_customer",       "src.reports.penagihan_report:PenagihanReport", "by_customer",         "invoice.read", {}),
    ("penagihan_totals",            "src.reports.penagihan_report:PenagihanReport", "totals",              "invoice.read", {}),
    ("penagihan_validate_sisa",     "src.reports.penagihan_report:PenagihanReport", "validate_sisa",       "invoice.read", {}),
    ("penagihan_send_recap",        "src.reports.penagihan_report:PenagihanReport", "send_recap",          "invoice.read", {}),
    ("penagihan_overdue",           "src.reports.penagihan_report:PenagihanReport", "overdue_only",        "invoice.read", {}),
    ("penagihan_due_today",         "src.reports.penagihan_report:PenagihanReport", "due_today",           "invoice.read", {}),
    ("penagihan_due_week",          "src.reports.penagihan_report:PenagihanReport", "due_this_week",       "invoice.read", {}),
    ("penagihan_due_soon",          "src.reports.penagihan_report:PenagihanReport", "due_soon",            "invoice.read",
                                     {"param_name": "days", "param_transform": "int"}),
    ("penagihan_by_batch",          "src.reports.penagihan_report:PenagihanReport", "by_batch",            "invoice.read",
                                     {"param_name": "batch_index", "param_transform": "int"}),
    ("penagihan_by_color",          "src.reports.penagihan_report:PenagihanReport", "by_color",            "invoice.read",
                                     {"param_name": "color", "param_transform": "identity"}),
    ("penagihan_partial",           "src.reports.penagihan_report:PenagihanReport", "partially_paid",      "invoice.read", {}),
    ("penagihan_priority",          "src.reports.penagihan_report:PenagihanReport", "priority",             "invoice.read",{}),
    ("penagihan_unpaid_no_payment", "src.reports.penagihan_report:PenagihanReport", "unpaid_no_payment",   "invoice.read", {}),
    ("penagihan_paid",              "src.reports.penagihan_report:PenagihanReport", "paid_invoices",       "invoice.read", {}),
    ("penagihan_reminded",          "src.reports.penagihan_report:PenagihanReport", "reminded",            "invoice.read", {}),
    ("penagihan_not_reminded",      "src.reports.penagihan_report:PenagihanReport", "not_reminded",        "invoice.read", {}),
    ("penagihan_detail_invoice",    "src.reports.penagihan_report:PenagihanReport", "detail_invoice",      "invoice.read",
                                     {"param_name": "no_inv", "param_transform": "identity"}),
    ("penagihan_send_reminder",     "src.reports.penagihan_report:PenagihanReport", "send_reminder",       "invoice.read", {}),
    ("penagihan_this_month",        "src.reports.penagihan_report:PenagihanReport", "this_month",          "invoice.read", {}),

    # ---------------- KETERANGAN AGEN ----------------
    ("keterangan_agen_list",        "src.reports.agen_report:KeteranganAgenReport", "generate", "invoice.read", {}),
    ("keterangan_agen_summary",     "src.reports.agen_report:KeteranganAgenReport", "summary", "invoice.read", {}),
    ("keterangan_agen_rekap_status","src.reports.agen_report:KeteranganAgenReport", "rekap_status", "invoice.read", {}),
    ("keterangan_agen_overdue",     "src.reports.agen_report:KeteranganAgenReport", "overdue_3days", "invoice.read", {}),
    ("keterangan_agen_with_arrears","src.reports.agen_report:KeteranganAgenReport", "with_arrears", "invoice.read", {}),
    ("keterangan_agen_without_arrears","src.reports.agen_report:KeteranganAgenReport", "without_arrears", "invoice.read", {}),
    ("keterangan_agen_triggered",   "src.reports.agen_report:KeteranganAgenReport", "triggered", "invoice.read", {}),
    ("keterangan_agen_send_reminder","src.reports.agen_report:KeteranganAgenReport", "send_reminder", "invoice.read", {}),
    ("keterangan_agen_send_recap",  "src.reports.agen_report:KeteranganAgenReport", "send_recap", "invoice.read", {}),
    ("keterangan_agen_escalated",   "src.reports.agen_report:KeteranganAgenReport", "escalated", "invoice.read", {}),
    ("keterangan_agen_by_status",   "src.reports.agen_report:KeteranganAgenReport", "by_status", "invoice.read",
                                     {"param_name": "status", "param_transform": "identity"}),
    ("keterangan_agen_by_termin",   "src.reports.agen_report:KeteranganAgenReport", "by_termin", "invoice.read", {}),
    ("keterangan_agen_by_color",    "src.reports.agen_report:KeteranganAgenReport", "by_color", "invoice.read",
                                     {"param_name": "color", "param_transform": "identity"}),
    ("keterangan_agen_compare",     "src.reports.agen_report:KeteranganAgenReport", "compare_periods", "invoice.read", {}),
    ("keterangan_agen_top_arrears", "src.reports.agen_report:KeteranganAgenReport", "top_arrears", "invoice.read", {}),
    ("keterangan_agen_detail",      "src.reports.agen_report:KeteranganAgenReport", "detail_agen", "invoice.read",
                                     {"param_name": "agen", "param_transform": "identity"}),

    # ---------------- KOMISI (prefix ptype, dispatch via DB) ----------------
    ("komisi_summary",         "src.reports.komisi_report:KomisiReport", "generate", "komisi.read", {}),
    ("komisi_totals",          "src.reports.komisi_report:KomisiReport", "generate", "komisi.read", {}),
    ("komisi_by_agent",        "src.reports.komisi_report:KomisiReport", "generate", "komisi.read", {}),
    ("komisi_this_month",      "src.reports.komisi_report:KomisiReport", "generate", "komisi.read", {}),
    ("komisi_unpaid_compact",  "src.reports.komisi_report:KomisiReport", "generate", "komisi.read", {}),
    ("komisi_paid_compact",    "src.reports.komisi_report:KomisiReport", "generate", "komisi.read", {}),
    ("komisi_top_saldo",       "src.reports.komisi_report:KomisiReport", "generate", "komisi.read", {}),
    ("komisi_top_komisi",      "src.reports.komisi_report:KomisiReport", "generate", "komisi.read", {}),
    ("komisi_by_customer",     "src.reports.komisi_report:KomisiReport", "generate", "komisi.read", {}),
    ("komisi_by_agent_customer","src.reports.komisi_report:KomisiReport","generate", "komisi.read", {}),
    ("komisi_by_date",         "src.reports.komisi_report:KomisiReport", "generate", "komisi.read", {}),
    ("komisi_compare",         "src.reports.komisi_report:KomisiReport", "generate", "komisi.read", {}),
    ("komisi_export",          "src.reports.komisi_report:KomisiReport", "generate", "komisi.read", {}),
    ("komisi_send_recap",      "src.reports.komisi_report:KomisiReport", "generate", "komisi.read", {}),
    ("komisi_by_rate",         "src.reports.komisi_report:KomisiReport", "generate", "komisi.read", {}),
    ("komisi_detail_agent",    "src.reports.komisi_report:KomisiReport", "generate", "komisi.read", {}),
    ("komisi_paid_invoices",   "src.reports.komisi_report:KomisiReport", "generate", "komisi.read", {}),
    ("komisi_unpaid_no_payment","src.reports.komisi_report:KomisiReport","generate", "komisi.read", {}),
    ("komisi_validate",        "src.reports.komisi_report:KomisiReport", "generate", "komisi.read", {}),
]


# ============================================================
# 5. SQL statements
# ============================================================
_UPSERT_INTENT = text("""
    INSERT INTO security.intent
        (intent_key, claude_schema, command, description, is_active)
    VALUES
        (:intent_key, :claude_schema, :command, :description, TRUE)
    ON CONFLICT (intent_key) DO UPDATE SET
        claude_schema = EXCLUDED.claude_schema,
        command       = EXCLUDED.command,
        description   = EXCLUDED.description,
        is_active     = TRUE,
        updated_at    = now()
""")


_UPSERT_COMMAND = text("""
    INSERT INTO security.intent_command
        (intent_key, handler_class, handler_method,
         permission_code, params_model, extra_kwargs,
         audit_required, is_active)
    VALUES
        (:intent_key, :handler_class, :handler_method,
         :permission_code, NULL, CAST(:extra_kwargs AS JSONB),
         FALSE, TRUE)
    ON CONFLICT (intent_key) DO UPDATE SET
        handler_class    = EXCLUDED.handler_class,
        handler_method   = EXCLUDED.handler_method,
        permission_code  = EXCLUDED.permission_code,
        params_model     = EXCLUDED.params_model,
        extra_kwargs     = EXCLUDED.extra_kwargs,
        audit_required   = EXCLUDED.audit_required,
        is_active        = TRUE
""")


_UPSERT_TRIGGER = text("""
    INSERT INTO security.intent_trigger
        (keyword, intent_keys, description, priority, is_active)
    VALUES
        (:keyword, :intent_keys, '', 100, TRUE)
    ON CONFLICT (keyword) DO UPDATE SET
        intent_keys = EXCLUDED.intent_keys,
        is_active   = TRUE,
        updated_at  = now()
""")


def _seed_parameter_grammar(conn) -> int:
    """[FIX-GRAMMAR-CLEAN-STALE] Clean-then-insert per managed ptype."""
    seed_ptypes = sorted({row["parameter_type"] for row in _PARAM_GRAMMAR_SEED})
    if seed_ptypes:
        conn.execute(text(
            "DELETE FROM security.parameter_grammar "
            "WHERE parameter_type = ANY(:pts)"
        ), {"pts": seed_ptypes})

    seeded = 0
    for row in _PARAM_GRAMMAR_SEED:
        conn.execute(text("""
            INSERT INTO security.parameter_grammar
                (parameter_type, pattern, priority, transform,
                 extract_group, is_active, language)
            VALUES
                (:parameter_type, :pattern, :priority, :transform,
                 :extract_group, TRUE, 'id')
        """), row)
        seeded += 1
    return seeded


def _seed_filter_grammar(conn) -> int:
    conn.execute(text(
        "DELETE FROM security.filter_grammar "
        "WHERE filter_key = 'nama_customer' AND priority = 45"
    ))
    for row in _FILTER_GRAMMAR_SEED:
        conn.execute(text("""
            DELETE FROM security.filter_grammar
            WHERE filter_key = :filter_key AND pattern = :pattern
        """), {
            "filter_key": row["filter_key"],
            "pattern":    row["pattern"],
        })

    seeded = 0
    for row in _FILTER_GRAMMAR_SEED:
        conn.execute(text("""
            INSERT INTO security.filter_grammar
                (filter_key, pattern, priority, transform,
                 extract_group, is_active)
            VALUES
                (:filter_key, :pattern, :priority, :transform,
                 :extract_group, TRUE)
        """), row)
        seeded += 1
    return seeded


def _seed_intent_synonym(conn) -> int:
    """[FIX-KEYWORD-SYSTEM-COVERAGE] Delete-by-phrase + insert (single row).

    - Target memakai FORMAT SPASI (mis. "laporan penjualan") agar cocok
      dengan `_report_map` (dict key di command_handler).
    - DELETE per phrase menghapus kemungkinan baris underscore dari seed
      sebelumnya (`seed_intent_synonym.py` lama) → single source of truth.
    - Idempotent: re-run menghasilkan state identik.
    """
    for phrase, canonical, prio in _INTENT_SYNONYM_SEED:
        conn.execute(text(
            "DELETE FROM security.intent_synonym WHERE phrase = :p"
        ), {"p": phrase})
        conn.execute(text("""
            INSERT INTO security.intent_synonym
                (phrase, canonical_intent, priority, is_active)
            VALUES (:p, :c, :prio, TRUE)
        """), {"p": phrase, "c": canonical, "prio": prio})
    return len(_INTENT_SYNONYM_SEED)


def _seed_extra_commands(conn) -> int:
    seeded = 0
    for (intent_key, hclass, hmethod, perm, extra) in _EXTRA_COMMANDS:
        conn.execute(text("""
            INSERT INTO security.intent
                (intent_key, claude_schema, command, description, is_active)
            VALUES (:k, NULL, NULL, 'chat-scenario seed', TRUE)
            ON CONFLICT (intent_key) DO NOTHING
        """), {"k": intent_key})
        conn.execute(_UPSERT_COMMAND, {
            "intent_key":      intent_key,
            "handler_class":   hclass,
            "handler_method":  hmethod,
            "permission_code": perm,
            "extra_kwargs":    json.dumps(extra),
        })
        seeded += 1
    return seeded


# ============================================================
# 6. Main
# ============================================================
def _parse_args(argv: list[str] | None) -> argparse.Namespace:
    p = argparse.ArgumentParser(
        description="Seed intent registry dari data statis."
    )
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--reset", action="store_true")
    return p.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)

    intents = _static_intents()
    commands = _static_commands()
    triggers = _static_triggers()

    log.info("Sumber statis:")
    log.info("  intents             : %d", len(intents))
    log.info("  commands (baseline) : %d", len(commands))
    log.info("  triggers            : %d", len(triggers))
    log.info("  commands (scenario) : %d", len(_EXTRA_COMMANDS))
    log.info("  parameter_grammar   : %d", len(_PARAM_GRAMMAR_SEED))
    log.info("  filter_grammar      : %d", len(_FILTER_GRAMMAR_SEED))
    log.info("  intent_synonym      : %d", len(_INTENT_SYNONYM_SEED))

    if args.dry_run:
        log.info("--- SAMPLE PARAM_GRAMMAR ---")
        for p in _PARAM_GRAMMAR_SEED[:5]:
            log.info("  [PARAM] %s ← priority=%d",
                     p["parameter_type"], p["priority"])
        log.info("--- SAMPLE FILTER_GRAMMAR ---")
        for f in _FILTER_GRAMMAR_SEED[:5]:
            log.info("  [FILTER] %s ← priority=%d",
                     f["filter_key"], f["priority"])
        log.info("--- SAMPLE INTENT_SYNONYM ---")
        for s in _INTENT_SYNONYM_SEED[:5]:
            log.info("  [SYN] %r → %s (prio=%d)", s[0], s[1], s[2])
        log.info("(dry-run: tidak ada yang ditulis.)")
        return 0

    try:
        with pg_engine.begin() as conn:
            log.info("Perluas CHECK handler_method...")
            _alter_handler_method_check(conn)

            if args.reset:
                log.warning(
                    "Reset: TRUNCATE intent_trigger/intent_command/intent "
                    "+ DELETE parameter_grammar/filter_grammar."
                )
                conn.execute(text(
                    "TRUNCATE security.intent_trigger, "
                    "security.intent_command, security.intent "
                    "RESTART IDENTITY CASCADE"
                ))
                conn.execute(text("DELETE FROM security.parameter_grammar"))
                conn.execute(text("DELETE FROM security.filter_grammar"))

            log.info("Seed intent baseline...")
            for i in intents:
                conn.execute(_UPSERT_INTENT, {
                    "intent_key":    i["intent_key"],
                    "claude_schema": i["claude_schema"],
                    "command":       i["command"],
                    "description":   i["description"],
                })

            log.info("Seed intent_command baseline...")
            for (intent_key, handler_class, handler_method, permission) in commands:
                conn.execute(_UPSERT_COMMAND, {
                    "intent_key":      intent_key,
                    "handler_class":   handler_class,
                    "handler_method":  handler_method,
                    "permission_code": permission,
                    "extra_kwargs":    json.dumps({}),
                })

            log.info("Seed intent_trigger...")
            for t in triggers:
                conn.execute(_UPSERT_TRIGGER, {
                    "keyword":     t["keyword"],
                    "intent_keys": t["intent_keys"],
                })

            log.info("Seed skenario (intent_command + parameter_grammar + "
                     "filter_grammar + intent_synonym)...")
            n_extra = _seed_extra_commands(conn)
            n_param = _seed_parameter_grammar(conn)
            n_filter = _seed_filter_grammar(conn)
            n_syn = _seed_intent_synonym(conn)

        try:
            from src.services.intent_registry import reset_registry
            reset_registry()
            log.info("IntentRegistry cache di-reset.")
        except Exception as exc:  # noqa: BLE001
            log.warning("Gagal reset IntentRegistry cache: %s", exc)

        log.info(
            "Seed selesai — %d intent, %d command baseline, %d trigger, "
            "%d command skenario, %d parameter_grammar, %d filter_grammar, "
            "%d intent_synonym.",
            len(intents), len(commands), len(triggers),
            n_extra, n_param, n_filter, n_syn,
        )
        return 0
    except Exception as exc:
        log.exception("Seed GAGAL: %s", exc)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
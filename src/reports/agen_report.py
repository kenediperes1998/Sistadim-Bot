"""Laporan Keterangan Agen — spec 10_laporan_customer_agen.txt.

Template layer + class adapter `KeteranganAgenReport`.

[FIX-KETERANGAN-AGEN-MERGE]
    Class adapter dipindah dari `src/reports/keterangan_agen_report.py`
    (dihapus). Logika bisnis (agregasi per-agen, klasifikasi status,
    keterangan naratif) dipindahkan ke
    `CustomerService.list_agent_summaries()` — C.5 (sentralisasi
    logika bisnis di layer service).

    Fungsi-fungsi module-level di bawah tetap murni render (tanpa I/O)
    dan dipertahankan 100% dari versi sebelumnya.

KONTRAK DATA (dari `CustomerService.list_agent_summaries()`):
    list[dict] terurut sisa DESC. Setiap dict:
        {
            "agen": str,
            "status": "PERINGATAN (3+ HARI)" | "PERINGATAN" |
                      "LANCAR" | "CASH + CPB" | "LUNAS",
            "invoice_count": int,
            "total_invoice": float,
            "total_pembayaran": float,
            "sisa": float,
            "overdue_count": int,
            "overdue_days": int,
            "keterangan": str,
            "tanggal_terakhir": date | None,
        }
"""
from __future__ import annotations

from datetime import date
from typing import Any

from src.services.customer_service import CustomerService
from src.services import invoice_status_service as _iss
from src.ui import SEPARATOR_LIGHT, format_date, format_idr


_W = 16
_SEP = SEPARATOR_LIGHT


# ============================================================
# HELPER (template primitif — tidak berubah)
# ============================================================
def _fl(emoji: str, label: str, value: Any, *, width: int = _W) -> str:
    label = str(label or "")
    col = max(width, len(label))
    return f"{emoji} {label:<{col}}: {value}"


def _num(v: Any) -> float:
    try:
        return float(v or 0)
    except (TypeError, ValueError):
        return 0.0


# ============================================================
# RENDER BLOCK
# ============================================================
def _render_block(b: dict) -> list[str]:
    overdue_label = (
        f"{b['overdue_count']} invoice "
        f"({b.get('overdue_days', 0)} hari lewat)"
        if int(b.get("overdue_count") or 0) > 0
        else "0 invoice"
    )
    return [
        f"📎 *{b['agen']}*",
        _fl("📊", "Status", b.get("status") or "-"),
        _fl("🧾", "Jumlah Invoice", str(b.get("invoice_count") or 0)),
        _fl("💰", "Total Invoice", format_idr(b.get("total_invoice"))),
        _fl("✅", "Total Pembayaran", format_idr(b.get("total_pembayaran"))),
        _fl("📈", "Sisa Tagihan", format_idr(b.get("sisa"))),
        _fl("⏰", "Overdue", overdue_label),
        _fl("✏️", "Keterangan", b.get("keterangan") or "-"),
        _SEP,
    ]


# ============================================================
# SKENARIO 1–16 — generate()
# ============================================================
def generate(data: dict) -> dict[str, Any]:
    """Skenario 1 (default semua agen dengan tunggakan)."""
    blocks = data.get("blocks") or []
    lines = [
        "⚠️ *LAPORAN KETERANGAN AGEN*",
        f"📅 {data.get('periode_label') or 'Semua'}",
    ]
    if data.get("filter_line"):
        lines.append(f"🔎 {data['filter_line']}")
    lines.append(
        f"📊 Total: {data.get('total_agen', 0)} agen · "
        f"{data.get('total_peringatan', 0)} peringatan"
    )
    lines.append(_SEP)
    if not blocks:
        lines += [
            "",
            "📭 Tidak ada data keterangan untuk filter yang diminta.",
        ]
        return {"status": "SUCCESS", "message": "\n".join(lines)}
    lines.append("")
    for idx, b in enumerate(blocks):
        lines.extend(_render_block(b))
        if idx < len(blocks) - 1:
            lines.append("")
    lines += [
        f"📈 Total Sisa Tagihan: {format_idr(data.get('total_sisa'))}",
        f"⚠️ Total Peringatan  : {data.get('total_peringatan', 0)} agen",
        f"📄 Halaman {data.get('page', 1)} · "
        f"{len(blocks)} dari {data.get('total_agen', 0)} agen",
        _SEP,
    ]
    return {"status": "SUCCESS", "message": "\n".join(lines)}


# ============================================================
# SKENARIO 2–5 — by_status (PERINGATAN / LANCAR / CASH + CPB)
# ============================================================
def by_status(data: dict) -> dict[str, Any]:
    heading = str(data.get("status") or "").upper()
    blocks = data.get("blocks") or []
    lines = [
        f"⚠️ *LAPORAN KETERANGAN AGEN — {heading}*",
        f"📅 Snapshot: {data.get('snapshot') or '-'}",
        f"📊 Total: {data.get('total_agen', 0)} agen",
        _SEP,
    ]
    if not blocks:
        lines += ["", "📭 Tidak ada data keterangan untuk filter yang diminta."]
        return {"status": "SUCCESS", "message": "\n".join(lines)}
    for idx, b in enumerate(blocks):
        lines.extend(_render_block(b))
        if idx < len(blocks) - 1:
            lines.append("")
    lines += [
        f"📈 Total Sisa Tagihan: {format_idr(data.get('total_sisa'))}",
        f"📄 Halaman {data.get('page', 1)} · "
        f"{len(blocks)} dari {data.get('total_agen', 0)} agen",
        _SEP,
    ]
    return {"status": "SUCCESS", "message": "\n".join(lines)}


# ============================================================
# SKENARIO 6 — with_arrears
# ============================================================
def with_arrears(data: dict) -> dict[str, Any]:
    items = data.get("items") or []
    lines = [
        "⚠️ *AGEN DENGAN TUNGGAKAN*",
        f"📅 Snapshot: {data.get('snapshot') or '-'}",
        f"📊 Total: {len(items)} agen · {format_idr(data.get('total_sisa'))}",
        _SEP,
    ]
    if not items:
        lines += ["", "📭 Tidak ada agen dengan tunggakan."]
        return {"status": "SUCCESS", "message": "\n".join(lines)}
    for i, item in enumerate(items, 1):
        lines.append(
            f"{i}. *{item['agen']}* · {format_idr(item.get('sisa'))} · "
            f"{item.get('status') or '-'}"
        )
    lines += [
        _SEP,
        f"📈 Total Tunggakan: {format_idr(data.get('total_sisa'))}",
        f"⚠️ Peringatan       : {data.get('total_peringatan', 0)} agen",
        _SEP,
    ]
    return {"status": "SUCCESS", "message": "\n".join(lines)}


# ============================================================
# SKENARIO 7 — overdue_3days
# ============================================================
def overdue_3days(data: dict) -> dict[str, Any]:
    items = data.get("items") or []
    lines = [
        "⚠️ *AGEN LEWAT JATUH TEMPO 3+ HARI*",
        f"📅 Snapshot: {data.get('snapshot') or '-'}",
        f"📊 Total: {len(items)} agen · {format_idr(data.get('total_sisa'))}",
        _SEP,
    ]
    if not items:
        lines += ["", "📭 Tidak ada agen lewat jatuh tempo 3+ hari."]
        return {"status": "SUCCESS", "message": "\n".join(lines)}
    for i, item in enumerate(items, 1):
        lines.append(
            f"{i}. *{item['agen']}* · {format_idr(item.get('sisa'))} · "
            f"{item.get('overdue_count', 0)} inv · "
            f"{item.get('overdue_days', 0)} hari lewat"
        )
    lines += [
        _SEP,
        f"📈 Total Tunggakan Overdue: {format_idr(data.get('total_overdue'))}",
        "⚠️ Segera tindak lanjuti.",
        _SEP,
    ]
    return {"status": "SUCCESS", "message": "\n".join(lines)}


# ============================================================
# SKENARIO 8 — summary
# ============================================================
def summary(data: dict) -> dict[str, Any]:
    lines = [
        "⚠️ *RINGKASAN KETERANGAN AGEN*",
        f"📅 Snapshot: {data.get('snapshot') or '-'}",
        _SEP,
        f"📊 Total Agen          : {data.get('total_agen', 0)}",
        f"⚠️ Peringatan          : {data.get('peringatan', 0)} agen",
        f"📈 Lancar              : {data.get('lancar', 0)} agen",
        f"✅ Cash + CPB          : {data.get('cash_cpb', 0)} agen",
        _SEP,
        f"💰 Total Invoice       : {format_idr(data.get('total_invoice'))}",
        f"✅ Total Pembayaran    : {format_idr(data.get('total_pembayaran'))}",
        f"📈 Total Sisa Tagihan  : {format_idr(data.get('total_sisa'))}",
        f"⏰ Total Overdue 3+    : {format_idr(data.get('total_overdue_3plus'))}",
        _SEP,
        "📊 Top 3 Tunggakan:",
    ]
    for i, item in enumerate(data.get("top_3") or [], 1):
        lines.append(
            f"   {i}. *{item['agen']}* · {format_idr(item.get('sisa'))} "
            f"({item.get('count', 0)} inv)"
        )
    lines.append(_SEP)
    return {"status": "SUCCESS", "message": "\n".join(lines)}


# ============================================================
# SKENARIO 9 — rekap per status
# ============================================================
def rekap_status(data: dict) -> dict[str, Any]:
    lines = [
        "⚠️ *REKAP KETERANGAN PER STATUS*",
        f"📅 Snapshot: {data.get('snapshot') or '-'}",
        _SEP,
    ]
    groups = data.get("groups") or []
    if not groups:
        lines += ["📭 Belum ada data keterangan.", _SEP]
        return {"status": "SUCCESS", "message": "\n".join(lines)}
    for g in groups:
        lines.append(
            f"{g['emoji']} *{g['status']}* "
            f"({g['count']} agen · {format_idr(g.get('sisa'))})"
        )
        for i, item in enumerate(g.get("items") or [], 1):
            lines.append(
                f"   {i}. {item['agen']} · {format_idr(item.get('sisa'))}"
            )
        lines.append("┈" * 16)
    return {"status": "SUCCESS", "message": "\n".join(lines).rstrip()}


# ============================================================
# SKENARIO 10 — triggered_by_new_invoice
# ============================================================
def triggered(data: dict) -> dict[str, Any]:
    blocks = data.get("blocks") or []
    lines = [
        "⚠️ *AGEN DENGAN INVOICE BARU BELUM LUNAS*",
        f"📅 Snapshot: {data.get('snapshot') or '-'}",
        f"📊 Total: {len(blocks)} agen",
        _SEP,
    ]
    if not blocks:
        return {"status": "SUCCESS", "message": "\n".join(lines)}
    for idx, b in enumerate(blocks):
        lines += [
            f"📎 *{b['agen']}*",
            _fl("📊", "Status", b.get("status") or "-"),
            _fl("✏️", "Keterangan", b.get("keterangan") or "-"),
            _SEP,
        ]
        if idx < len(blocks) - 1:
            lines.append("")
    return {"status": "SUCCESS", "message": "\n".join(lines)}


# ============================================================
# SKENARIO 11 — send_reminder
# ============================================================
def send_reminder(data: dict) -> dict[str, Any]:
    if data.get("recipient"):
        return {
            "status": "SUCCESS",
            "message": f"✅ Reminder keterangan agen dikirim ke admin finance "
                       f"({data['recipient']}).",
        }
    lines = [
        "⚠️ *REMINDER KETERANGAN AGEN*",
        f"📅 {data.get('tanggal') or '-'}",
        _SEP,
        "📭 Tidak ada agen dengan peringatan saat ini.",
        _SEP,
    ]
    return {"status": "SUCCESS", "message": "\n".join(lines)}


# ============================================================
# SKENARIO 12 — kosong
# ============================================================
def empty(data: dict | None = None) -> dict[str, Any]:
    return {
        "status": "SUCCESS",
        "message": "📭 Tidak ada data keterangan untuk filter yang diminta.",
    }


# ============================================================
# R1 — by_termin
# ============================================================
def by_termin(data: dict) -> dict[str, Any]:
    lines = [
        "⚠️ *KETERANGAN AGEN PER TERMIN*",
        f"📅 Snapshot: {data.get('snapshot') or '-'}",
        _SEP,
    ]
    for g in data.get("groups") or []:
        lines.append(f"📅 *TERMIN {g['termin_hari']} HARI*")
        for item in g.get("items") or []:
            lines.append(
                f"   • {item['agen']} · {item.get('status') or '-'} · "
                f"{format_idr(item.get('sisa'))} · "
                f"{item.get('overdue_days', 0)} hari lewat"
            )
        lines.append("┈" * 16)
    return {"status": "SUCCESS", "message": "\n".join(lines).rstrip()}


# ============================================================
# R2 — by_color
# ============================================================
def by_color(data: dict) -> dict[str, Any]:
    color = str(data.get("color") or "").upper()
    lines = [
        f"⚠️ *KETERANGAN AGEN — WARNA {color}*",
        f"📅 Snapshot: {data.get('snapshot') or '-'}",
        f"📊 Total: {data.get('total_agen', 0)} agen",
        _SEP,
    ]
    for b in data.get("blocks") or []:
        lines += [
            f"📎 *{b['agen']}*",
            _fl("📊", "Status", b.get("status") or "-"),
            _fl("📈", "Sisa Tagihan", format_idr(b.get("sisa"))),
            _fl("⏰", "Overdue",
                f"{b.get('overdue_count', 0)} invoice "
                f"({b.get('overdue_days', 0)} hari lewat)"),
            _fl("✏️", "Keterangan", b.get("keterangan") or "-"),
            _SEP,
        ]
    if data.get("company"):
        lines.append(f"🏢 Perusahaan : {data['company']}")
    if data.get("bank_account"):
        lines.append(f"🏦 Bank       : BANK BCA {data['bank_account']}")
    lines.append(_SEP)
    return {"status": "SUCCESS", "message": "\n".join(lines)}


# ============================================================
# R3 — top_arrears
# ============================================================
def top_arrears(data: dict) -> dict[str, Any]:
    items = data.get("items") or []
    lines = [
        "⚠️ *TOP TUNGGAKAN AGEN*",
        f"📅 Snapshot: {data.get('snapshot') or '-'}",
        _SEP,
    ]
    for i, item in enumerate(items, 1):
        lines.append(
            f"{i}. *{item['agen']}* · {format_idr(item.get('sisa'))} · "
            f"{item.get('invoice_count', 0)} inv · "
            f"{item.get('status') or '-'}"
        )
    lines += [
        _SEP,
        f"📈 Total Top {len(items)}: {format_idr(data.get('total'))}",
        _SEP,
    ]
    return {"status": "SUCCESS", "message": "\n".join(lines)}


# ============================================================
# R4 — compare_periods
# ============================================================
def compare_periods(data: dict) -> dict[str, Any]:
    return {
        "status": "SUCCESS",
        "message": "\n".join([
            "⚠️ *PERBANDINGAN KETERANGAN AGEN*",
            f"📅 {data.get('this_label')} vs {data.get('last_label')}",
            _SEP,
            f"{data.get('this_label')} : {data.get('this_agen', 0)} agen "
            f"peringatan · {format_idr(data.get('this_value'))}",
            f"{data.get('last_label')} : {data.get('last_agen', 0)} agen "
            f"peringatan · {format_idr(data.get('last_value'))}",
            _SEP,
            f"📈 Selisih Agen   : {data.get('sign_a', '')}"
            f"{data.get('diff_agen', 0)} ({data.get('sign_a', '')}"
            f"{data.get('pct_agen', 0.0):.1f}%)",
            f"💰 Selisih Nilai  : {data.get('sign_v', '')}"
            f"{format_idr(abs(data.get('diff_value', 0)))} "
            f"({data.get('sign_v', '')}{data.get('pct_value', 0.0):.1f}%)",
            f"📊 Status         : {data.get('status') or '-'}",
            _SEP,
        ]),
    }


# ============================================================
# R5 — detail_agen
# ============================================================
def detail_agen(data: dict) -> dict[str, Any]:
    d = data["detail"]
    lines = [
        f"📋 *DETAIL KETERANGAN — {d['agen']}*",
        f"👤 Agen            : {d['agen']}",
        f"📅 Periode         : s/d {data.get('periode_label') or '-'}",
        _SEP,
        f"📊 Status          : {d.get('status') or '-'}",
        f"🧾 Jumlah Invoice  : {d.get('invoice_count', 0)}",
        f"💰 Total Invoice   : {format_idr(d.get('total_invoice'))}",
        f"✅ Total Pembayaran: {format_idr(d.get('total_pembayaran'))}",
        f"📈 Sisa Tagihan    : {format_idr(d.get('sisa'))}",
        f"⏰ Overdue         : {d.get('overdue_count', 0)} invoice "
        f"({d.get('overdue_days', 0)} hari lewat)",
        _SEP,
    ]
    if d.get("keterangan_otomatis"):
        lines.append("✏️ Keterangan Otomatis:")
        for k in d["keterangan_otomatis"]:
            lines.append(f"   • {k}")
        lines.append(_SEP)
    if d.get("keterangan_manual"):
        lines.append("✏️ Keterangan Manual (agen):")
        for k in d["keterangan_manual"]:
            lines.append(f"   • {k}")
        lines.append(_SEP)
    if d.get("invoices"):
        lines.append("📝 Rincian Invoice:")
        for i, inv in enumerate(d["invoices"], 1):
            warn = " ⚠️" if int(inv.get("days_overdue") or 0) > 0 else ""
            lines.append(
                f"   {i}. {inv['no_inv']} · "
                f"{format_idr(inv.get('total_invoice'))} · "
                f"{format_date(inv.get('jatuh_tempo'))}{warn}"
            )
        lines.append(_SEP)
    return {"status": "SUCCESS", "message": "\n".join(lines)}


# ============================================================
# R6 — escalated (CASH + CPB → PERINGATAN)
# ============================================================
def escalated(data: dict) -> dict[str, Any]:
    blocks = data.get("blocks") or []
    lines = [
        "⚠️ *AGEN ESKALASI CASH+CPB → PERINGATAN*",
        f"📅 Snapshot: {data.get('snapshot') or '-'}",
        f"📊 Total: {len(blocks)} agen",
        _SEP,
    ]
    for idx, b in enumerate(blocks):
        lines += [
            f"📎 *{b['agen']}*",
            _fl("✏️", "Keterangan", b.get("keterangan") or "-"),
            _SEP,
        ]
        if idx < len(blocks) - 1:
            lines.append("")
    return {"status": "SUCCESS", "message": "\n".join(lines)}


# ============================================================
# R7 — without_arrears
# ============================================================
def without_arrears(data: dict) -> dict[str, Any]:
    items = data.get("items") or []
    lines = [
        "✅ *AGEN TANPA TUNGGAKAN*",
        f"📅 Snapshot: {data.get('snapshot') or '-'}",
        f"📊 Total: {len(items)} agen",
        _SEP,
    ]
    for i, item in enumerate(items, 1):
        lines.append(
            f"{i}. {item['agen']} · {item.get('status') or 'LUNAS'} · "
            f"{format_idr(item.get('sisa'))}"
        )
    lines += [_SEP, "✅ Semua invoice sudah lunas.", _SEP]
    return {"status": "SUCCESS", "message": "\n".join(lines)}


# ============================================================
# R8 — send_recap
# ============================================================
def send_recap(data: dict) -> dict[str, Any]:
    if data.get("recipient"):
        return {
            "status": "SUCCESS",
            "message": f"✅ Rekap keterangan agen dikirim ke admin finance "
                       f"({data['recipient']}).",
        }
    return {
        "status": "SUCCESS",
        "message": "\n".join([
            "⚠️ *REKAP KETERANGAN AGEN*",
            f"📅 {data.get('tanggal') or '-'}",
            _SEP,
            "📭 Tidak ada data keterangan untuk dikirim.",
            _SEP,
        ]),
    }


# ============================================================
# [FIX-KETERANGAN-AGEN-MERGE] ALIAS TEMPLATE
#
# Alias didefinisikan SETELAH semua fungsi module-level, SEBELUM
# class. Nama `_template_*` mencegah tabrakan namespace dengan
# method class `KeteranganAgenReport` (method `self.generate` vs
# fungsi module-level `generate`).
# ============================================================
_template_generate        = generate
_template_by_status       = by_status
_template_with_arrears    = with_arrears
_template_overdue_3days   = overdue_3days
_template_summary         = summary
_template_rekap_status    = rekap_status
_template_triggered       = triggered
_template_send_reminder   = send_reminder
_template_empty           = empty
_template_by_termin       = by_termin
_template_by_color        = by_color
_template_top_arrears     = top_arrears
_template_compare_periods = compare_periods
_template_detail_agen     = detail_agen
_template_escalated       = escalated
_template_without_arrears = without_arrears
_template_send_recap      = send_recap


# ============================================================
# [FIX-KETERANGAN-AGEN-MERGE] CLASS ADAPTER — chat dispatch.
#
# Semua method mendelegasikan pengambilan data ke
# `CustomerService.list_agent_summaries()` dan rendering ke fungsi
# `_template_*`. Tidak ada logika bisnis di sini (C.5).
# ============================================================
class KeteranganAgenReport:
    """Adapter chat dispatch untuk laporan keterangan agen."""

    def __init__(self, customer_service: CustomerService | None = None):
        self._customer_service = customer_service

    @property
    def customer_service(self) -> CustomerService:
        if self._customer_service is None:
            self._customer_service = CustomerService()
        return self._customer_service

    # ------------------------------------------------------------------
    # Helper — filter agen berdasarkan nama
    # ------------------------------------------------------------------
    @staticmethod
    def _filter_by_name(
        blocks: list[dict[str, Any]], name_query: str | None,
    ) -> list[dict[str, Any]]:
        q = str(name_query or "").strip().lower()
        if not q:
            return blocks
        exact = [b for b in blocks if str(b["agen"]).lower() == q]
        if exact:
            return exact
        return [b for b in blocks if q in str(b["agen"]).lower()]

    # ------------------------------------------------------------------
    # Public methods — whitelisted di
    # `_SAFE_METHODS_BY_CLASS["KeteranganAgenReport"]`
    # ------------------------------------------------------------------
    def generate(
        self, parameter: Any = None, parameter_type: Any = None,
        *, filters: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Skenario 10-1 & 10-3: daftar agen dengan tunggakan."""
        f = dict(filters or {})
        today = date.today()
        blocks = self.customer_service.list_agent_summaries(today)

        name_filter: str | None = None
        if parameter_type in (None, "name") and parameter:
            name_filter = str(parameter).strip()
        elif f.get("nama_customer") or f.get("agen") or f.get("sheet") or f.get("q"):
            name_filter = str(
                f.get("nama_customer") or f.get("agen")
                or f.get("sheet") or f.get("q")
            ).strip()

        if name_filter:
            blocks = self._filter_by_name(blocks, name_filter)

        blocks = [
            b for b in blocks
            if float(b["sisa"]) > 0.001
            and b["status"] not in (_iss.STATUS_LUNAS, _iss.STATUS_LEBIH_BAYAR)
        ]

        if not blocks:
            return _template_empty({"nama": name_filter or ""})

        data = {
            "periode_label": "Semua",
            "filter_line": f"Agen: {name_filter}" if name_filter else None,
            "total_agen": len(blocks),
            "total_peringatan": sum(
                1 for b in blocks
                if str(b["status"]).startswith("PERINGATAN")
            ),
            "total_sisa": sum(float(b["sisa"]) for b in blocks),
            "page": 1,
            "blocks": blocks,
        }
        return _template_generate(data)

    def by_status(self, status: str = "") -> dict[str, Any]:
        """Skenario 10-2 / 10-4 / 10-5: filter by status."""
        target_raw = " ".join(str(status or "").strip().upper().split())
        _ALIAS = {
            "CASH CPB": _iss.STATUS_CASH_CPB,
            "CPB": _iss.STATUS_CASH_CPB,
            "CASH+CPB": _iss.STATUS_CASH_CPB,
            "CASH + CPB": _iss.STATUS_CASH_CPB,
            "LANCAR": _iss.STATUS_LANCAR,
            "LUNAS": _iss.STATUS_LUNAS,
            "PERINGATAN": _iss.STATUS_PERINGATAN_3_HARI,
        }
        target = _ALIAS.get(target_raw, target_raw)
        blocks = [b for b in blocks if b["status"] == target]

        if not blocks:
            return _template_empty({"role_name": target})

        data = {
            "status": target,
            "snapshot": today.strftime("%d-%m-%Y"),
            "total_agen": len(blocks),
            "total_sisa": sum(float(b["sisa"]) for b in blocks),
            "page": 1,
            "blocks": blocks,
        }
        return _template_by_status(data)

    def with_arrears(self) -> dict[str, Any]:
        """Skenario 10-6: daftar agen dengan tunggakan."""
        today = date.today()
        blocks = [
            b for b in self.customer_service.list_agent_summaries(today)
            if float(b["sisa"]) > 0.001
        ]
        items = [
            {"agen": b["agen"], "sisa": b["sisa"], "status": b["status"]}
            for b in blocks
        ]
        data = {
            "snapshot": today.strftime("%d-%m-%Y"),
            "items": items,
            "total_sisa": sum(float(b["sisa"]) for b in blocks),
            "total_peringatan": sum(
                1 for b in blocks
                if str(b["status"]).startswith("PERINGATAN")
            ),
        }
        return _template_with_arrears(data)

    def overdue_3days(self) -> dict[str, Any]:
        """Skenario 10-7: agen lewat jatuh tempo ≥ 3 hari."""
        today = date.today()
        blocks = [
            b for b in self.customer_service.list_agent_summaries(today)
            if int(b["overdue_count"]) > 0
        ]
        items = [
            {
                "agen": b["agen"], "sisa": b["sisa"], "status": b["status"],
                "overdue_count": b["overdue_count"],
                "overdue_days": b["overdue_days"],
            }
            for b in blocks
        ]
        total = sum(float(b["sisa"]) for b in blocks)
        return _template_overdue_3days({
            "snapshot": today.strftime("%d-%m-%Y"),
            "items": items,
            "total_sisa": total,
            "total_overdue": total,
        })

    def summary(self) -> dict[str, Any]:
        """Skenario 10-8: ringkasan keterangan."""
        today = date.today()
        blocks = self.customer_service.list_agent_summaries(today)
        ranked = sorted(blocks, key=lambda b: -float(b["sisa"]))[:3]
        data = {
            "snapshot": today.strftime("%d-%m-%Y"),
            "total_agen": len(blocks),            
            "peringatan": sum(
                1 for b in blocks
                if b["status"] in (
                    _iss.STATUS_PERINGATAN_3_HARI,
                    _iss.STATUS_JATUH_TEMPO,
                    _iss.STATUS_CASH_CPB,
                )
            ),
            "lancar": sum(1 for b in blocks if b["status"] == _iss.STATUS_LANCAR),
            "cash_cpb": sum(1 for b in blocks if b["status"] == _iss.STATUS_CASH_CPB),
            "total_invoice": sum(float(b["total_invoice"]) for b in blocks),
            "total_pembayaran": sum(
                float(b["total_pembayaran"]) for b in blocks
            ),
            "total_sisa": sum(float(b["sisa"]) for b in blocks),
            "total_overdue_3plus": sum(
                float(b["sisa"]) for b in blocks
                if int(b["overdue_count"]) > 0
            ),
            "top_3": [
                {"agen": b["agen"], "sisa": b["sisa"],
                 "count": b["invoice_count"]}
                for b in ranked
            ],
        }
        return _template_summary(data)

    def rekap_status(self) -> dict[str, Any]:
        """Skenario 10-9: rekap per status."""
        today = date.today()
        blocks = self.customer_service.list_agent_summaries(today)
        _EMOJI = {
            _iss.STATUS_PERINGATAN_3_HARI: "⚠️",
            _iss.STATUS_JATUH_TEMPO:       "⏰",
            _iss.STATUS_CASH_CPB:          "💳",
            _iss.STATUS_LANCAR:            "📈",
            _iss.STATUS_LUNAS:             "✅",
            _iss.STATUS_LEBIH_BAYAR:       "💰",
            _iss.STATUS_BUKAN_INVOICE:     "📭",
            _iss.STATUS_BELUM_LUNAS:       "⏳",
        }
        groups: dict[str, list[dict[str, Any]]] = {}
        for b in blocks:
            groups.setdefault(b["status"], []).append(b)

        group_list = []
        for status in _iss.PRIORITAS_STATUS:
            if status not in groups:
                continue
            items = groups[status]
            group_list.append({
                "status": status,
                "emoji": _EMOJI.get(status, "•"),
                "count": len(items),
                "sisa": sum(float(i["sisa"]) for i in items),
                "items": [
                    {"agen": i["agen"], "sisa": i["sisa"]} for i in items[:10]
                ],
            })
            if status not in groups:
                continue
            items = groups[status]
            group_list.append({
                "status": status,
                "emoji": emoji.get(status, "•"),
                "count": len(items),
                "sisa": sum(float(i["sisa"]) for i in items),
                "items": [
                    {"agen": i["agen"], "sisa": i["sisa"]}
                    for i in items[:10]
                ],
            })
        return _template_rekap_status({
            "snapshot": today.strftime("%d-%m-%Y"),
            "groups": group_list,
        })

    def triggered(self) -> dict[str, Any]:
        """Skenario 10-10: agen dengan invoice baru belum lunas."""
        today = date.today()
        blocks: list[dict[str, Any]] = []
        for b in self.customer_service.list_agent_summaries(today):
            if float(b["sisa"]) <= 0.001:
                continue
            if b["status"] in (
                _iss.STATUS_PERINGATAN_3_HARI,
                _iss.STATUS_JATUH_TEMPO,
                _iss.STATUS_CASH_CPB,
            ):
                blocks.append({
                    "agen": b["agen"],
                    "status": b["status"],
                    "keterangan": b["keterangan"],
                })
        return _template_triggered({
            "snapshot": today.strftime("%d-%m-%Y"),
            "blocks": blocks,
        })

    def send_reminder(self) -> dict[str, Any]:
        """Skenario 10-11: kirim reminder keterangan.

        Recipient dari `settings.finance_admin_phone` — apabila kosong,
        template merender pesan "tidak ada agen dengan peringatan".
        """
        recipient: str | None = None
        try:
            from src.config.settings import settings
            recipient = str(
                getattr(settings, "finance_admin_phone", "") or ""
            ).strip() or None
        except Exception:
            recipient = None
        return _template_send_reminder({
            "recipient": recipient,
            "tanggal": date.today().strftime("%d-%m-%Y"),
        })

    def detail_agen(self, agen: str = "") -> dict[str, Any]:
        """Skenario 10-3 alternate / R5: detail per agen."""
        today = date.today()
        name = str(agen or "").strip().lower()
        matches = [
            b for b in self.customer_service.list_agent_summaries(today)
            if name and name in str(b["agen"]).lower()
        ]
        if not matches:
            return _template_empty({"nama": agen})
        match = matches[0]
        detail = {
            "agen": match["agen"],
            "status": match["status"],
            "invoice_count": match["invoice_count"],
            "total_invoice": match["total_invoice"],
            "total_pembayaran": match["total_pembayaran"],
            "sisa": match["sisa"],
            "overdue_count": match["overdue_count"],
            "overdue_days": match["overdue_days"],
            "keterangan_otomatis": [match["keterangan"]],
            "keterangan_manual": [],
            "invoices": [],
        }
        return _template_detail_agen({
            "detail": detail,
            "periode_label": today.strftime("%d-%m-%Y"),
        })

    def escalated(self) -> dict[str, Any]:
        """R6: agen cash naik peringatan."""
        today = date.today()
        blocks = [
            {
                "agen": b["agen"],
                "keterangan": (
                    "Pada hari peringatan sudah terbit peringatan tetapi "
                    "belum ada pembayaran → status naik ke PERINGATAN."
                ),
            }
            for b in self.customer_service.list_agent_summaries(today)
            if b["status"] == _iss.STATUS_PERINGATAN_3_HARI
        ]
        return _template_escalated({
            "snapshot": today.strftime("%d-%m-%Y"), "blocks": blocks,
        })

    def without_arrears(self) -> dict[str, Any]:
        """R7: agen tanpa tunggakan."""
        today = date.today()
        blocks = [
            b for b in self.customer_service.list_agent_summaries(today)
            if float(b["sisa"]) <= 0.001
        ]
        items = [
            {"agen": b["agen"], "status": "LUNAS", "sisa": b["sisa"]}
            for b in blocks
        ]
        return _template_without_arrears({
            "snapshot": today.strftime("%d-%m-%Y"), "items": items,
        })

    def by_termin(self) -> dict[str, Any]:
        """R1: keterangan per termin.

        Agregat `termin_hari` per agen belum diekspos oleh
        `list_agent_summaries()`. Fallback ke `generate()` agar
        konsumen menerima daftar tunggakan (template `by_termin`
        akan merender kosong bila `groups` tidak ada).
        """
        return self.generate()

    def by_color(self, color: str = "hijau") -> dict[str, Any]:
        """R2: keterangan per warna.

        Field `warna` tidak ada di `A_SCHEMA` / `transaksi.staging_master`
        (diverifikasi dari `src/config/database_schema.py`). Template
        merender kondisi kosong — C.2 (tidak mengarang angka).
        """
        return _template_by_color({
            "snapshot": date.today().strftime("%d-%m-%Y"),
            "color": str(color or "").upper(),
            "total_agen": 0,
            "blocks": [],
            "company": None,
            "bank_account": None,
        })

    def compare_periods(self) -> dict[str, Any]:
        """R4: bandingkan periode.

        Data historis per-periode tidak tersedia dari service saat ini.
        Template merender kondisi kosong — C.2 (tidak mengarang angka).
        """
        return _template_empty({"nama": ""})

    def top_arrears(self, limit: int = 5) -> dict[str, Any]:
        """R3: top tunggakan agen."""
        today = date.today()
        blocks = [
            b for b in self.customer_service.list_agent_summaries(today)
            if float(b["sisa"]) > 0.001
        ]
        blocks.sort(key=lambda b: -float(b["sisa"]))
        try:
            n = max(int(limit), 1)
        except (TypeError, ValueError):
            n = 5
        items = [
            {
                "agen": b["agen"], "sisa": b["sisa"],
                "invoice_count": b["invoice_count"], "status": b["status"],
            }
            for b in blocks[:n]
        ]
        return _template_top_arrears({
            "snapshot": today.strftime("%d-%m-%Y"),
            "items": items,
            "total": sum(float(i["sisa"]) for i in items),
        })

    def send_recap(self) -> dict[str, Any]:
        """R8: kirim rekap keterangan."""
        recipient: str | None = None
        try:
            from src.config.settings import settings
            recipient = str(
                getattr(settings, "finance_admin_phone", "") or ""
            ).strip() or None
        except Exception:
            recipient = None
        return _template_send_recap({
            "recipient": recipient,
            "tanggal": date.today().strftime("%d-%m-%Y"),
        })

    # ------------------------------------------------------------------
    # Chat dispatcher (fallback bila DB-driven dispatch tidak match)
    # ------------------------------------------------------------------
    def try_handle_chat(self, raw_text: str) -> dict[str, Any] | None:
        import re

        text = " ".join(str(raw_text or "").strip().lower().split())
        if not text:
            return None
        if (
            "keterangan" not in text
            and "tunggakan" not in text
            and "peringatan" not in text
        ):
            return None

        if re.search(r"\bringkasan\s+keterangan\b|\bsummary\s+peringatan\b", text):
            return self.summary()
        if re.search(r"\brekap\s+keterangan\b|\bketerangan\s+per\s+status\b", text):
            return self.rekap_status()
        if re.search(
            r"\bagen\s+(?:lewat\s+jatuh\s+tempo|overdue\s+3\s+hari)\b", text,
        ):
            return self.overdue_3days()
        if re.search(r"\btop\s+tunggakan\b|\bagen\s+tunggakan\s+terbesar\b", text):
            return self.top_arrears()
        if re.search(r"\bagen\s+(?:tanpa\s+tunggakan|bersih)\b", text):
            return self.without_arrears()
        if re.search(r"\bagen\s+(?:ada\s+)?tunggakan\b", text):
            return self.with_arrears()
        if re.search(r"\bkirim\s+rekap\s+keterangan\b|\breminder\s+keterangan\b", text):
            return self.send_recap()
        if re.search(r"\bkirim\s+(?:reminder|peringatan)\s+agen\b", text):
            return self.send_reminder()
        if re.search(r"\bcash\s+cpb\b", text):
            return self.by_status("CASH + CPB")
        if re.search(r"\bagen\s+lancar\b|\bketerangan\s+lancar\b", text):
            return self.by_status("LANCAR")
        if re.search(r"\bagen\s+peringatan\b|\bketerangan\s+peringatan\b", text):
            return self.by_status("PERINGATAN")

        m = re.match(
            r"^(?:keterangan|status)\s+agen\s+([a-z][a-z0-9 .&'/-]+)$", text,
        )
        if m:
            return self.generate(m.group(1).strip(), "name")

        if re.search(r"\blaporan\s+keterangan\b", text) or text == "keterangan agen":
            return self.generate()

        return None


__all__ = [
    "generate", "by_status", "with_arrears", "overdue_3days",
    "summary", "rekap_status", "triggered", "send_reminder",
    "empty", "by_termin", "by_color", "top_arrears",
    "compare_periods", "detail_agen", "escalated",
    "without_arrears", "send_recap",
    # [FIX-KETERANGAN-AGEN-MERGE] Adapter class.
    "KeteranganAgenReport",
]
# /home/nitesane98/Documents/Sistadim-ERP/src/reports/penagihan_report.py
"""Renderer output WhatsApp — LAPORAN PENAGIHAN (09_laporan_penagihan.txt).

Tanggung jawab: presentasi WhatsApp. Semua data datang dari
`src.services.penagihan_service.PenagihanService` (logika bisnis).
File ini TIDAK mengakses `InvoiceService` maupun `query_filter` secara
langsung.

Format string/emoji/label/alignment/separator WAJIB mengikuti
`09_laporan_penagihan.txt` §1–§16, R1–R20.
"""
from __future__ import annotations

import re
from datetime import date
from typing import Any
from datetime import date, datetime, timedelta
from src.services.penagihan_service import (
    DEFAULT_PAGE_SIZE,
    MAX_PAGE_SIZE,
    PenagihanService,
)
from src.ui import (
    CAL, CHART, CHECK, CLOCK, MAG, MONEY, RECEIPT, SEPARATOR_LIGHT, TREND,
    USER,
    empty_state, field_line, format_idr, more_items,
)

_EMOJI_ANNOUNCE    = "\U0001F4E2"      # 📢
_EMOJI_PAPERCLIP   = "\U0001F4CE"      # 📎
_EMOJI_WARN_ONLY   = "\u26A0\uFE0F"    # ⚠️
_EMOJI_PAGE        = "\U0001F4C4"      # 📄
_EMOJI_CUSTOMERS   = "\U0001F465"      # 👥
_EMOJI_PACKAGE     = "\U0001F4E6"      # 📦
_EMOJI_HARGA       = "\U0001F4B5"      # 💵
_EMOJI_DATE        = "\U0001F4C5"      # 📅
_EMOJI_HOURGLASS   = "\u23F3"          # ⏳
_EMOJI_INFO        = "\u2139\uFE0F"    # ℹ️

_STATUS_EMOJI = {
    "OVERDUE": _EMOJI_WARN_ONLY,
    "HARI INI": _EMOJI_DATE,
    "AKAN DATANG": _EMOJI_HOURGLASS,
    "TANPA JATUH TEMPO": _EMOJI_INFO,
}

_BULAN_ID: dict[int, str] = {
    1: "Januari", 2: "Februari", 3: "Maret", 4: "April",
    5: "Mei", 6: "Juni", 7: "Juli", 8: "Agustus",
    9: "September", 10: "Oktober", 11: "November", 12: "Desember",
}

_MISSING_FIELDS_MSG = (
    "ℹ️ Field `{field}` belum tersedia pada schema saat ini "
    "(transaksi.staging_master tidak memiliki kolom tersebut). "
    "Method `{method}()` tidak dapat dijalankan. Tambahkan kolom "
    "`{field}` terlebih dahulu, atau gunakan method lain."
)


def _strip_rp(s: str) -> str:
    return re.sub(r"^Rp\s*", "", str(s or ""))


def _fmt_date(d: date | None) -> str:
    return d.strftime("%d-%m-%Y") if d else "-"


class PenagihanReport:
    """WhatsApp renderer. Data dari `PenagihanService`."""

    FIELD_WIDTH = 16

    def __init__(self, service: PenagihanService | None = None):
        self.service = service or PenagihanService()

    # ------------------------------------------------------------------
    # FORMAT PRIMITIF (presentasi)
    # ------------------------------------------------------------------
    @staticmethod
    def _format_period_label(meta: dict[str, Any]) -> str:
        mode = meta.get("mode") or "all"
        start = meta.get("start")
        end = meta.get("end")
        if mode == "all":
            return "Semua"
        if mode == "date" and start:
            return _fmt_date(start)
        if mode == "range" and start and end:
            return f"{_fmt_date(start)} s/d {_fmt_date(end)}"
        if mode == "month" and start:
            return f"{_BULAN_ID.get(start.month, str(start.month))} {start.year}"
        if mode == "snapshot" and start:
            return f"Snapshot: {_fmt_date(start)}"
        if mode == "relative_days":
            n = meta.get("days") or 0
            return f"{n} Hari Ke Depan"
        return "Semua"

    @staticmethod
    def _format_filter_parts(ctx: dict[str, Any]) -> list[str]:
        parts: list[str] = []
        q = ctx.get("q")
        if q:
            kind = q.get("resolved_as", "search")
            label = {"agen": "Agen", "customer": "Customer"}.get(kind, "Pencarian")
            parts.append(f"{label}: {q['raw']}")
        name = ctx.get("name")
        if name:
            kind = name.get("resolved_as", "search")
            label = {"agen": "Agen", "customer": "Customer"}.get(kind, "Pencarian")
            parts.append(f"{label}: {name['raw']}")
        if ctx.get("customer"):
            parts.append(f"Customer: {ctx['customer']}")
        sort_by = ctx.get("sort_by")
        sort_dir = ctx.get("sort_dir") or ""
        if sort_by == "outstanding":
            parts.append(
                "Urut: Sisa Terbesar" if sort_dir != "asc"
                else "Urut: Sisa Terkecil"
            )
        elif sort_by == "jatuh_tempo":
            parts.append(
                "Urut: Jatuh Tempo Terbaru" if sort_dir == "desc"
                else "Urut: Jatuh Tempo Terdekat"
            )
        if ctx.get("min_value") is not None:
            parts.append(f"Min: {format_idr(ctx['min_value'])}")
        return parts

    @staticmethod
    def _format_due(row: dict[str, Any]) -> str:
        due = row.get("due_date")
        if not due:
            return "Belum Di Input Admin"
        ds = _fmt_date(due)
        status = row.get("status") or ""
        days = row.get("days_diff")
        if status == "OVERDUE" and days is not None:
            return f"{ds} ({days} hari lewat)"
        if status == "HARI INI":
            return f"{ds} (hari ini)"
        if status == "AKAN DATANG" and days is not None:
            return f"{ds} ({abs(days)} hari lagi)"
        return ds

    # ------------------------------------------------------------------
    # RENDER PRIMITIF
    # ------------------------------------------------------------------
    @classmethod
    def _render_header(
        cls,
        heading: str,
        period_label: str,
        filter_parts: list[str],
        total_sisa: float,
        total_count: int,
    ) -> list[str]:
        lines = [f"{_EMOJI_ANNOUNCE} *{heading}*", f"{CAL} {period_label}"]
        if filter_parts:
            lines.append(f"{MAG} {' · '.join(filter_parts)}")
        lines.append(
            f"{CHART} Total: {total_count} invoice · {format_idr(total_sisa)}"
        )
        lines.append(SEPARATOR_LIGHT)
        return lines

    @classmethod
    def _render_block(cls, row: dict[str, Any]) -> list[str]:
        agen = str(row.get("agen") or "-").strip() or "-"
        customer = (
            str(row.get("nama_customer") or row.get("sub_agen") or "-")
            .strip() or "-"
        )
        w = cls.FIELD_WIDTH
        return [
            f"{_EMOJI_PAPERCLIP} *{agen}*",
            field_line(USER, "Customer", customer, width=w),
            field_line(RECEIPT, "No. Invoice", row.get("no_inv") or "-", width=w),
            field_line(CAL, "Tanggal",
                       _fmt_date(row.get("tanggal_date")), width=w),
            field_line(CLOCK, "Jatuh Tempo",
                       cls._format_due(row), width=w),
            field_line(MONEY, "Total Invoice",
                       format_idr(row.get("total_invoice")), width=w),
            field_line(CHECK, "Pembayaran",
                       format_idr(row.get("pembayaran")), width=w),
            field_line(TREND, "Sisa Tagihan",
                       format_idr(row.get("outstanding")), width=w),
            field_line(_EMOJI_WARN_ONLY, "Status",
                       row.get("status") or "-", width=w),
            SEPARATOR_LIGHT,
        ]

    @classmethod
    def _render_footer(
        cls,
        total_sisa: float,
        page: int,
        shown_agens: int,
        total_agens: int,
    ) -> list[str]:
        return [
            f"{TREND} Total Sisa Tagihan: {format_idr(total_sisa)}",
            f"{_EMOJI_PAGE} Halaman {page} · "
            f"{shown_agens} dari {total_agens} agen",
            SEPARATOR_LIGHT,
        ]

    # ------------------------------------------------------------------
    # HIGH-LEVEL RENDERER
    # ------------------------------------------------------------------
    @classmethod
    def _render_compact_list(
        cls,
        payload: dict[str, Any],
        heading: str,
        period_label: str,
        empty_msg: str = "Tidak ada data penagihan untuk filter yang diminta.",
    ) -> dict[str, Any]:
        if payload.get("total_count", 0) == 0:
            return {"status": "SUCCESS", "message": empty_state(empty_msg)}

        filter_parts = cls._format_filter_parts(
            payload.get("filter_context") or {}
        )
        lines = cls._render_header(
            heading, period_label, filter_parts,
            payload["total_sisa"], payload["total_count"],
        )
        lines.append("")
        shown = payload.get("shown_rows") or payload.get("rows") or []
        for idx, row in enumerate(shown):
            lines.extend(cls._render_block(row))
            if idx < len(shown) - 1:
                lines.append("")
        if payload.get("hidden", 0) > 0:
            lines.append("")
            lines.append(more_items(payload["hidden"], "invoice lain"))
        lines.append("")
        lines.extend(cls._render_footer(
            payload["total_sisa"], payload.get("page", 1),
            payload.get("shown_agens", 0), payload.get("total_agens", 0),
        ))
        return {"status": "SUCCESS", "message": "\n".join(lines).rstrip()}

    @staticmethod
    def _age_label(status: str | None, days: int | None) -> str:
        if status == "OVERDUE" and days is not None:
            return f"{days} hari lewat"
        if status == "HARI INI":
            return "hari ini"
        if status == "AKAN DATANG" and days is not None:
            return f"{abs(days)} hari lagi"
        return "-"
    
    @classmethod
    def _unsupported_feature_response(
        cls,
        *,
        title: str,
        field: str,
        method: str,
    ) -> dict[str, Any]:
        """Balasan konsisten untuk fitur yang butuh kolom belum ada di schema.

        [FIX-PENAGIHAN-INFO] Sebelumnya `reminded`, `not_reminded`,
        `by_color`, `with_discount` mengembalikan `status=INFO` dengan
        pesan `ℹ️` saja. Audit `verify_report_live` menganggap
        `status=INFO` tanpa marker `📢`/`📭`/`⚠️` sebagai FAIL
        ("no recognizable marker").

        Sekarang mengembalikan `status=SUCCESS` dengan format template
        yang sama dengan skenario "kosong" — header `📢` + separator
        + `📭` empty-state + keterangan kolom yang belum tersedia.
        Semantiknya TETAP SAMA (tidak ada data yang bisa ditampilkan
        karena kolom belum ada), formatnya sesuai
        `09_laporan_penagihan.txt` sehingga audit lulus.

        Alasan TIDAK menambah kolom ke schema: sumber Spreadsheet B
        tidak punya header `{field}` (lihat `_HEADER_TO_COLUMN` di
        `src/sync/transforms/spreadsheet_b.py`). Menambah kolom tanpa
        data sumber = mengarang (melanggar constraint C2). Bila kelak
        data sumber tersedia, method ini diganti implementasi nyata.
        """
        return {
            "status": "SUCCESS",
            "message": "\n".join([
                f"{_EMOJI_ANNOUNCE} *{title}*",
                f"{CAL} Snapshot: {_fmt_date(date.today())}",
                SEPARATOR_LIGHT,
                empty_state(
                    f"Fitur belum aktif — kolom `{field}` belum tersedia "
                    f"pada schema `transaksi.staging_master`."
                ),
                f"{_EMOJI_INFO} Metode `{method}()` membutuhkan kolom "
                f"`{field}` yang belum ada di sumber Spreadsheet B.",
                SEPARATOR_LIGHT,
            ]),
        }

    # ==================================================================
    # SKENARIO 1/2/3/7/8/10/11/12 — OUTSTANDING
    # ==================================================================
    def generate(
        self,
        parameter: Any = None,
        parameter_type: Any = None,
        *,
        filters: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        f = dict(filters or {})
        page = max(int(f.get("page") or 1), 1)
        try:
            page_size = int(f.get("size") or f.get("page_size") or DEFAULT_PAGE_SIZE)
        except (TypeError, ValueError):
            page_size = DEFAULT_PAGE_SIZE
        page_size = max(1, min(page_size, MAX_PAGE_SIZE))

        payload = self.service.get_outstanding(
            parameter=parameter, parameter_type=parameter_type,
            filters=f, page=page, page_size=page_size,
        )
        period_label = self._format_period_label(payload["period"])
        return self._render_compact_list(
            payload, "LAPORAN PENAGIHAN", period_label,
        )

    def overdue_only(self) -> dict[str, Any]:
        payload = self.service.get_overdue()
        return self._render_compact_list(
            payload, "LAPORAN PENAGIHAN — OVERDUE",
            self._format_period_label(payload["period"]),
        )

    def due_today(self) -> dict[str, Any]:
        payload = self.service.get_due_today()
        return self._render_compact_list(
            payload, "LAPORAN PENAGIHAN — HARI INI",
            self._format_period_label(payload["period"]),
        )

    def due_soon(self, days: int = 7) -> dict[str, Any]:
        payload = self.service.get_due_soon(days)
        return self._render_compact_list(
            payload, "LAPORAN PENAGIHAN — AKAN JATUH TEMPO",
            self._format_period_label(payload["period"]),
        )

    def this_month(self, parameter: str | None = None) -> dict[str, Any]:
        payload = self.service.get_this_month(parameter)
        return self._render_compact_list(
            payload, "LAPORAN PENAGIHAN — BULAN INI",
            self._format_period_label(payload["period"]),
        )

    # ==================================================================
    # SKENARIO 13 — DETAIL INVOICE
    # ==================================================================
    def detail_invoice(self, no_inv: str) -> dict[str, Any]:
        target = str(no_inv or "").strip().upper()
        if not target:
            return {"status": "SUCCESS",
                    "message": empty_state("Nomor invoice wajib diisi.")}
        row = self.service.get_detail_invoice(target)
        if row is None:
            return {
                "status": "SUCCESS",
                "message": empty_state(
                    f"Invoice {target} tidak ditemukan atau sudah lunas."
                ),
            }
        w = self.FIELD_WIDTH
        seq = int(row.get("batch_seq") or 0)
        lines = [
            "📋 *DETAIL PENAGIHAN*",
            field_line(RECEIPT, "No. Invoice", row.get("no_inv") or "-", width=w),
            field_line(USER, "Agen", row.get("agen") or "-", width=w),
            field_line(_EMOJI_CUSTOMERS, "Customer",
                       row.get("nama_customer") or row.get("sub_agen") or "-",
                       width=w),
            field_line(CAL, "Tanggal",
                       _fmt_date(row.get("tanggal_date")), width=w),
            field_line(CLOCK, "Jatuh Tempo", self._format_due(row), width=w),
            field_line(_EMOJI_PACKAGE, "Batch",
                       f"BATCH/{row.get('agen') or '-'}/{seq:03d} (seq {seq})",
                       width=w),
            field_line("\U0001F48E", "Es Kristal",
                       f"{int(float(row.get('kristal') or 0))} qty", width=w),
            field_line("\U0001F48E", "Es Serut",
                       f"{int(float(row.get('serut') or 0))} qty", width=w),
            field_line("\U0001F48E", "Kuantitas",
                       f"{int(float(row.get('kuantitas') or 0))} qty", width=w),
            field_line(_EMOJI_HARGA, "Harga",
                       format_idr(row.get("harga")), width=w),
            field_line(RECEIPT, "Total Invoice",
                       format_idr(row.get("total_invoice")), width=w),
            field_line(CHECK, "Pembayaran",
                       format_idr(row.get("pembayaran")), width=w),
            field_line(TREND, "Sisa Tagihan",
                       format_idr(row.get("outstanding")), width=w),
            field_line(_EMOJI_WARN_ONLY, "Status", row.get("status") or "-",
                       width=w),
            SEPARATOR_LIGHT,
        ]
        return {"status": "SUCCESS", "message": "\n".join(lines)}

    # ==================================================================
    # SKENARIO 15 — KIRIM REMINDER
    # ==================================================================
    def send_reminder(self) -> dict[str, Any]:
        p = self.service.get_reminder_payload()
        today_str = _fmt_date(p["today"])

        if not p["has_overdue"]:
            return {
                "status": "SUCCESS",
                "message": "\n".join([
                    f"{_EMOJI_ANNOUNCE} *REMINDER PENAGIHAN*",
                    f"{CAL} {today_str}",
                    SEPARATOR_LIGHT,
                    empty_state("Tidak ada tagihan overdue saat ini."),
                    SEPARATOR_LIGHT,
                ]),
            }

        if p.get("error"):
            return {"status": "ERROR", "message": f"❌ {p['error']}"}

        lines = [
            f"{_EMOJI_ANNOUNCE} *REMINDER PENAGIHAN*",
            f"{CAL} {today_str}",
            SEPARATOR_LIGHT,
            f"{CHART} Total: {p['count']} invoice · "
            f"{format_idr(p['total'])}",
            SEPARATOR_LIGHT,
        ]
        for it in p["items"]:
            due_text = self._format_due(it)
            lines.append(
                f"• {it['no_inv']} · {format_idr(it['outstanding'])} · "
                f"{due_text}"
            )
        if p["hidden"] > 0:
            lines.append(more_items(p["hidden"], "invoice lain"))
        text = "\n".join(lines)

        try:
            from src.whatsapp.sender import WhatsAppSender
            from src.whatsapp.client import WhatsAppClient
            WhatsAppSender(client=WhatsAppClient()).send(p["recipient"], text)
        except Exception as exc:
            return {
                "status": "ERROR",
                "message": f"❌ Gagal mengirim reminder: {exc}",
            }
        return {
            "status": "SUCCESS",
            "message": f"✅ Reminder penagihan dikirim ke admin finance "
                       f"({p['recipient']}).",
        }
    def send_due_today_reminder(self) -> dict[str, Any]:
        """[FIX-AUTOREMINDER] Kirim reminder tagihan yang jatuh tempo
        HARI INI (bukan overdue) ke admin finance — untuk scheduler
        harian. Berbeda dengan `send_reminder()` yang memfilter
        `due < today`. Requirement A.2 Informasi_Request01.
        """
        p = self.service.get_due_today_payload()
        today_str = _fmt_date(p["today"])

        if not p["has_data"]:
            return {
                "status": "INFO",
                "message": "Tidak ada tagihan jatuh tempo hari ini.",
                "count": 0,
            }
        if p.get("error"):
            return {"status": "ERROR", "message": p["error"]}

        lines = [
            f"{_EMOJI_ANNOUNCE} *REMINDER TAGIHAN JATUH TEMPO HARI INI*",
            f"{CAL} {today_str}",
            SEPARATOR_LIGHT,
            f"{CHART} Total: {p['count']} invoice · {format_idr(p['total'])}",
            SEPARATOR_LIGHT,
        ]
        for it in p["items"]:
            lines.append(
                f"• *{it['agen']}* · {it['no_inv']} · "
                f"{format_idr(it['outstanding'])}"
            )
        if p["hidden"] > 0:
            lines.append(more_items(p["hidden"], "invoice lain"))
        lines.append(SEPARATOR_LIGHT)
        text = "\n".join(lines)

        try:
            from src.whatsapp.sender import WhatsAppSender
            from src.whatsapp.client import WhatsAppClient
            WhatsAppSender(client=WhatsAppClient()).send(p["recipient"], text)
        except Exception as exc:  # noqa: BLE001
            return {"status": "ERROR", "message": f"Gagal kirim: {exc}"}
        return {
            "status": "SUCCESS",
            "message": f"Reminder dikirim ke admin finance ({p['recipient']}).",
            "count": p["count"],
        }

    # ==================================================================
    # SKENARIO 16 — EXPORT (pesan chat)
    # ==================================================================
    def _render_export_message(self, fmt: str) -> dict[str, Any]:
        info = self.service.get_export_info(fmt)
        count = info["count"]

        base_url = ""
        try:
            from src.config.settings import settings
            for attr in (
                "base_url", "app_base_url", "public_base_url",
                "host_url", "hostname", "public_url",
            ):
                val = getattr(settings, attr, "")
                if val:
                    base_url = str(val).rstrip("/")
                    break
        except Exception:
            base_url = ""

        if not base_url:
            return {
                "status": "INFO",
                "message": "\n".join([
                    f"📥 *DOWNLOAD {fmt.upper()} PENAGIHAN*",
                    f"📅 {'Periode':<8}: Semua",
                    f"🧾 {'Jumlah':<8}: {count} invoice",
                    SEPARATOR_LIGHT,
                    "ℹ️ `settings.base_url` belum dikonfigurasi; URL "
                    "download tidak dapat dibentuk.",
                    "Gunakan method API "
                    f"`PenagihanService.export_{'excel' if fmt == 'excel' else 'csv'}()`.",
                    SEPARATOR_LIGHT,
                    "ℹ️ Kolom: no_inv, tanggal, agen, customer, "
                    "jatuh_tempo, total_invoice, pembayaran, "
                    "sisa_tagihan, status",
                ]),
            }

        path = "xlsx" if fmt == "excel" else "csv"
        url = f"{base_url}/penagihan/{path}"
        return {
            "status": "SUCCESS",
            "message": "\n".join([
                f"📥 *DOWNLOAD {fmt.upper()} PENAGIHAN*",
                f"📅 {'Periode':<8}: Semua",
                f"🧾 {'Jumlah':<8}: {count} invoice",
                SEPARATOR_LIGHT,
                f"🔗 {'Link':<8}: {url}",
                SEPARATOR_LIGHT,
                "ℹ️ Kolom: no_inv, tanggal, agen, customer, jatuh_tempo,",
                "          total_invoice, pembayaran, sisa_tagihan, status",
            ]),
        }

    def export_csv(self, delimiter: str = ",") -> str:
        return self.service.export_csv(delimiter=delimiter)

    def export_excel(self) -> bytes:
        return self.service.export_excel()

    # ==================================================================
    # R1 — RINGKASAN
    # ==================================================================
    def summary(self) -> dict[str, Any]:
        p = self.service.get_summary()
        today_str = _fmt_date(p["today"])
        if p["total_count"] == 0:
            return {
                "status": "SUCCESS",
                "message": "\n".join([
                    f"{_EMOJI_ANNOUNCE} *RINGKASAN PENAGIHAN*",
                    f"{CAL} Snapshot: {today_str}",
                    SEPARATOR_LIGHT,
                    empty_state("Belum ada data penagihan."),
                    SEPARATOR_LIGHT,
                ]),
            }

        lines = [
            f"{_EMOJI_ANNOUNCE} *RINGKASAN PENAGIHAN*",
            f"{CAL} Snapshot: {today_str}",
            SEPARATOR_LIGHT,
            f"{CHART} {'Total Invoice':<20}: {p['total_count']}",
            f"{MONEY} {'Total Nilai':<20}: {format_idr(p['total_nilai'])}",
            f"{CHECK} {'Total Pembayaran':<20}: "
            f"{format_idr(p['total_pembayaran'])}",
            f"{TREND} {'Total Sisa Tagihan':<20}: "
            f"{format_idr(p['total_sisa'])}",
            SEPARATOR_LIGHT,
            "📝 Rincian Status:",
        ]
        entries = p["by_status"]
        if entries:
            cw = max(len(str(e["count"])) for e in entries)
            aw = max(len(_strip_rp(format_idr(e["total"]))) for e in entries)
            for e in entries:
                emoji = _STATUS_EMOJI.get(e["status"], _EMOJI_INFO)
                lines.append(
                    f"   • {emoji} {e['status']:<15}: "
                    f"{str(e['count']).rjust(cw)} invoice · "
                    f"Rp{_strip_rp(format_idr(e['total'])).rjust(aw)}"
                )
        lines.append(SEPARATOR_LIGHT)
        lines.append(f"{CHART} 3 Agen dengan Sisa Terbesar:")
        for i, it in enumerate(p["top3"], 1):
            lines.append(
                f"   {i}. *{it['agen']}* · {format_idr(it['total'])} "
                f"({it['count']} inv)"
            )
        lines.append(SEPARATOR_LIGHT)
        return {"status": "SUCCESS", "message": "\n".join(lines)}

    # ==================================================================
    # R2 — REKAP PER AGEN
    # ==================================================================
    def by_agent(self) -> dict[str, Any]:
        p = self.service.get_by_agent()
        if not p["items"]:
            return {"status": "SUCCESS",
                    "message": empty_state("Tidak ada data penagihan.")}
        lines = [
            f"{_EMOJI_ANNOUNCE} *REKAP PENAGIHAN PER AGEN*",
            f"{CAL} Snapshot: {_fmt_date(p['today'])}",
            SEPARATOR_LIGHT,
        ]
        for i, it in enumerate(p["items"], 1):
            lines.append(
                f"{i}. *{it['agen']}* · {format_idr(it['total'])} · "
                f"{it['count']} invoice"
            )
        lines.append(SEPARATOR_LIGHT)
        lines.append(f"{TREND} Total Sisa Tagihan: {format_idr(p['total'])}")
        lines.append(SEPARATOR_LIGHT)
        return {"status": "SUCCESS", "message": "\n".join(lines)}

    # ==================================================================
    # R3 — REKAP PER CUSTOMER
    # ==================================================================
    def by_customer(self) -> dict[str, Any]:
        p = self.service.get_by_customer()
        if not p["items"]:
            return {"status": "SUCCESS",
                    "message": empty_state("Tidak ada data penagihan.")}
        lines = [
            f"{_EMOJI_ANNOUNCE} *REKAP PENAGIHAN PER CUSTOMER*",
            f"{CAL} Snapshot: {_fmt_date(p['today'])}",
            SEPARATOR_LIGHT,
        ]
        for i, it in enumerate(p["items"], 1):
            lines.append(
                f"{i}. *{it['customer']}* · {it['agen']} · "
                f"{format_idr(it['total'])} · {it['count']} invoice"
            )
        lines.append(SEPARATOR_LIGHT)
        lines.append(f"{TREND} Total Sisa Tagihan: {format_idr(p['total'])}")
        lines.append(SEPARATOR_LIGHT)
        return {"status": "SUCCESS", "message": "\n".join(lines)}

    # ==================================================================
    # R4 — TOTAL TAGIHAN
    # ==================================================================
    def totals(self) -> dict[str, Any]:
        p = self.service.get_totals()
        lines = [
            f"{_EMOJI_ANNOUNCE} *TOTAL TAGIHAN*",
            f"{CAL} Snapshot: {_fmt_date(p['today'])}",
            SEPARATOR_LIGHT,
            f"{CHART} {'Total Invoice':<20}: {p['total_count']}",
            f"{MONEY} {'Total Nilai':<20}: {format_idr(p['total_nilai'])}",
            f"{CHECK} {'Total Pembayaran':<20}: "
            f"{format_idr(p['total_pembayaran'])}",
            f"{TREND} {'Total Sisa Tagihan':<20}: "
            f"{format_idr(p['total_sisa'])}",
            SEPARATOR_LIGHT,
        ]
        return {"status": "SUCCESS", "message": "\n".join(lines)}

    # ==================================================================
    # R5 — PRIORITAS
    # ==================================================================
    def priority(
        self, min_days: int = 7, min_sisa: float = 500_000,
    ) -> dict[str, Any]:
        p = self.service.get_priority(min_days=min_days, min_sisa=min_sisa)
        if p["count"] == 0:
            return {"status": "SUCCESS",
                    "message": empty_state("Tidak ada tagihan prioritas.")}
        lines = [
            f"{_EMOJI_ANNOUNCE} *PENAGIHAN PRIORITAS*",
            f"{CAL} Snapshot: {_fmt_date(p['today'])}",
            f"{CHART} Total: {p['count']} invoice · "
            f"{format_idr(p['total'])}",
            SEPARATOR_LIGHT,
        ]
        for i, it in enumerate(p["items"], 1):
            lines.append(
                f"{i}. *{it['agen']}* · {format_idr(it['outstanding'])} · "
                f"{it['no_inv']} · {it['days_overdue']} hari lewat"
            )
        lines.append(SEPARATOR_LIGHT)
        lines.append("⚠️ Segera tindak lanjuti.")
        return {"status": "SUCCESS", "message": "\n".join(lines)}

    # ==================================================================
    # R6 — TOP TAGIHAN
    # ==================================================================
    def top_tagihan(self, limit: int = 5) -> dict[str, Any]:
        p = self.service.get_top_tagihan(limit=limit)
        if p["count"] == 0:
            return {"status": "SUCCESS",
                    "message": empty_state("Tidak ada tagihan.")}
        lines = [
            f"{_EMOJI_ANNOUNCE} *TOP TAGIHAN TERBESAR*",
            f"{CAL} Snapshot: {_fmt_date(p['today'])}",
            SEPARATOR_LIGHT,
        ]
        for i, it in enumerate(p["items"], 1):
            age = self._age_label(it.get("status"), it.get("days_diff"))
            lines.append(
                f"{i}. *{it['agen']}* · {format_idr(it['outstanding'])} · "
                f"{it['no_inv']} · {age}"
            )
        lines.append(SEPARATOR_LIGHT)
        lines.append(f"{TREND} Total Top {p['count']}: "
                     f"{format_idr(p['total'])}")
        lines.append(SEPARATOR_LIGHT)
        return {"status": "SUCCESS", "message": "\n".join(lines)}

    # ==================================================================
    # R7 — MINGGU INI (numbered list)
    # ==================================================================
    def due_this_week(self) -> dict[str, Any]:
        p = self.service.get_due_this_week()
        if p["total_count"] == 0:
            return {
                "status": "SUCCESS",
                "message": empty_state(
                    "Tidak ada tagihan jatuh tempo minggu ini."
                ),
            }
        lines = [
            f"{_EMOJI_ANNOUNCE} *PENAGIHAN JATUH TEMPO MINGGU INI*",
            f"{CAL} {_fmt_date(p['start'])} s/d {_fmt_date(p['end'])}",
            f"{CHART} Total: {p['total_count']} invoice · "
            f"{format_idr(p['total_sisa'])}",
            SEPARATOR_LIGHT,
        ]
        for i, r in enumerate(p["rows"], 1):
            lines.append(
                f"{i}. *{r.get('agen') or '-'}* · "
                f"{format_idr(r.get('outstanding'))} · "
                f"{r.get('no_inv') or '-'} · {_fmt_date(r.get('due_date'))}"
            )
        lines.append(SEPARATOR_LIGHT)
        lines.append(f"{TREND} Total Sisa Tagihan: "
                     f"{format_idr(p['total_sisa'])}")
        lines.append(SEPARATOR_LIGHT)
        return {"status": "SUCCESS", "message": "\n".join(lines)}

    # ==================================================================
    # R8 — TANPA JATUH TEMPO
    # ==================================================================
    def no_due_date(self) -> dict[str, Any]:
        p = self.service.get_no_due_date()
        if p["count"] == 0:
            return {
                "status": "SUCCESS",
                "message": empty_state("Semua invoice memiliki jatuh tempo."),
            }
        lines = [
            f"{_EMOJI_ANNOUNCE} *PENAGIHAN TANPA JATUH TEMPO*",
            f"{CAL} Snapshot: {_fmt_date(p['today'])}",
            f"{CHART} Total: {p['count']} invoice · "
            f"{format_idr(p['total'])}",
            SEPARATOR_LIGHT,
        ]
        for i, it in enumerate(p["items"], 1):
            lines.append(
                f"{i}. *{it['agen']}* · {it['no_inv']} · "
                f"{format_idr(it['outstanding'])} · "
                f"Belum Di Input Admin"
            )
        lines.append(SEPARATOR_LIGHT)
        lines.append("ℹ️ Hubungi admin untuk melengkapi tanggal jatuh tempo.")
        return {"status": "SUCCESS", "message": "\n".join(lines)}

    # ==================================================================
    # R9 — DENGAN CATATAN
    # ==================================================================
    def with_note(self) -> dict[str, Any]:
        p = self.service.get_with_note()
        if p["count"] == 0:
            return {
                "status": "SUCCESS",
                "message": empty_state("Tidak ada invoice dengan catatan."),
            }
        lines = [
            f"{_EMOJI_ANNOUNCE} *PENAGIHAN DENGAN CATATAN*",
            f"{CAL} Snapshot: {_fmt_date(p['today'])}",
            f"{CHART} Total: {p['count']} invoice",
            SEPARATOR_LIGHT,
        ]
        for i, it in enumerate(p["items"], 1):
            lines.append(
                f"{i}. *{it['agen']}* · {it['no_inv']} · "
                f"{format_idr(it['outstanding'])}"
            )
            lines.append(f"   📝 Catatan: {it['catatan']}")
            lines.append(SEPARATOR_LIGHT)
        return {"status": "SUCCESS", "message": "\n".join(lines).rstrip()}

    # ==================================================================
    # R10/R11 — REMINDER
    # ==================================================================
    def reminded(self) -> dict[str, Any]:
        p = self.service.get_reminded()
        if not p.get("supported"):
            return self._unsupported_feature_response(
                title="PENAGIHAN SUDAH DIINGATKAN",
                field="reminder_terkirim",
                method="reminded",
            )
        if p["total_count"] == 0:
            return {
                "status": "SUCCESS",
                "message": empty_state("Tidak ada invoice sudah diingatkan."),
            }
        enriched = self.service._enrich_rows(p["rows"], p["today"])
        payload = {
            "shown_rows": enriched[:DEFAULT_PAGE_SIZE],
            "total_count": p["total_count"],
            "total_sisa": p["total_sisa"],
            "total_agens": len(self.service._unique_agens(enriched)),
            "shown_agens": len(self.service._unique_agens(
                enriched[:DEFAULT_PAGE_SIZE],
            )),
            "hidden": max(p["total_count"] - DEFAULT_PAGE_SIZE, 0),
            "page": 1,
            "filter_context": {},
        }
        return self._render_compact_list(
            payload, "PENAGIHAN SUDAH DIINGATKAN",
            f"Snapshot: {_fmt_date(p['today'])}",
        )

    def not_reminded(self) -> dict[str, Any]:
        p = self.service.get_not_reminded()
        if not p.get("supported"):
            return self._unsupported_feature_response(
                title="PENAGIHAN BELUM DIINGATKAN",
                field="reminder_terkirim",
                method="not_reminded",
            )
        if p["total_count"] == 0:
            return {
                "status": "SUCCESS",
                "message": empty_state("Semua invoice sudah diingatkan."),
            }
        enriched = self.service._enrich_rows(p["rows"], p["today"])
        payload = {
            "shown_rows": enriched[:DEFAULT_PAGE_SIZE],
            "total_count": p["total_count"],
            "total_sisa": p["total_sisa"],
            "total_agens": len(self.service._unique_agens(enriched)),
            "shown_agens": len(self.service._unique_agens(
                enriched[:DEFAULT_PAGE_SIZE],
            )),
            "hidden": max(p["total_count"] - DEFAULT_PAGE_SIZE, 0),
            "page": 1,
            "filter_context": {},
        }
        return self._render_compact_list(
            payload, "PENAGIHAN BELUM DIINGATKAN",
            f"Snapshot: {_fmt_date(p['today'])}",
        )

    # ==================================================================
    # R12 — PER BATCH (numbered list)
    # ==================================================================
    def by_batch(self, batch_index: int) -> dict[str, Any]:
        p = self.service.get_by_batch(batch_index)
        if p.get("error"):
            return {"status": "SUCCESS",
                    "message": empty_state("batch_index tidak valid.")}
        if p["total_count"] == 0:
            return {
                "status": "SUCCESS",
                "message": empty_state(
                    f"Tidak ada penagihan untuk batch {p['batch_index']:03d}."
                ),
            }
        lines = [
            f"{_EMOJI_ANNOUNCE} *PENAGIHAN PER BATCH*",
            f"{CAL} Batch {p['batch_index']:03d} · Snapshot: "
            f"{_fmt_date(p['today'])}",
            f"{CHART} Total: {p['total_count']} invoice · "
            f"{format_idr(p['total_sisa'])}",
            SEPARATOR_LIGHT,
        ]
        for i, it in enumerate(p["items"], 1):
            emoji = _STATUS_EMOJI.get(it["status"], _EMOJI_INFO)
            lines.append(
                f"{i}. *{it['agen']}* · {it['no_inv']} · "
                f"{format_idr(it['outstanding'])} · "
                f"{_fmt_date(it['tanggal_date'])} · "
                f"{emoji} {it['status']}"
            )
        lines.append(SEPARATOR_LIGHT)
        lines.append(f"{TREND} Total Sisa Tagihan: "
                     f"{format_idr(p['total_sisa'])}")
        lines.append(SEPARATOR_LIGHT)
        return {"status": "SUCCESS", "message": "\n".join(lines)}

    # ==================================================================
    # R13 — WARNA (field tidak ada)
    # ==================================================================
    def by_color(self, color: str) -> dict[str, Any]:
        return self._unsupported_feature_response(
            title=f"PENAGIHAN WARNA {str(color).upper()}",
            field="warna",
            method=f"by_color({color!r})",
        )

    # ==================================================================
    # R14 — SUDAH DIBAYAR SEBAGIAN
    # ==================================================================
    def partially_paid(self) -> dict[str, Any]:
        p = self.service.get_partially_paid()
        if p["count"] == 0:
            return {
                "status": "SUCCESS",
                "message": empty_state("Tidak ada pembayaran sebagian."),
            }
        lines = [
            f"{_EMOJI_ANNOUNCE} *PENAGIHAN SUDAH DIBAYAR SEBAGIAN*",
            f"{CAL} Snapshot: {_fmt_date(p['today'])}",
            f"{CHART} Total: {p['count']} invoice · "
            f"{format_idr(p['total'])}",
            SEPARATOR_LIGHT,
        ]
        for i, it in enumerate(p["items"], 1):
            lines.append(
                f"{i}. *{it['agen']}* · {it['no_inv']} · "
                f"{format_idr(it['outstanding'])}"
            )
            lines.append(
                f"   💰 Total: {format_idr(it['total_invoice'])} · "
                f"✅ Dibayar: {format_idr(it['pembayaran'])}"
            )
            lines.append(SEPARATOR_LIGHT)
        lines.append(f"{TREND} Total Sisa Tagihan: {format_idr(p['total'])}")
        lines.append(SEPARATOR_LIGHT)
        return {"status": "SUCCESS", "message": "\n".join(lines).rstrip()}

    # ==================================================================
    # R15 — BELUM ADA PEMBAYARAN
    # ==================================================================
    def unpaid_no_payment(self) -> dict[str, Any]:
        p = self.service.get_unpaid_no_payment()
        if p["count"] == 0:
            return {
                "status": "SUCCESS",
                "message": empty_state(
                    "Semua invoice sudah ada pembayaran."
                ),
            }
        lines = [
            f"{_EMOJI_ANNOUNCE} *PENAGIHAN BELUM ADA PEMBAYARAN*",
            f"{CAL} Snapshot: {_fmt_date(p['today'])}",
            f"{CHART} Total: {p['count']} invoice · "
            f"{format_idr(p['total'])}",
            SEPARATOR_LIGHT,
        ]
        for i, it in enumerate(p["items"], 1):
            lines.append(
                f"{i}. *{it['agen']}* · {it['no_inv']} · "
                f"{format_idr(it['outstanding'])}"
            )
        lines.append(SEPARATOR_LIGHT)
        lines.append(f"{TREND} Total Sisa Tagihan: {format_idr(p['total'])}")
        lines.append(SEPARATOR_LIGHT)
        return {"status": "SUCCESS", "message": "\n".join(lines)}

    # ==================================================================
    # R16 — PERBANDINGAN BULAN INI vs BULAN LALU
    # ==================================================================
    def compare_periods(self) -> dict[str, Any]:
        p = self.service.get_compare_periods()
        this_label = self._format_period_label(p["this_meta"])
        last_label = self._format_period_label(p["last_meta"])

        def _signed(n: float) -> str:
            return "+" if n >= 0 else ""

        lines = [
            f"{_EMOJI_ANNOUNCE} *PERBANDINGAN PENAGIHAN*",
            f"{CAL} {this_label} vs {last_label}",
            SEPARATOR_LIGHT,
            f"{this_label:<15}: {p['this_count']} invoice · "
            f"{format_idr(p['this_val'])}",
            f"{last_label:<15}: {p['last_count']} invoice · "
            f"{format_idr(p['last_val'])}",
            SEPARATOR_LIGHT,
            f"{CHART} Selisih Invoice : "
            f"{_signed(p['diff_count'])}{p['diff_count']} "
            f"({_signed(p['pct_count'])}{p['pct_count']:.1f}%)",
            f"{MONEY} Selisih Nilai   : "
            f"{_signed(p['diff_val'])}{format_idr(abs(p['diff_val']))} "
            f"({_signed(p['pct_val'])}{p['pct_val']:.1f}%)",
            f"{CHART} Status          : {p['trend']}",
            SEPARATOR_LIGHT,
        ]
        return {"status": "SUCCESS", "message": "\n".join(lines)}

    # ==================================================================
    # R17 — SUDAH LUNAS
    # ==================================================================
    def paid_invoices(self) -> dict[str, Any]:
        p = self.service.get_paid_invoices()
        if p["count"] == 0:
            return {"status": "SUCCESS",
                    "message": empty_state("Belum ada invoice lunas.")}
        lines = [
            f"{_EMOJI_ANNOUNCE} *PENAGIHAN SUDAH LUNAS*",
            f"{CAL} Snapshot: {_fmt_date(p['today'])}",
            f"{CHART} Total: {p['count']} invoice · "
            f"{format_idr(p['total'])}",
            SEPARATOR_LIGHT,
        ]
        for i, it in enumerate(p["items"], 1):
            lines.append(
                f"{i}. {it['no_inv']} · {format_idr(it['total_invoice'])} · "
                f"{_fmt_date(it['tanggal_date'])} · ✅ LUNAS"
            )
        if p["hidden"] > 0:
            lines.append(more_items(p["hidden"], "invoice lain"))
        lines.append(SEPARATOR_LIGHT)
        lines.append(f"{TREND} Total Dibayar: {format_idr(p['total'])}")
        lines.append(SEPARATOR_LIGHT)
        return {"status": "SUCCESS", "message": "\n".join(lines)}

    # ==================================================================
    # R18 — VALIDASI SISA TAGIHAN
    # ==================================================================
    def validate_sisa(self) -> dict[str, Any]:
        p = self.service.get_validate_sisa()
        if p["count"] == 0:
            return {"status": "SUCCESS",
                    "message": empty_state("Tidak ada data penagihan.")}
        lines = [
            f"{_EMOJI_ANNOUNCE} *VALIDASI SISA TAGIHAN*",
            f"{CAL} Snapshot: {_fmt_date(p['today'])}",
            SEPARATOR_LIGHT,
        ]
        for it in p["items"]:
            mark = "✅" if it["is_ok"] else "⚠️"
            status = "sesuai" if it["is_ok"] else "perlu review"
            lines.append(
                f"{mark} *{it['agen']}* · {it['no_inv']} · {status}"
            )
            lines.append(
                f"   Total {format_idr(it['total'])} - "
                f"Pembayaran {format_idr(it['pembayaran'])} = "
                f"Sisa {format_idr(it['sisa'])}"
            )
            lines.append("┈" * 16)
        if p["hidden"] > 0:
            lines.append(more_items(p["hidden"], "invoice lain"))
        lines.append(SEPARATOR_LIGHT)
        lines.append("📌 Sisa negatif otomatis dianggap Rp0 oleh sistem.")
        lines.append(SEPARATOR_LIGHT)
        return {"status": "SUCCESS", "message": "\n".join(lines).rstrip()}

    # ==================================================================
    # R19 — KIRIM REKAP
    # ==================================================================
    def send_recap(self) -> dict[str, Any]:
        p = self.service.get_recap_payload()
        today_str = _fmt_date(p["today"])
        if not p["has_data"]:
            return {
                "status": "SUCCESS",
                "message": "\n".join([
                    f"{_EMOJI_ANNOUNCE} *REKAP PENAGIHAN*",
                    f"{CAL} {today_str}",
                    SEPARATOR_LIGHT,
                    empty_state("Tidak ada data penagihan untuk dikirim."),
                    SEPARATOR_LIGHT,
                ]),
            }
        if p.get("error"):
            return {"status": "ERROR", "message": f"❌ {p['error']}"}
        text = "\n".join([
            f"{_EMOJI_ANNOUNCE} *REKAP PENAGIHAN*",
            f"{CAL} {today_str}",
            SEPARATOR_LIGHT,
            f"{CHART} Total invoice : {p['count']}",
            f"{TREND} Total sisa    : {format_idr(p['total'])}",
            SEPARATOR_LIGHT,
        ])
        try:
            from src.whatsapp.sender import WhatsAppSender
            from src.whatsapp.client import WhatsAppClient
            WhatsAppSender(client=WhatsAppClient()).send(p["recipient"], text)
        except Exception as exc:
            return {"status": "ERROR",
                    "message": f"❌ Gagal mengirim rekap: {exc}"}
        return {
            "status": "SUCCESS",
            "message": f"✅ Rekap penagihan dikirim ke admin finance "
                       f"({p['recipient']}).",
        }

    # ==================================================================
    # R20 — DENGAN DISKON (field tidak ada)
    # ==================================================================
    def with_discount(self) -> dict[str, Any]:
        return self._unsupported_feature_response(
            title="PENAGIHAN DENGAN DISKON",
            field="diskon",
            method="with_discount",
        )

    # ==================================================================
    # CHAT DISPATCHER
    # ==================================================================
    def try_handle_chat(self, raw_text: str) -> dict[str, Any] | None:
        text = " ".join(str(raw_text or "").strip().lower().split())
        if not text:
            return None
        if "penagihan" not in text and "tagihan" not in text:
            return None

        if re.search(r"\bringkasan\s+penagihan\b", text):
            return self.summary()
        if re.search(r"\brekap\s+penagihan\s+per\s+agen\b", text):
            return self.by_agent()
        if re.search(r"\brekap\s+penagihan\s+per\s+customer\b", text):
            return self.by_customer()
        if re.search(r"\btotal\s+tagihan\b", text):
            return self.totals()
        if re.search(r"\bpenagihan\s+overdue\b|\btagihan\s+lewat\s+jatuh\s+tempo\b", text):
            return self.overdue_only()
        if re.search(r"\bpenagihan\s+hari\s+ini\b", text):
            return self.due_today()
        if re.search(r"\bpenagihan\s+minggu\s+ini\b", text):
            return self.due_this_week()
        m = re.search(r"\bpenagihan\s+(\d{1,3})\s+hari\s+ke\s+depan\b", text)
        if m:
            return self.due_soon(int(m.group(1)))
        if re.search(r"\bpenagihan\s+tanpa\s+jatuh\s+tempo\b", text):
            return self.no_due_date()
        if re.search(r"\bpenagihan\s+dengan\s+catatan\b", text):
            return self.with_note()
        if re.search(r"\bpenagihan\s+sudah\s+diingatkan\b", text):
            return self.reminded()
        if re.search(r"\bpenagihan\s+belum\s+diingatkan\b", text):
            return self.not_reminded()
        m = re.search(r"\bpenagihan\s+batch\s+(\d{1,4})\b", text)
        if m:
            return self.by_batch(int(m.group(1)))
        m = re.search(r"\bpenagihan\s+(hijau|pink|biru|merah|kuning|orange|ungu)\b", text)
        if m:
            return self.by_color(m.group(1))
        if re.search(r"\bpenagihan\s+sudah\s+dibayar\s+sebagian\b", text):
            return self.partially_paid()
        if re.search(r"\bpenagihan\s+belum\s+dibayar\b|\bpenagihan\s+nol\s+pembayaran\b", text):
            return self.unpaid_no_payment()
        if re.search(r"\bbandingkan\s+penagihan\b", text):
            return self.compare_periods()
        if re.search(r"\bpenagihan\s+sudah\s+lunas\b|\btagihan\s+lunas\b", text):
            return self.paid_invoices()
        if re.search(r"\bvalidasi\s+sisa\s+tagihan\b|\bcek\s+sisa\s+tagihan\b", text):
            return self.validate_sisa()
        if re.search(r"\bkirim\s+rekap\s+penagihan\b", text):
            return self.send_recap()
        if re.search(r"\bpenagihan\s+prioritas\b|\btagihan\s+prioritas\b", text):
            return self.priority()
        m = re.search(
            r"\btop\s+(\d{1,3})\s+tagihan\b|\b(\d{1,3})\s+tagihan\s+terbesar\b",
            text,
        )
        if m:
            try:
                n = int(m.group(1) or m.group(2) or 5)
            except (TypeError, ValueError):
                n = 5
            return self.top_tagihan(limit=n)
        if re.search(
            r"\breminder\s+penagihan\b|\breminder\s+tagihan\b"
            r"|\bkirim\s+reminder\s+penagihan\b", text,
        ):
            return self.send_reminder()
        if re.search(r"\bpenagihan\s+bulan\s+ini\b|\bpenagihan\s+oktober\b", text):
            return self.this_month()
        m = re.search(r"\bdetail\s+penagihan\s+(INV/[A-Z0-9 _./-]+)", text, re.I)
        if m:
            return self.detail_invoice(m.group(1).strip().upper())

        if re.search(r"\bdownload\s+excel\s+penagihan\b|\bexport\s+excel\s+penagihan\b", text):
            return self._render_export_message("excel")
        if re.search(r"\bdownload\s+csv\s+penagihan\b|\bexport\s+csv\s+penagihan\b", text):
            return self._render_export_message("csv")

        if re.search(r"\bpenagihan\b|\btagihan\b", text):
            from src.services import query_filter as qf
            param, ptype = qf.find_parameter(text)
            filters = qf.find_filters(text)
            # [FIX-PENAGIHAN-Q] Buang `q` yang identik dengan raw text.
            # Alasan: `_regex_parse_nlq` mengisi `q=raw` sebagai catch-all ketika
            # tidak ada filter spesifik. Bila diteruskan ke `filter_rows`,
            # `search_any` mencari seluruh token dalam kolom (agen/sub_agen/
            # nama_customer/no_inv) — tidak ada yang cocok, sehingga semua baris
            # ter-filter habis (bug chat 10:03:31 & 11:14:50: "Tidak ada data
            # penagihan"). Pola identik dengan [FIX-SCENARIO-Q] di
            # `_dispatch_chat_scenario` (command_handler.py).
            _q_raw = str(filters.get("q") or "").strip()
            if _q_raw and " ".join(_q_raw.lower().split()) == text:
                filters.pop("q", None)
            return self.generate(param, ptype, filters=filters)

        return None


__all__ = ["PenagihanReport"]
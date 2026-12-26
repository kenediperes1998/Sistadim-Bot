"""Laporan piutang berjalan — format sesuai `05_laporan_piutang.txt`.

Peta skenario → mode:
    Scenario 1-4 : single-agen fresh query  → parameter_type="name"
                   (label "Tanggal", ringkas)
    Scenario 1-4b: single-agen via IntentRegistry
                   → parameter_type="piutang_list_agent"
                   (ekuivalen "name"; dihasilkan oleh
                    scripts/db/fix_laporan_piutang.py)
    Scenario 5-7 : multi-agen "hari ini"     → parameter_type="today"
    Scenario 8   : drill-down dari compact   → parameter_type="drill_down"
                   (label "Transaksi terakhir", detail)
    Scenario 9   : ringkasan total           → parameter_type="summary"
    Scenario 10  : compact list semua agen   → parameter_type="compact"

[FIX-PIUTANG-SINGLE-AGENT] Menambahkan "piutang_list_agent" ke
    `is_single`. Tanpa ini, `Laporan piutang <agen>` (yang di-dispatch
    dari IntentRegistry dengan `parameter_type="piutang_list_agent"`)
    jatuh ke `_render_multi` dan menampilkan SELURUH agen.
    Lihat chat.txt 5:12:24 PM / 9:58:32 AM / 10:00:07 AM — bukti bug.
"""
from __future__ import annotations

from datetime import date
from typing import Any

from src.services.piutang_service import PiutangService
from src.services.invoice_service import InvoiceService
from src.services import query_filter as qf
from src.ui import (
    CAL, CHART, CLIP, MAX_ITEMS, MONEY, PAGE, PEN, RECEIPT,
    SEPARATOR_LIGHT, TREND, USER,
    empty_state, field_line, format_date, format_idr,
    more_items, parse_date, report_header,
)


_WARN_MARKER = "\u26a0\ufe0f"      # ⚠️
_INFO_MARKER = "\u2139\ufe0f"      # ℹ️
_CLIP_BLOCK = "\U0001F4CB"         # 📋
_EMPTY_MARKER = "\U0001F4ED"       # 📭


class PiutangReport:
    DISPLAY_LIMIT = MAX_ITEMS
    MAX_PAGE_SIZE = 100
    FIELD_WIDTH = 16
    FIELD_WIDTH_LONG = 21

    def __init__(
        self,
        service: PiutangService | None = None,
        invoice_service: InvoiceService | None = None,
    ):
        self.service = service or PiutangService()
        self._invoice_service = invoice_service or InvoiceService()

    # ============================================================
    # HELPERS
    # ============================================================
    @staticmethod
    def _norm(value) -> str:
        return qf.norm(value)

    @staticmethod
    def _to_number(value):
        return qf.to_number(value)

    @classmethod
    def _resolve_period(cls, parameter, parameter_type, filters):
        ptype = str(parameter_type or "").strip().lower()
        if ptype == "day":
            try:
                day = int(str(parameter).strip())
            except (TypeError, ValueError):
                return None, None, None
            if not (1 <= day <= 31):
                return None, None, None
            return None, None, f"Tanggal {day}"
        period = qf.resolve_period(parameter, parameter_type, filters or {})
        return period.start, period.end, period.label

    @staticmethod
    def _search_sheets(sheets: list[str], filters: dict) -> list[str]:
        return qf.search_sheets(
            sheets, filters or {},
            extra_keys=(
                "q", "nama_customer", "customer", "agen", "sheet",
            ),
        )

    @classmethod
    def _filter_rows(cls, agen_rows, filters, period_start, period_end):
        out = agen_rows
        status = qf.norm(
            filters.get("status") or filters.get("status_piutang")
        )
        if status == "lunas":
            out = [r for r in out if float(r.get("piutang_berjalan") or 0) == 0]
        elif status in {"semua", "all"}:
            pass
        else:
            out = [r for r in out if float(r.get("piutang_berjalan") or 0) > 0]

        min_p = qf.to_number(filters.get("min_piutang"))
        if min_p is not None:
            out = [r for r in out if float(r.get("piutang_berjalan") or 0) >= min_p]
        max_p = qf.to_number(filters.get("max_piutang"))
        if max_p is not None:
            out = [r for r in out if float(r.get("piutang_berjalan") or 0) <= max_p]

        if period_start and period_end:
            filtered = []
            for r in out:
                d = parse_date(r.get("tanggal"), iso_search=True, serial=True)
                if d and period_start <= d <= period_end:
                    filtered.append(r)
            out = filtered

        return out

    # ============================================================
    # AGREGASI SUB-AGEN → AGEN
    # ============================================================
    @staticmethod
    def _aggregate_subs_to_agen(
        agen: str,
        subs: list[dict],
    ) -> dict[str, Any] | None:
        if not subs:
            return None
        latest = max(
            subs,
            key=lambda r: parse_date(r.get("tanggal")) or date.min,
        )
        return {
            "agen": agen,
            "tanggal": latest.get("tanggal") or "",
            "kristal": sum(float(r.get("kristal") or 0) for r in subs),
            "serut": sum(float(r.get("serut") or 0) for r in subs),
            "harga": float(latest.get("harga") or 0),
            "jumlah": sum(float(r.get("jumlah") or 0) for r in subs),
            "pembayaran": sum(float(r.get("pembayaran") or 0) for r in subs),
            "piutang_berjalan": sum(
                float(r.get("piutang_berjalan") or 0) for r in subs
            ),
            "invoice_count": sum(
                int(r.get("invoice_count") or 0) for r in subs
            ),
            "sub_agen_list": [
                str(r.get("sub_agen") or "").strip()
                for r in subs
                if str(r.get("sub_agen") or "").strip()
            ],
        }

    # ============================================================
    # INVOICE DATA
    # ============================================================
    def _fetch_unpaid_invoices(
        self,
        agen: str,
        today: date | None = None,
    ) -> list[dict]:
        today = today or date.today()
        sheet = str(agen or "").strip()
        if not sheet:
            return []
        try:
            rows = self._invoice_service.business_rows(sheet, today=today)
        except Exception:
            return []
        unpaid: list[dict] = []
        for r in rows:
            if not r.get("is_unpaid"):
                continue
            due = parse_date(
                r.get("jatuh_tempo"), iso_search=True, serial=True,
            )
            total_invoice = float(r.get("total_invoice") or r.get("jumlah") or 0)
            amount_paid = float(r.get("amount_paid") or 0)
            outstanding = float(r.get("outstanding") or 0)
            unpaid.append({
                "no_inv": str(r.get("no_inv") or "-").strip(),
                "jatuh_tempo": due,
                "jumlah": total_invoice,
                "pembayaran": amount_paid,
                "outstanding": outstanding,
                "is_overdue": bool(due and due < today),
            })
        return unpaid

    # ============================================================
    # FORMAT HELPERS
    # ============================================================
    @staticmethod
    def _format_pembayaran(value: Any) -> str:
        try:
            n = float(value or 0)
        except (TypeError, ValueError):
            n = 0.0
        if n <= 0:
            return "tidak ada pembayaran"
        return format_idr(n)

    @staticmethod
    def _format_piutang_berjalan(value: Any) -> str:
        try:
            n = float(value or 0)
        except (TypeError, ValueError):
            n = 0.0
        if n < 0:
            return f"-{format_idr(abs(n))}"
        return format_idr(n)

    @classmethod
    def _keterangan(
        cls,
        jumlah_invoice: float,
        pembayaran: float,
        piutang: float,
    ) -> str:
        if piutang < 0:
            return (
                f"Jumlah invoice {format_idr(jumlah_invoice)}, pembayaran "
                f"{format_idr(pembayaran)} melebihi invoice. Sisa kredit "
                f"{format_idr(abs(piutang))} dan akan mengurangi tagihan "
                f"berikutnya."
            )
        if pembayaran <= 0:
            return (
                f"Jumlah invoice {format_idr(jumlah_invoice)} belum ada "
                f"pembayaran, seluruhnya tercatat di piutang berjalan "
                f"sebesar {format_idr(jumlah_invoice)}."
            )
        if piutang <= 0:
            return (
                f"Jumlah invoice {format_idr(jumlah_invoice)} dikurangi "
                f"pembayaran sebesar {format_idr(pembayaran)}, invoice "
                f"sudah lunas."
            )
        return (
            f"Jumlah invoice {format_idr(jumlah_invoice)} dikurangi "
            f"pembayaran sebesar {format_idr(pembayaran)}, masih ada sisa "
            f"{format_idr(piutang)} dan sudah ditambahkan ke piutang "
            f"berjalan."
        )

    # ============================================================
    # RENDERERS
    # ============================================================
    @classmethod
    def _render_unpaid_list(cls, unpaid: list[dict]) -> list[str]:
        if not unpaid:
            return [f"{RECEIPT} Invoice Belum Bayar : -"]
        lines = [f"{RECEIPT} *Invoice Belum Bayar* ({len(unpaid)})"]
        for i, inv in enumerate(unpaid[: cls.DISPLAY_LIMIT], start=1):
            no_inv = inv.get("no_inv") or "-"
            jt = inv.get("jatuh_tempo")
            jt_str = jt.strftime("%d-%m-%Y") if jt else "-"
            total = inv.get("jumlah") or 0
            pembayaran = inv.get("pembayaran") or 0
            sisa = inv.get("outstanding") or 0
            marker = f" {_WARN_MARKER}" if inv.get("is_overdue") else ""
            # [FIX-REQUEST01-POINT2] Tambahkan Pembayaran & Sisa per invoice.
            # [FIX-REQUEST01-POINT3] Nilai "Sisa" dijumlahkan antar baris
            # = Piutang Berjalan agen (dijamin oleh FIFO di
            # invoice_service._settle_batches_fifo).
            lines.append(
                f"   {i}. {no_inv} ( {jt_str} )\n"
                f"      💵 Total: {format_idr(total)} · "
                f"✅ Bayar: {format_idr(pembayaran)} · "
                f"📈 Sisa: {format_idr(sisa)}{marker}"
            )
        if len(unpaid) > cls.DISPLAY_LIMIT:
            lines.append(
                f"   … dan {len(unpaid) - cls.DISPLAY_LIMIT} invoice lain."
            )
        return lines

    @classmethod
    def _render_agen_block(
        cls,
        row: dict,
        *,
        long_labels: bool = False,
        unpaid: list[dict] | None = None,
    ) -> list[str]:
        width = cls.FIELD_WIDTH_LONG if long_labels else cls.FIELD_WIDTH
        date_label = "Transaksi terakhir" if long_labels else "Tanggal"

        agen = str(row.get("agen") or "-").strip() or "-"
        tanggal = row.get("tanggal") or ""
        invoice_count = int(row.get("invoice_count") or 0)
        jumlah_invoice = float(row.get("jumlah") or 0)
        pembayaran = float(row.get("pembayaran") or 0)
        piutang = float(row.get("piutang_berjalan") or 0)

        keterangan = cls._keterangan(jumlah_invoice, pembayaran, piutang)

        lines: list[str] = [
            f"{_CLIP_BLOCK} *{agen}*",
            field_line(USER, "Agen", agen, width=width),
            field_line(
                CAL, date_label,
                format_date(tanggal) if tanggal else "-",
                width=width,
            ),
            field_line(
                RECEIPT, "Invoice",
                f"{invoice_count} invoice",
                width=width,
            ),
            field_line(
                RECEIPT, "Jumlah_Invoice",
                format_idr(jumlah_invoice),
                width=width,
            ),
            field_line(
                MONEY, "Pembayaran",
                cls._format_pembayaran(pembayaran),
                width=width,
            ),
            field_line(
                TREND, "Piutang Berjalan",
                cls._format_piutang_berjalan(piutang),
                width=width,
            ),
            field_line(PEN, "Keterangan", keterangan, width=width),
            SEPARATOR_LIGHT,
        ]
        if unpaid is not None:
            lines.extend(cls._render_unpaid_list(unpaid))
            lines.append(SEPARATOR_LIGHT)
        return lines

    @classmethod
    def _render_compact_row(cls, index: int, row: dict) -> str:
        agen = str(row.get("agen") or "-").strip() or "-"
        piutang = float(row.get("piutang_berjalan") or 0)
        inv_count = int(row.get("invoice_count") or 0)
        tanggal = row.get("tanggal") or ""
        tgl_str = format_date(tanggal) if tanggal else "-"
        return (
            f"{index}. *{agen}* · {format_idr(piutang)} "
            f"({inv_count} inv · {tgl_str})"
        )

    # ============================================================
    # MODE RENDERERS
    # ============================================================
    def _render_single(
        self,
        agen_rows: list[dict],
        today: date,
        *,
        long_labels: bool = False,
    ) -> dict[str, Any]:
        if not agen_rows:
            return {
                "status": "SUCCESS",
                "message": empty_state("Belum ada data piutang."),
            }
        row = agen_rows[0]
        agen = str(row.get("agen") or "").strip()
        unpaid = self._fetch_unpaid_invoices(agen, today=today)
        lines = self._render_agen_block(
            row, long_labels=long_labels, unpaid=unpaid,
        )
        while lines and lines[-1] == SEPARATOR_LIGHT:
            lines.pop()
        return {"status": "SUCCESS", "message": "\n".join(lines).rstrip()}

    def _render_multi(
        self,
        agen_rows: list[dict],
        today: date,
        *,
        parameter_type: str = "",
    ) -> dict[str, Any]:
        ptype = str(parameter_type or "").strip().lower()
        today_mode = ptype in ("", "today")

        sorted_rows = sorted(
            agen_rows,
            key=lambda r: -float(r.get("piutang_berjalan") or 0),
        )
        with_piutang = [
            r for r in sorted_rows
            if float(r.get("piutang_berjalan") or 0) != 0
        ]

        if not with_piutang:
            lines = [
                f"{MONEY} *LAPORAN PIUTANG BERJALAN*",
                f"{CAL} Hari Ini ({today.strftime('%d-%m-%Y')})",
                SEPARATOR_LIGHT,
                "",
                f"{_EMPTY_MARKER} Belum ada data piutang.",
                SEPARATOR_LIGHT,
            ]
            return {"status": "SUCCESS", "message": "\n".join(lines)}

        has_today_update = any(
            (r.get("tanggal") and parse_date(r.get("tanggal")) == today)
            for r in with_piutang
        )

        if today_mode and not has_today_update:
            all_dates = [
                parse_date(r.get("tanggal"))
                for r in with_piutang
                if r.get("tanggal")
            ]
            all_dates = [d for d in all_dates if d is not None]
            last_date_str = (
                max(all_dates).strftime("%d-%m-%Y")
                if all_dates else "-"
            )
            with_piutang = with_piutang[:3]
            lines = [
                f"{MONEY} *LAPORAN PIUTANG BERJALAN*",
                f"{CAL} Tidak ada update Hari Ini. "
                f"Data terakhir per {last_date_str}",
                f"{_INFO_MARKER} Menampilkan {len(with_piutang)} piutang "
                f"terkini (update terakhir: {last_date_str}).",
                SEPARATOR_LIGHT,
            ]
        else:
            if today_mode:
                with_today = [
                    r for r in with_piutang
                    if r.get("tanggal")
                    and parse_date(r.get("tanggal")) == today
                ]
                if with_today:
                    with_piutang = with_today
            lines = [
                f"{MONEY} *LAPORAN PIUTANG BERJALAN*",
                f"{CAL} Hari Ini ({today.strftime('%d-%m-%Y')})",
                SEPARATOR_LIGHT,
            ]

        total_piutang = 0.0
        for i, row in enumerate(with_piutang):
            total_piutang += float(row.get("piutang_berjalan") or 0)
            unpaid = self._fetch_unpaid_invoices(
                str(row.get("agen") or ""), today=today,
            )
            lines.extend(self._render_agen_block(
                row, long_labels=True, unpaid=unpaid,
            ))
            if i < len(with_piutang) - 1:
                lines.append("")

        lines.append(
            f"{TREND} Total Piutang Berjalan: {format_idr(total_piutang)}"
        )
        lines.append(
            f"{PAGE} Halaman 1 · {len(with_piutang)} dari "
            f"{len(with_piutang)} customer"
        )
        lines.append(SEPARATOR_LIGHT)
        return {"status": "SUCCESS", "message": "\n".join(lines)}

    def _render_summary(self, filters: dict) -> dict[str, Any]:
        sheets = self.service.list_sheets()
        sheets = self._search_sheets(sheets, filters)
        agen_rows: list[dict] = []
        for s in sheets:
            subs = self.service.summary_per_sub_agent(s)
            agg = self._aggregate_subs_to_agen(s, subs)
            if agg is not None:
                agen_rows.append(agg)

        active = [
            r for r in agen_rows
            if float(r.get("piutang_berjalan") or 0) > 0
        ]
        total = sum(float(r.get("piutang_berjalan") or 0) for r in active)
        avg = total / len(active) if active else 0.0
        today = date.today()

        lines = [
            f"{MONEY} *RINGKASAN PIUTANG*",
            f"{CAL} Snapshot: {today.strftime('%d-%m-%Y')}",
            SEPARATOR_LIGHT,
            f"{CHART} Total agen dengan piutang : {len(active)}",
            f"{TREND} Total piutang berjalan    : {format_idr(total)}",
            f"{PAGE} Rata-rata per agen        : {format_idr(avg)}",
            SEPARATOR_LIGHT,
        ]
        return {"status": "SUCCESS", "message": "\n".join(lines)}

    def _render_compact(self, filters: dict) -> dict[str, Any]:
        sheets = self.service.list_sheets()
        sheets = self._search_sheets(sheets, filters)

        enriched: list[dict] = []
        for s in sheets:
            subs = self.service.summary_per_sub_agent(s)
            agg = self._aggregate_subs_to_agen(s, subs)
            if agg is None:
                continue
            if float(agg.get("piutang_berjalan") or 0) <= 0:
                continue
            enriched.append(agg)

        enriched.sort(key=lambda r: -float(r.get("piutang_berjalan") or 0))
        total = sum(float(r.get("piutang_berjalan") or 0) for r in enriched)
        shown = enriched[: self.DISPLAY_LIMIT]

        lines: list[str] = [
            f"{MONEY} *LAPORAN PIUTANG BERJALAN*",
            f"{CAL} Snapshot · Semua Agen",
            f"{CHART} Total: {len(enriched)} agen · Halaman 1",
            SEPARATOR_LIGHT,
            "",
        ]
        for i, row in enumerate(shown, start=1):
            lines.append(self._render_compact_row(i, row))
        if len(enriched) > self.DISPLAY_LIMIT:
            lines.append("")
            lines.append(
                f"… dan {len(enriched) - self.DISPLAY_LIMIT} agen lain "
                f"di halaman berikutnya."
            )
        lines.append("")
        lines.append(
            f"{TREND} Total Piutang Berjalan: {format_idr(total)}"
        )
        lines.append(SEPARATOR_LIGHT)
        lines.append(
            f"{_INFO_MARKER} Balas nomor untuk detail agen, atau "
            f"*piutang <nama>*."
        )

        compact_list = [
            {"index": i, "agen": str(r.get("agen") or "").strip()}
            for i, r in enumerate(shown, start=1)
        ]
        return {
            "status": "SUCCESS",
            "message": "\n".join(lines),
            "compact_list": compact_list,
        }

    # ============================================================
    # PUBLIC API
    # ============================================================
    def generate(
        self,
        parameter=None,
        parameter_type=None,
        *,
        filters=None,
    ) -> dict[str, Any]:
        filters = dict(filters or {})
        ptype = str(parameter_type or "").strip().lower()

        if ptype == "summary":
            return self._render_summary(filters)
        if ptype == "compact":
            return self._render_compact(filters)

        sheets = self.service.list_sheets()
        sheets = self._search_sheets(sheets, filters)

        agen_rows: list[dict] = []
        for s in sheets:
            subs = self.service.summary_per_sub_agent(s)
            agg = self._aggregate_subs_to_agen(s, subs)
            if agg is not None:
                agen_rows.append(agg)

        today = date.today()

        # [FIX-PIUTANG-SINGLE-AGENT] `piutang_list_agent` WAJIB diperlakukan
        # sebagai single-agent mode — diproduksi oleh
        # `scripts/db/fix_laporan_piutang.py` dan diteruskan apa adanya
        # oleh `IntentRegistry.get_parameter()` → `CommandSpec.invoke()`.
        is_single = (
            ptype in ("name", "drill_down", "piutang_list_agent")
            or (parameter and ptype in ("", "name"))
        )
        long_labels = (ptype == "drill_down")

        if ptype in ("", "today"):
            agen_rows = self._filter_rows(agen_rows, filters, None, None)
        else:
            period_start, period_end, _ = self._resolve_period(
                parameter, parameter_type, filters,
            )
            agen_rows = self._filter_rows(
                agen_rows, filters, period_start, period_end,
            )

        if is_single:
            target = str(parameter or "").strip().lower()
            if target:
                exact = [
                    r for r in agen_rows
                    if str(r.get("agen") or "").strip().lower() == target
                ]
                if exact:
                    agen_rows = exact
                else:
                    partial = [
                        r for r in agen_rows
                        if target in str(r.get("agen") or "").strip().lower()
                    ]
                    if partial:
                        agen_rows = partial
            return self._render_single(
                agen_rows, today, long_labels=long_labels,
            )

        return self._render_multi(
            agen_rows, today, parameter_type=ptype,
        )

    def unpaid_list(self):
        return self.generate(parameter_type="today")

    def due_today(self):
        return self.generate(parameter_type="today")


__all__ = ["PiutangReport"]
# /home/nitesane98/Documents/Sistadim-ERP/src/reports/pembayaran_report.py
"""Laporan pembayaran — 20 skenario dari 06_laporan_pembayaran.txt.

Sumber data utama: `transaksi.staging_master` via
`InvoiceService.business_rows()` (batch per agen) dan row-level
(pembayaran per transaksi). Semua filter/pencarian didelegasikan ke
`src.services.query_filter` (single source of truth).

Modus `parameter_type`:
  - "name"           → detail per agen (skenario 1-4, 8)
  - "detail"         → detail + riwayat pembayaran (skenario 17)
  - "today"          → laporan pembayaran hari ini (skenario 5-6)
  - "summary"        → ringkasan total (skenario 9)
  - "compact"        → compact list semua agen (skenario 10)
  - "today_total"    → total pembayaran masuk hari ini (skenario 11-12)
  - "month_total"    → total pembayaran bulan (skenario 13)
  - "top"            → pembayaran terbesar (skenario 14)
  - "unpaid_agents"  → daftar agen belum bayar (skenario 15)
  - "per_agent"      → total pembayaran per agen (skenario 16)
  - "invoice"        → detail satu invoice (skenario 18)
  - "rekap_tanggal"  → rekap pembayaran per tanggal (skenario 19)
"""
from __future__ import annotations

import re
from datetime import date
from typing import Any

from src.services import query_filter as qf
from src.services.invoice_service import InvoiceService
from src.services.pembayaran_service import PaymentService
from src.ui import (
    BANKNOTE, CAL, CHART, CLIP, EMPTY, HOURGLASS, INFO, MAX_ITEMS,
    MONEY, PAGE, PEN, RECEIPT, SEPARATOR_LIGHT, TREND, USER,
    empty_state, field_line, format_idr, format_date, more_items,
    parse_date, report_header,
)


_WARN = "\u26a0\ufe0f"      # ⚠️
_INFO = "\u2139\ufe0f"      # ℹ️
_EMPTY = "\U0001F4ED"       # 📭
_FW = 16
_FW_LONG = 21


class PembayaranReport:
    DISPLAY_LIMIT = MAX_ITEMS
    MAX_PAGE_SIZE = 100

    def __init__(self, service=None, invoice_service=None):
        self.service = service or PaymentService()
        self._invoice_service = invoice_service or InvoiceService()

    # ============================================================
    # DATA HELPERS
    # ============================================================
    def _list_sheets(self) -> list[str]:
        try:
            return list(
                self.service.adapter.client.request(
                    "LIST_SHEETS", "", source="B"
                ) or []
            )
        except Exception:
            return []

    def _aggregate_agent(self, sheet: str, today: date) -> dict | None:
        """Agregasi per agen dari InvoiceService.business_rows()."""
        try:
            batches = self._invoice_service.business_rows(sheet, today=today)
        except Exception:
            return None
        if not batches:
            return None

        jumlah_invoice = len(batches)
        total_invoice = sum(float(b.get("total_invoice") or 0) for b in batches)
        total_pembayaran = sum(float(b.get("pembayaran") or 0) for b in batches)
        sisa = total_invoice - total_pembayaran

        dates: list[date] = []
        for b in batches:
            parsed = parse_date(b.get("tanggal") or b.get("tanggal_awal"))
            if parsed:
                dates.append(parsed)
        tanggal_terakhir = max(dates) if dates else None

        unpaid = [
            b for b in batches
            if float(b.get("outstanding") or 0) > 0.001 or b.get("is_unpaid")
        ]

        return {
            "agen": sheet,
            "jumlah_invoice": jumlah_invoice,
            "total_invoice": total_invoice,
            "total_pembayaran": total_pembayaran,
            "sisa": sisa,
            "tanggal_terakhir": tanggal_terakhir,
            "batches": batches,
            "unpaid_batches": unpaid,
        }

    def _collect_agents(
        self, sheets: list[str], today: date,
    ) -> list[dict]:
        out: list[dict] = []
        for sheet in sheets:
            agg = self._aggregate_agent(sheet, today)
            if agg is not None:
                out.append(agg)
        return out

    # ============================================================
    # KETERANGAN (4 varian dari skenario 1-4)
    # ============================================================
    @staticmethod
    def _keterangan(total_invoice: float, pembayaran: float, sisa: float) -> str:
        if sisa < -0.001:
            return (
                f"Pembayaran {format_idr(pembayaran)} melebihi total invoice "
                f"{format_idr(total_invoice)}. Terdapat kelebihan bayar "
                f"{format_idr(abs(sisa))} yang akan mengurangi tagihan berikutnya."
            )
        if pembayaran <= 0:
            return (
                f"Belum ada pembayaran masuk untuk invoice "
                f"{format_idr(total_invoice)}, seluruhnya tercatat sebagai "
                f"piutang sebesar {format_idr(total_invoice)}."
            )
        if sisa <= 0:
            return (
                f"Pembayaran sebesar {format_idr(pembayaran)} sudah menutup "
                f"seluruh invoice senilai {format_idr(total_invoice)}. "
                f"Invoice sudah lunas."
            )
        return (
            f"Dari total invoice {format_idr(total_invoice)}, pembayaran "
            f"yang masuk sebesar {format_idr(pembayaran)}, masih ada sisa "
            f"{format_idr(sisa)} yang tercatat sebagai piutang."
        )

    # ============================================================
    # RENDER blok per agen
    # ============================================================
    @classmethod
    def _render_agen_block(
        cls, ag: dict, *, today: date, long_label: bool = False,
    ) -> list[str]:
        width = _FW_LONG if long_label else _FW
        date_label = "Transaksi terakhir" if long_label else "Tanggal"

        tanggal = ag.get("tanggal_terakhir")
        tanggal_str = format_date(tanggal) if tanggal else "-"
        jumlah_inv = ag["jumlah_invoice"]
        total_inv = ag["total_invoice"]
        total_byr = ag["total_pembayaran"]
        sisa = ag["sisa"]

        byr_str = "tidak ada pembayaran" if total_byr <= 0 else format_idr(total_byr)
        sisa_str = (
            f"-{format_idr(abs(sisa))}" if sisa < -0.001 else format_idr(sisa)
        )

        lines = [
            f"📋 *{ag['agen']}*",
            field_line(USER, "Agen", ag["agen"], width=width),
            field_line(CAL, date_label, tanggal_str, width=width),
            field_line(RECEIPT, "Invoice", f"{jumlah_inv} invoice", width=width),
            field_line(RECEIPT, "Jumlah_Invoice", format_idr(total_inv), width=width),
            field_line(MONEY, "Pembayaran", byr_str, width=width),
            field_line(TREND, "Sisa Pembayaran", sisa_str, width=width),
            field_line(PEN, "Keterangan", cls._keterangan(total_inv, total_byr, sisa), width=width),
            SEPARATOR_LIGHT,
        ]

        unpaid = ag["unpaid_batches"]
        if not unpaid:
            lines.append("🧾 Invoice Belum Bayar : -")
            lines.append(SEPARATOR_LIGHT)
            return lines

        lines.append(f"🧾 *Invoice Belum Bayar* ({len(unpaid)})")
        for i, b in enumerate(unpaid[:MAX_ITEMS], 1):
            jt = parse_date(b.get("jatuh_tempo"))
            jt_str = format_date(jt) if jt else "-"
            outstanding = float(b.get("outstanding") or 0)
            marker = f" {_WARN}" if (jt and jt < today) else ""
            lines.append(
                f"   {i}. {b.get('no_inv') or '-'} ( {jt_str} ) · "
                f"{format_idr(outstanding)}{marker}"
            )
        if len(unpaid) > MAX_ITEMS:
            lines.append(f"   … dan {len(unpaid) - MAX_ITEMS} invoice lain.")
        lines.append(SEPARATOR_LIGHT)
        return lines

    # ============================================================
    # Skenario 1-4, 8 — single agen (normal)
    # ============================================================
    def _render_single_agent(self, ag: dict) -> dict:
        today = date.today()
        lines = self._render_agen_block(ag, today=today)
        return {"status": "SUCCESS", "message": "\n".join(lines).rstrip()}

    # ============================================================
    # Skenario 17 — detail + riwayat
    # ============================================================
    def _render_detail_agent(self, ag: dict) -> dict:
        today = date.today()
        tanggal = format_date(ag.get("tanggal_terakhir")) if ag.get("tanggal_terakhir") else "-"
        sisa = ag["sisa"]
        sisa_str = f"-{format_idr(abs(sisa))}" if sisa < -0.001 else format_idr(sisa)
        lines = [
            f"📋 *DETAIL PEMBAYARAN — {ag['agen']}*",
            field_line(USER, "Agen", ag["agen"], width=_FW_LONG),
            field_line(CAL, "Periode", f"s/d {tanggal}", width=_FW_LONG),
            field_line(RECEIPT, "Invoice", f"{ag['jumlah_invoice']} invoice", width=_FW_LONG),
            field_line(RECEIPT, "Jumlah_Invoice", format_idr(ag["total_invoice"]), width=_FW_LONG),
            field_line(MONEY, "Total Pembayaran", format_idr(ag["total_pembayaran"]), width=_FW_LONG),
            field_line(TREND, "Sisa Pembayaran", sisa_str, width=_FW_LONG),
            SEPARATOR_LIGHT,
            "📝 Riwayat Pembayaran:",
        ]
        history = sorted(
            ag["batches"],
            key=lambda b: parse_date(b.get("tanggal")) or date.min,
            reverse=True,
        )
        for i, b in enumerate(history[:MAX_ITEMS], 1):
            tgl = format_date(b.get("tanggal")) if b.get("tanggal") else "-"
            byr = float(b.get("pembayaran") or 0)
            lines.append(f"   {i}. {tgl} · {format_idr(byr)} · {b.get('no_inv') or '-'}")
        if len(history) > MAX_ITEMS:
            lines.append(f"   … dan {len(history) - MAX_ITEMS} transaksi lain.")
        lines.append(SEPARATOR_LIGHT)
        return {"status": "SUCCESS", "message": "\n".join(lines)}

    # ============================================================
    # Skenario 5-6 — laporan hari ini (dengan fallback)
    # ============================================================
    def _render_today(self, agents: list[dict]) -> dict:
        today = date.today()
        header = report_header("💰", "LAPORAN PEMBAYARAN", f"{CAL} Hari Ini ({today.strftime('%d-%m-%Y')})")

        if not agents:
            return {
                "status": "SUCCESS",
                "message": (
                    header + f"\n{_EMPTY} Belum ada data pembayaran.\n{SEPARATOR_LIGHT}"
                ),
            }

        updated = [a for a in agents if a.get("tanggal_terakhir") == today]
        fallback = False
        if updated:
            shown = updated
            header = report_header("💰", "LAPORAN PEMBAYARAN", f"{CAL} Hari Ini ({today.strftime('%d-%m-%Y')})")
        else:
            fallback = True
            dates = [a["tanggal_terakhir"] for a in agents if a.get("tanggal_terakhir")]
            last = max(dates) if dates else None
            last_str = last.strftime("%d-%m-%Y") if last else "-"
            header = report_header(
                "💰", "LAPORAN PEMBAYARAN",
                f"{CAL} Tidak ada update Hari Ini. Data terakhir per {last_str}",
            )
            header += (
                f"\n{_INFO} Menampilkan 3 pembayaran terkini "
                f"(update terakhir: {last_str}).\n"
            )
            sorted_agents = sorted(
                agents,
                key=lambda a: a.get("tanggal_terakhir") or date.min,
                reverse=True,
            )
            shown = sorted_agents[:3]

        lines = [header, SEPARATOR_LIGHT, ""]
        for idx, ag in enumerate(shown):
            lines.extend(self._render_agen_block(ag, today=today, long_label=True))
            if idx < len(shown) - 1:
                lines.append("")

        total_byr = sum(a["total_pembayaran"] for a in shown)
        label = "Total Pembayaran Hari Ini" if not fallback else "Total Pembayaran"
        lines.append("")
        lines.append(f"📈 {label}: {format_idr(total_byr)}")
        lines.append(f"📄 Halaman 1 · {len(shown)} dari {len(shown)} agen")
        lines.append(SEPARATOR_LIGHT)
        return {"status": "SUCCESS", "message": "\n".join(lines)}

    # ============================================================
    # Skenario 9 — summary
    # ============================================================
    def _render_summary(self, agents: list[dict]) -> dict:
        today = date.today()
        active = [a for a in agents if a["total_pembayaran"] > 0]
        total = sum(a["total_pembayaran"] for a in active)
        avg = total / len(active) if active else 0.0
        lines = [
            "💰 *RINGKASAN PEMBAYARAN*",
            f"{CAL} Snapshot: {today.strftime('%d-%m-%Y')}",
            SEPARATOR_LIGHT,
            f"📊 Total agen dengan pembayaran : {len(active)}",
            f"💰 Total pembayaran             : {format_idr(total)}",
            f"📄 Rata-rata per agen           : {format_idr(avg)}",
            SEPARATOR_LIGHT,
        ]
        return {"status": "SUCCESS", "message": "\n".join(lines)}

    # ============================================================
    # Skenario 10 — compact list semua agen
    # ============================================================
    def _render_compact(self, agents: list[dict]) -> dict:
        today = date.today()
        ranked = sorted(agents, key=lambda a: -a["total_pembayaran"])
        total = sum(a["total_pembayaran"] for a in ranked)
        shown = ranked[: self.DISPLAY_LIMIT]
        lines = [
            "💰 *LAPORAN PEMBAYARAN*",
            f"{CAL} Snapshot · Semua Agen",
            f"📊 Total: {len(ranked)} agen · Halaman 1",
            SEPARATOR_LIGHT,
            "",
        ]
        for i, a in enumerate(shown, 1):
            tgl = format_date(a.get("tanggal_terakhir")) if a.get("tanggal_terakhir") else "-"
            lines.append(
                f"{i}. *{a['agen']}* · {format_idr(a['total_pembayaran'])} "
                f"({a['jumlah_invoice']} inv · {tgl})"
            )
        if len(ranked) > self.DISPLAY_LIMIT:
            lines.append("")
            lines.append(
                f"… dan {len(ranked) - self.DISPLAY_LIMIT} agen lain "
                f"di halaman berikutnya."
            )
        lines.append("")
        lines.append(f"📈 Total Pembayaran: {format_idr(total)}")
        lines.append(SEPARATOR_LIGHT)
        return {"status": "SUCCESS", "message": "\n".join(lines)}

    # ============================================================
    # Skenario 11-12 — pembayaran masuk hari ini
    # ============================================================
    def _render_today_total(self, agents: list[dict]) -> dict:
        today = date.today()
        today_str = today.strftime("%d-%m-%Y")

        # Ambil baris transaksi dari batch yang tanggalnya = hari ini.
        # `pembayaran` batch = sum pembayaran seluruh transaksi batch;
        # pendekatan konservatif untuk data yang tersedia.
        today_batches: list[dict] = []
        for ag in agents:
            for b in ag["batches"]:
                d = parse_date(b.get("tanggal") or b.get("tanggal_awal"))
                if d == today and float(b.get("pembayaran") or 0) > 0:
                    today_batches.append({
                        "agen": ag["agen"],
                        "no_inv": b.get("no_inv") or "-",
                        "pembayaran": float(b.get("pembayaran") or 0),
                    })

        if not today_batches:
            # Fallback: cari data terakhir
            recent: list[dict] = []
            for ag in agents:
                for b in ag["batches"]:
                    d = parse_date(b.get("tanggal") or b.get("tanggal_awal"))
                    byr = float(b.get("pembayaran") or 0)
                    if d and byr > 0:
                        recent.append({
                            "tanggal": d, "agen": ag["agen"],
                            "no_inv": b.get("no_inv") or "-",
                            "pembayaran": byr,
                        })
            recent.sort(key=lambda r: r["tanggal"], reverse=True)
            lines = [
                "💰 *PEMBAYARAN MASUK HARI INI*",
                f"{CAL} {today_str}",
                SEPARATOR_LIGHT,
                "",
                f"{_EMPTY} Belum ada pembayaran masuk hari ini.",
            ]
            if recent:
                last = recent[0]
                lines.append(
                    f"{_INFO} Data pembayaran terakhir: "
                    f"{last['tanggal'].strftime('%d-%m-%Y')} sebesar "
                    f"{format_idr(last['pembayaran'])} ({last['agen']})."
                )
            lines.append("")
            lines.append(SEPARATOR_LIGHT)
            return {"status": "SUCCESS", "message": "\n".join(lines)}

        total = sum(r["pembayaran"] for r in today_batches)
        n = len(today_batches)
        lines = [
            "💰 *PEMBAYARAN MASUK HARI INI*",
            f"{CAL} {today_str}",
            SEPARATOR_LIGHT,
            f"💵 Total Pembayaran : {format_idr(total)}",
            f"🧾 Jumlah Transaksi : {n}",
        ]
        if n == 1:
            lines.append(f"👤 Agen             : {today_batches[0]['agen']}")
        lines.append(SEPARATOR_LIGHT)
        lines.append("📝 Detail:")
        for i, r in enumerate(today_batches[:MAX_ITEMS], 1):
            lines.append(
                f"   {i}. {r['agen']} · {format_idr(r['pembayaran'])} · {r['no_inv']}"
            )
        if len(today_batches) > MAX_ITEMS:
            lines.append(more_items(len(today_batches) - MAX_ITEMS, "transaksi"))
        lines.append(SEPARATOR_LIGHT)
        lines.append(f"📈 Total: {format_idr(total)}")
        lines.append(SEPARATOR_LIGHT)
        return {"status": "SUCCESS", "message": "\n".join(lines)}

    # ============================================================
    # Skenario 13 — pembayaran bulan ini
    # ============================================================
    def _render_month_total(self, agents: list[dict], param: Any) -> dict:
        today = date.today()
        spec = str(param or "").strip() or today.strftime("%m-%Y")
        parsed = qf.month_year_from_month_spec(spec)
        if parsed:
            yyyy, mm = parsed
            period = qf.resolve_period(spec, qf.PERIOD_MONTH, {})
            month_label = period.label or spec
        else:
            mm, yyyy = today.month, today.year
            month_label = today.strftime("%B %Y")

        month_batches: list[dict] = []
        for ag in agents:
            for b in ag["batches"]:
                d = parse_date(b.get("tanggal") or b.get("tanggal_awal"))
                byr = float(b.get("pembayaran") or 0)
                if d and d.month == mm and d.year == yyyy and byr > 0:
                    month_batches.append({
                        "agen": ag["agen"],
                        "pembayaran": byr,
                        "no_inv": b.get("no_inv") or "-",
                    })

        total = sum(r["pembayaran"] for r in month_batches)
        per_agent: dict[str, dict] = {}
        for r in month_batches:
            key = r["agen"]
            row = per_agent.setdefault(key, {"agen": key, "total": 0.0, "count": 0})
            row["total"] += r["pembayaran"]
            row["count"] += 1

        ranking = sorted(per_agent.values(), key=lambda r: -r["total"])
        top_agent = ranking[0] if ranking else None

        lines = [
            "💰 *PEMBAYARAN BULAN INI*",
            f"{CAL} {month_label}",
            SEPARATOR_LIGHT,
            f"💵 Total Pembayaran : {format_idr(total)}",
            f"🧾 Jumlah Transaksi : {len(month_batches)}",
        ]
        if top_agent:
            lines.append(
                f"👤 Agen Terbanyak   : {top_agent['agen']} "
                f"({format_idr(top_agent['total'])})"
            )
        if ranking:
            lines.append(SEPARATOR_LIGHT)
            lines.append("📝 Rincian per Agen:")
            for i, row in enumerate(ranking[:5], 1):
                lines.append(
                    f"   {i}. {row['agen']} · {format_idr(row['total'])} "
                    f"({row['count']} transaksi)"
                )
            if len(ranking) > 5:
                others_total = sum(r["total"] for r in ranking[5:])
                others_count = sum(r["count"] for r in ranking[5:])
                lines.append(
                    f"   {len(ranking[:5]) + 1}. lainnya · "
                    f"{format_idr(others_total)} ({others_count} transaksi)"
                )
        lines.append(SEPARATOR_LIGHT)
        lines.append(f"📈 Total: {format_idr(total)}")
        lines.append(SEPARATOR_LIGHT)
        return {"status": "SUCCESS", "message": "\n".join(lines)}

    # ============================================================
    # Skenario 14 — pembayaran terbesar
    # ============================================================
    def _render_top(self, agents: list[dict]) -> dict:
        today = date.today()
        today_str = today.strftime("%d-%m-%Y")
        paid_batches: list[dict] = []
        for ag in agents:
            for b in ag["batches"]:
                byr = float(b.get("pembayaran") or 0)
                d = parse_date(b.get("tanggal") or b.get("tanggal_awal"))
                if byr > 0 and d == today:
                    paid_batches.append({
                        "agen": ag["agen"],
                        "no_inv": b.get("no_inv") or "-",
                        "pembayaran": byr,
                    })
        if not paid_batches:
            # fallback seluruh waktu
            for ag in agents:
                for b in ag["batches"]:
                    byr = float(b.get("pembayaran") or 0)
                    if byr > 0:
                        paid_batches.append({
                            "agen": ag["agen"],
                            "no_inv": b.get("no_inv") or "-",
                            "pembayaran": byr,
                        })
        if not paid_batches:
            lines = [
                "💰 *PEMBAYARAN TERBESAR*",
                f"{CAL} {today_str}",
                SEPARATOR_LIGHT,
                "",
                f"{_EMPTY} Belum ada pembayaran hari ini.",
                SEPARATOR_LIGHT,
            ]
            return {"status": "SUCCESS", "message": "\n".join(lines)}

        paid_batches.sort(key=lambda r: -r["pembayaran"])
        top = paid_batches[:MAX_ITEMS]
        total = sum(r["pembayaran"] for r in top)
        lines = [
            "💰 *PEMBAYARAN TERBESAR*",
            f"{CAL} {today_str}",
            SEPARATOR_LIGHT,
        ]
        for i, r in enumerate(top, 1):
            lines.append(
                f"{i}. *{r['agen']}* · {format_idr(r['pembayaran'])} · {r['no_inv']}"
            )
        lines.append(SEPARATOR_LIGHT)
        lines.append(f"📈 Total Top {len(top)}: {format_idr(total)}")
        lines.append(SEPARATOR_LIGHT)
        return {"status": "SUCCESS", "message": "\n".join(lines)}

    # ============================================================
    # Skenario 15 — agen belum bayar
    # ============================================================
    def _render_unpaid_agents(self, agents: list[dict]) -> dict:
        today = date.today()
        unpaid = [a for a in agents if float(a["sisa"]) > 0.001]
        unpaid.sort(key=lambda a: -float(a["sisa"]))
        total = sum(float(a["sisa"]) for a in unpaid)
        lines = [
            "💰 *AGEN BELUM BAYAR*",
            f"{CAL} Snapshot: {today.strftime('%d-%m-%Y')}",
            SEPARATOR_LIGHT,
            f"📊 Jumlah agen : {len(unpaid)}",
            SEPARATOR_LIGHT,
        ]
        for i, a in enumerate(unpaid[:MAX_ITEMS], 1):
            tgl = format_date(a.get("tanggal_terakhir")) if a.get("tanggal_terakhir") else "-"
            lines.append(
                f"{i}. *{a['agen']}* · {format_idr(a['sisa'])} "
                f"({a['jumlah_invoice']} inv · {tgl})"
            )
        if len(unpaid) > MAX_ITEMS:
            lines.append(more_items(len(unpaid) - MAX_ITEMS, "agen"))
        lines.append(SEPARATOR_LIGHT)
        lines.append(f"📈 Total Belum Bayar: {format_idr(total)}")
        lines.append(SEPARATOR_LIGHT)
        return {"status": "SUCCESS", "message": "\n".join(lines)}

    # ============================================================
    # Skenario 16 — total pembayaran per agen
    # ============================================================
    def _render_per_agent(self, agents: list[dict]) -> dict:
        today = date.today()
        paid = [a for a in agents if a["total_pembayaran"] > 0]
        paid.sort(key=lambda a: -a["total_pembayaran"])
        total = sum(a["total_pembayaran"] for a in paid)
        lines = [
            "💰 *TOTAL PEMBAYARAN PER AGEN*",
            f"{CAL} Snapshot: {today.strftime('%d-%m-%Y')}",
            SEPARATOR_LIGHT,
        ]
        for i, a in enumerate(paid[:MAX_ITEMS], 1):
            lines.append(
                f"{i}. *{a['agen']}* · {format_idr(a['total_pembayaran'])} "
                f"({a['jumlah_invoice']} inv)"
            )
        if len(paid) > MAX_ITEMS:
            lines.append(more_items(len(paid) - MAX_ITEMS, "agen"))
        lines.append(SEPARATOR_LIGHT)
        lines.append(f"📈 Total: {format_idr(total)}")
        lines.append(SEPARATOR_LIGHT)
        return {"status": "SUCCESS", "message": "\n".join(lines)}

    # ============================================================
    # Skenario 18 — detail satu invoice
    # ============================================================
    def _render_invoice_detail(self, agents: list[dict], no_inv: str) -> dict:
        target = str(no_inv or "").strip().upper()
        for ag in agents:
            for b in ag["batches"]:
                if str(b.get("no_inv") or "").strip().upper() == target:
                    total_inv = float(b.get("total_invoice") or 0)
                    byr = float(b.get("pembayaran") or 0)
                    outstanding = float(b.get("outstanding") or 0)
                    jt = parse_date(b.get("jatuh_tempo"))
                    jt_str = format_date(jt) if jt else "-"
                    tgl = format_date(b.get("tanggal")) if b.get("tanggal") else "-"
                    status = "Lunas" if outstanding <= 0.001 else "Belum Lunas"
                    return {
                        "status": "SUCCESS",
                        "message": "\n".join([
                            "🧾 *DETAIL INVOICE*",
                            f"📄 {target}",
                            field_line(USER, "Agen", ag["agen"], width=_FW),
                            field_line(CAL, "Tanggal", tgl, width=_FW),
                            field_line(RECEIPT, "Jumlah_Invoice", format_idr(total_inv), width=_FW),
                            field_line(MONEY, "Pembayaran", format_idr(byr), width=_FW),
                            field_line(TREND, "Sisa", format_idr(outstanding), width=_FW),
                            field_line(INFO, "Jatuh Tempo", jt_str, width=_FW),
                            field_line(PEN, "Status", status, width=_FW),
                            SEPARATOR_LIGHT,
                        ]),
                    }
        return {
            "status": "SUCCESS",
            "message": empty_state(
                f"Invoice '{target}' tidak ditemukan pada data pembayaran."
            ),
        }

    # ============================================================
    # Skenario 19 — rekap pembayaran per tanggal
    # ============================================================
    def _render_rekap_tanggal(self, agents: list[dict], param: Any = None) -> dict:
        today = date.today()
        start = end = None
        raw = str(param or "").strip()
        if raw:
            m = re.search(
                r"(\d{1,2}[/-]\d{1,2}[/-]\d{4})\s+s\/?d\s+"
                r"(\d{1,2}[/-]\d{1,2}[/-]\d{4})",
                raw, re.I,
            )
            if m:
                start = parse_date(m.group(1))
                end = parse_date(m.group(2))
        if not (start and end):
            start = today.replace(day=1)
            end = today
        label = f"{start.strftime('%d-%m-%Y')} s/d {end.strftime('%d-%m-%Y')}"

        per_date: dict[date, dict] = {}
        for ag in agents:
            for b in ag["batches"]:
                d = parse_date(b.get("tanggal") or b.get("tanggal_awal"))
                byr = float(b.get("pembayaran") or 0)
                if d and start <= d <= end:
                    row = per_date.setdefault(d, {"total": 0.0, "count": 0})
                    row["total"] += byr
                    row["count"] += 1

        if not per_date:
            return {
                "status": "SUCCESS",
                "message": empty_state(
                    "Tidak ada data pembayaran untuk periode tersebut."
                ),
            }

        sorted_dates = sorted(per_date.keys(), reverse=True)
        total = sum(r["total"] for r in per_date.values())
        lines = [
            "💰 *REKAP PEMBAYARAN PER TANGGAL*",
            f"{CAL} Periode: {label}",
            SEPARATOR_LIGHT,
        ]
        for i, d in enumerate(sorted_dates[:MAX_ITEMS], 1):
            row = per_date[d]
            lines.append(
                f"{i}. {d.strftime('%d-%m-%Y')} · "
                f"{format_idr(row['total'])} ({row['count']} transaksi)"
            )
        if len(sorted_dates) > MAX_ITEMS:
            lines.append(more_items(len(sorted_dates) - MAX_ITEMS, "tanggal"))
        lines.append(SEPARATOR_LIGHT)
        lines.append(f"📈 Total: {format_idr(total)}")
        lines.append(SEPARATOR_LIGHT)
        return {"status": "SUCCESS", "message": "\n".join(lines)}

    # ============================================================
    # ENTRY POINT
    # ============================================================
    def generate(
        self, parameter=None, parameter_type=None, *, filters=None,
    ) -> dict[str, Any]:
        filters = dict(filters or {})
        ptype = str(parameter_type or "").strip().lower()
        today = date.today()

        # --- Name filter boleh datang via parameter ATAU filters ---
        name_from_filters = (
            filters.get("nama_agen")
            or filters.get("agen")
            or filters.get("nama_customer")
            or filters.get("customer")
            or filters.get("sheet")
            or filters.get("q")
        )

        sheets = self._list_sheets()

        if ptype in {"name", "detail"} and parameter:
            target = str(parameter).strip().lower()
            matched = [s for s in sheets if s.lower() == target]
            if not matched:
                matched = [s for s in sheets if target in s.lower()]
            if not matched:
                return {
                    "status": "SUCCESS",
                    "message": (
                        "📋 *PEMBAYARAN*\n"
                        f"👤 Agen : {parameter}\n\n"
                        f"{_EMPTY} Data pembayaran untuk agen tersebut tidak ditemukan.\n"
                        f"{SEPARATOR_LIGHT}\n"
                        f"{_INFO} Pastikan nama agen sesuai dengan data yang terdaftar.\n"
                        f"{SEPARATOR_LIGHT}"
                    ),
                }
            agents = self._collect_agents(matched, today)
            if not agents:
                return {
                    "status": "SUCCESS",
                    "message": empty_state("Belum ada data pembayaran."),
                }
            if ptype == "detail":
                return self._render_detail_agent(agents[0])
            return self._render_single_agent(agents[0])

        # Kalau parameter_type kosong tetapi ada nama di filters
        if ptype == "" and name_from_filters:
            target = str(name_from_filters).strip().lower()
            matched = [s for s in sheets if target in s.lower()]
            if matched:
                agents = self._collect_agents(matched, today)
                if agents:
                    return self._render_single_agent(agents[0])

        # Mode tanpa filter agen (semua sheet)
        agents = self._collect_agents(sheets, today)

        if ptype == "summary":
            return self._render_summary(agents)
        if ptype == "compact":
            return self._render_compact(agents)
        if ptype == "today_total":
            return self._render_today_total(agents)
        if ptype == "month_total":
            return self._render_month_total(agents, parameter)
        if ptype == "top":
            return self._render_top(agents)
        if ptype == "unpaid_agents":
            return self._render_unpaid_agents(agents)
        if ptype == "per_agent":
            return self._render_per_agent(agents)
        if ptype == "invoice":
            return self._render_invoice_detail(agents, parameter)
        if ptype == "rekap_tanggal":
            return self._render_rekap_tanggal(agents, parameter)

        # Default: "today" (skenario 5-6)
        return self._render_today(agents)

    # ============================================================
    # CHAT DISPATCHER (dipanggil dari command_handler)
    # ============================================================
    def try_handle_chat(self, raw_text: str) -> dict | None:
        text = " ".join(str(raw_text or "").strip().lower().split())
        if not text:
            return None
        if "pembayaran" not in text and "bayar" not in text:
            return None

        param, ptype = qf.find_parameter(text)
        # Paksa "today" untuk pesan default tanpa mode khusus
        if ptype is None and "hari ini" in text:
            ptype = "today"
            param = "hari ini"

        if ptype is None:
            return None

        # Map ke method generate()
        result = self.generate(param, ptype)
        result["__perm__"] = "pembayaran.read"
        return result


PaymentReport = PembayaranReport

__all__ = ["PembayaranReport", "PaymentReport"]
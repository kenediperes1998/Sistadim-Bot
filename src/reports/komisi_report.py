# /home/nitesane98/Documents/Sistadim-ERP/src/reports/komisi_report.py
"""Laporan komisi (format UI chat WhatsApp) — sumber `transaksi.staging_master`.

[FOKUS A — SUMBER DATA WAJIB]
    Seluruh baris mentah dibaca LANGSUNG dari `transaksi.staging_master`.
    Kolom fisik: master_id, tanggal, nama_agen, nama_customer, kristal,
    serut, harga, jumlah, debit, kredit, saldo, batch_id, batch_seq.
    Nilai TEXT diparsing via `query_filter.to_number`.

[SENTRALISASI QUERY_FILTER]
    Filter baris, agregasi, sortir, paginasi, resolusi periode — semuanya
    lewat `qf.*`. Modul ini tidak membaca SQL untuk tujuan filter.

[FIX-KOMISI-SALDO]
    saldo = debit − kredit, normalisasi ke 0 bila negatif. Konsisten
    dengan `08_laporan_komisi.txt` R20 dan contoh skenario 1–16.

[FIX-KOMISI-TEMPLATE-EXACT]
    Align dengan `08_laporan_komisi.txt`:
    * Filter line HANYA muncul bila ada filter eksplisit; TIDAK memuat
      "Periode: ..." (periode ada di header `📅`).
    * Filter line diposisikan SETELAH header, SEBELUM separator pertama.
    * Label: "Agen: X" untuk nama_agen; "Customer: X" untuk nama_customer
      atau sub_agent; "Pencarian: X" bila q tidak match keduanya.
    * parameter_type="name" memfilter kolom `nama_agen` (skenario 2).
    * Default sort = `agen` DESC (PUSPITEX > KAMAL > CITRA), sesuai
      skenario 1/4/9/13/14.
    * Klasifikasi q → Agen vs Customer berbasis isi data (bukan statis).
"""
from __future__ import annotations

import csv
import io
import re
from collections import defaultdict
from datetime import date, datetime
from typing import Any

from sqlalchemy import text

from src.database.connection import pg_engine
from src.services import query_filter as qf
from src.ui import (
    BANKNOTE, BOX, CAL, CARD, CHART, CLIP, CRYSTAL, ID, MAX_ITEMS,
    MONEY, PAGE, RECEIPT, SEPARATOR_LIGHT, TREND, USER,
    empty_state, field_line, format_date, format_idr, format_qty,
    more_items, parse_date, report_header,
)


_KOMISI_COL = qf.ColumnMap(
    date="tanggal",
    sheet="agen",
    agent="agen",
    sub_agent="sub_agen",
    customer="sub_agen",
    status=None,
    saldo="saldo_komisi",
    total_invoice="jumlah",
)
_SEARCH_COLUMNS: tuple[str, ...] = ("agen", "sub_agen")

# Default sort = agen DESC (sesuai skenario 1/4/9/13/14).
_DEFAULT_SORT_BY = "agen"
_DEFAULT_SORT_DIR = "desc"

# Mode dispatch dari qf.find_parameter. `komisi_*` di luar tabel ini
# dianggap sebagai pencarian (`q`) bila `parameter` tersedia.
_DISPATCH = {
    "komisi_summary", "komisi_totals", "komisi_by_agent",
    "komisi_this_month", "komisi_unpaid_compact", "komisi_paid_compact",
    "komisi_top_saldo", "komisi_top_komisi", "komisi_by_customer",
    "komisi_by_agent_customer", "komisi_by_date", "komisi_compare",
    "komisi_export", "komisi_send_recap", "komisi_by_rate",
    "komisi_detail_agent", "komisi_paid_invoices",
    "komisi_unpaid_no_payment", "komisi_validate",
}


class KomisiReport:
    """Laporan komisi per (agen, sub_agen) — sumber staging_master."""

    DISPLAY_LIMIT = MAX_ITEMS
    MAX_PAGE_SIZE = 100
    FIELD_WIDTH = 16
    TOP_LIMIT = 5

    CSV_HEADERS: tuple[str, ...] = (
        "tanggal", "nama_agen", "nama_customer", "kristal", "serut",
        "kuantitas", "harga", "jumlah", "batch_id", "batch_seq",
        "debit", "kredit", "saldo",
    )

    def __init__(self, engine=None):
        self._engine = engine or pg_engine

    # ============================================================
    # I/O — TIDAK BERUBAH
    # ============================================================
    def _read_staging_master(self) -> list[dict]:
        sql = text("""
            SELECT master_id, tanggal, nama_agen, nama_customer,
                   kristal, serut, harga, jumlah,
                   debit, kredit, saldo, komisi,
                   batch_id, batch_seq, catatan
              FROM transaksi.staging_master
             WHERE nama_agen IS NOT NULL AND nama_agen <> ''
             ORDER BY nama_agen, master_id
        """)
        with self._engine.connect() as conn:
            return [dict(r._mapping) for r in conn.execute(sql).fetchall()]

    @classmethod
    def _transform_raw(cls, raw_rows: list[dict]) -> list[dict]:
        out: list[dict] = []
        for r in raw_rows:
            kristal = float(qf.to_number(r.get("kristal")) or 0.0)
            serut = float(qf.to_number(r.get("serut")) or 0.0)
            harga = float(qf.to_number(r.get("harga")) or 0.0)
            jumlah = float(qf.to_number(r.get("jumlah")) or 0.0)
            debit = float(qf.to_number(r.get("debit")) or 0.0)
            kredit = float(qf.to_number(r.get("kredit")) or 0.0)
            tanggal = str(r.get("tanggal") or "").strip()
            agen = str(r.get("nama_agen") or "").strip()
            sub = str(r.get("nama_customer") or "").strip()
            batch_id = str(r.get("batch_id") or "").strip()
            batch_seq = int(r.get("batch_seq") or 0)
            try:
                master_id = int(r.get("master_id") or 0)
            except (TypeError, ValueError):
                master_id = 0
            record_id = (
                f"{tanggal}/{agen}/{sub}" if tanggal else f"-/{agen}/{sub}"
            )
            out.append({
                "master_id": master_id, "tanggal": tanggal,
                "agen": agen, "sheet": agen, "sub_agen": sub,
                "kristal": kristal, "serut": serut,
                "harga": harga, "jumlah": jumlah,
                "debit": debit, "kredit": kredit,
                "batch_id": batch_id, "batch_seq": batch_seq,
                "record_id": record_id, "row_number": master_id,
            })
        return out

    def _all_rows(self) -> list[dict]:
        try:
            return self._transform_raw(self._read_staging_master())
        except Exception:
            return []

    # ============================================================
    # AGREGASI — TIDAK BERUBAH
    # ============================================================
    @classmethod
    def _aggregate_per_sub_agen(cls, rows: list[dict]) -> list[dict]:
        out: list[dict] = []
        by_agen = qf.group_rows(rows, "sheet")
        for agen, agen_group in by_agen.items():
            by_cust = qf.group_rows(agen_group, "sub_agen")
            for cust, cust_group in by_cust.items():
                kristal = qf.aggregate_rows(cust_group, "kristal", op="sum")
                serut = qf.aggregate_rows(cust_group, "serut", op="sum")
                jumlah = qf.aggregate_rows(cust_group, "jumlah", op="sum")
                debit = qf.aggregate_rows(cust_group, "debit", op="sum")
                kredit = qf.aggregate_rows(cust_group, "kredit", op="sum")
                saldo = debit - kredit
                if saldo < 0:
                    saldo = 0.0
                sorted_by_mid = sorted(cust_group, key=lambda x: x["master_id"])
                latest = sorted_by_mid[-1] if sorted_by_mid else {}
                out.append({
                    "agen": agen, "sheet": agen, "sub_agen": cust,
                    "tanggal": str(latest.get("tanggal") or ""),
                    "kristal": kristal, "serut": serut,
                    "harga": float(latest.get("harga") or 0),
                    "jumlah": jumlah, "debit": debit, "kredit": kredit,
                    "saldo_komisi": saldo,
                    "transaction_count": len(cust_group),
                    "batch_id": str(latest.get("batch_id") or ""),
                    "batch_seq": int(latest.get("batch_seq") or 0),
                })
        return out

    @staticmethod
    def _aggregate_by_agen(rows: list[dict]) -> list[dict]:
        grouped = qf.group_rows(rows, "sheet")
        out: list[dict] = []
        for agen, group in grouped.items():
            debit = qf.aggregate_rows(group, "debit", op="sum")
            kredit = qf.aggregate_rows(group, "kredit", op="sum")
            jumlah = qf.aggregate_rows(group, "jumlah", op="sum")
            saldo = max(0.0, debit - kredit)
            out.append({
                "agen": agen, "transaction_count": len(group),
                "total_penjualan": jumlah, "debit": debit,
                "kredit": kredit, "saldo": saldo,
            })
        return out

    @staticmethod
    def _aggregate_by_agen_customer(rows: list[dict]) -> list[dict]:
        out: list[dict] = []
        by_agen = qf.group_rows(rows, "sheet")
        for agen, agen_group in by_agen.items():
            by_cust = qf.group_rows(agen_group, "sub_agen")
            for cust, cust_group in by_cust.items():
                debit = qf.aggregate_rows(cust_group, "debit", op="sum")
                kredit = qf.aggregate_rows(cust_group, "kredit", op="sum")
                saldo = max(0.0, debit - kredit)
                out.append({
                    "agen": agen, "customer": cust,
                    "debit": debit, "kredit": kredit, "saldo": saldo,
                    "transaction_count": len(cust_group),
                })
        return out

    @staticmethod
    def _aggregate_by_date(rows: list[dict]) -> list[dict]:
        grouped = qf.group_rows(rows, "tanggal")
        out: list[dict] = []
        for tanggal, group in grouped.items():
            debit = qf.aggregate_rows(group, "debit", op="sum")
            kredit = qf.aggregate_rows(group, "kredit", op="sum")
            saldo = max(0.0, debit - kredit)
            out.append({
                "tanggal": tanggal, "debit": debit, "kredit": kredit,
                "saldo": saldo, "transaction_count": len(group),
            })
        return out

    # ============================================================
    # RENDER — TIDAK BERUBAH (struktur blok)
    # ============================================================
    @staticmethod
    def _parse_batch(batch_id: Any) -> tuple[str, int]:
        raw = str(batch_id or "").strip()
        if not raw:
            return "-", 0
        num = raw.rpartition("-")[2] if "-" in raw else raw
        try:
            seq = int(num)
        except (TypeError, ValueError):
            return raw, 0
        return str(seq).zfill(3), seq

    @classmethod
    def _render_block(cls, r: dict) -> list[str]:
        agen = str(r.get("agen") or "-").strip() or "-"
        customer = str(r.get("sub_agen") or "-").strip() or "-"
        tanggal = format_date(r.get("tanggal")) if r.get("tanggal") else "-"
        record = (
            f"{tanggal}/{agen}/{customer}"
            if tanggal != "-" else f"-/{agen}/{customer}"
        )
        batch_num, batch_seq = cls._parse_batch(r.get("batch_id"))
        batch_display = (
            f"BATCH/{agen}/{batch_num} (seq {batch_seq})"
            if batch_num != "-" else "-"
        )
        kristal = float(r.get("kristal") or 0)
        serut = float(r.get("serut") or 0)
        return [
            f"{CLIP} *{agen}*",
            field_line(USER, "Customer", customer, width=cls.FIELD_WIDTH),
            field_line(CAL, "Tanggal", tanggal, width=cls.FIELD_WIDTH),
            field_line(ID, "Record", record, width=cls.FIELD_WIDTH),
            field_line(BOX, "Batch", batch_display, width=cls.FIELD_WIDTH),
            field_line(CRYSTAL, "Es Kristal",
                       f"{format_qty(kristal)} qty", width=cls.FIELD_WIDTH),
            field_line(CRYSTAL, "Es Serut",
                       f"{format_qty(serut)} qty", width=cls.FIELD_WIDTH),
            field_line(CRYSTAL, "Kuantitas",
                       f"{format_qty(kristal + serut)} qty", width=cls.FIELD_WIDTH),
            field_line(BANKNOTE, "Harga",
                       format_idr(r.get("harga")), width=cls.FIELD_WIDTH),
            field_line(RECEIPT, "Total",
                       format_idr(r.get("jumlah")), width=cls.FIELD_WIDTH),
            field_line(MONEY, "Debit",
                       format_idr(r.get("debit")), width=cls.FIELD_WIDTH),
            field_line(CARD, "Kredit",
                       format_idr(r.get("kredit")), width=cls.FIELD_WIDTH),
            field_line(CHART, "Saldo",
                       format_idr(r.get("saldo_komisi")), width=cls.FIELD_WIDTH),
            SEPARATOR_LIGHT,
        ]

    # ============================================================
    # RENDER — FILTER LINE (diperbarui, C.1 dalam scope A)
    # ============================================================
    @classmethod
    def _render_filters(cls, filters: dict, unfiltered_rows: list[dict]) -> str:
        """Format `🔎 A | B | C`.

        Aturan:
          * `nama_agen`/`agen`/`sheet` → "Agen: X"
          * `nama_customer`/`customer`/`sub_agent`/`sub_agen` → "Customer: X"
          * `q` → klasifikasi data-driven:
              - cocok dengan agen manapun → "Agen: X"
              - cocok dengan customer manapun → "Customer: X"
              - selain itu → "Pencarian: X"
          * TIDAK memuat "Periode: ..." — periode sudah ada di header.
        """
        bits: list[str] = []

        agen_set = {
            str(r.get("agen", "")).casefold()
            for r in unfiltered_rows if r.get("agen")
        }
        cust_set = {
            str(r.get("sub_agen", "")).casefold()
            for r in unfiltered_rows if r.get("sub_agen")
        }

        explicit_agen = (
            filters.get("nama_agen") or filters.get("agen")
            or filters.get("sheet")
        )
        if explicit_agen:
            bits.append(f"Agen: {explicit_agen}")
        else:
            explicit_cust = (
                filters.get("nama_customer") or filters.get("customer")
                or filters.get("sub_agent") or filters.get("sub_agen")
            )
            if explicit_cust:
                bits.append(f"Customer: {explicit_cust}")
            elif filters.get("q"):
                q = filters["q"]
                ql = str(q).casefold()
                if ql in agen_set:
                    bits.append(f"Agen: {q}")
                elif ql in cust_set:
                    bits.append(f"Customer: {q}")
                else:
                    bits.append(f"Pencarian: {q}")

        if filters.get("status"):
            bits.append(f"Status: {filters['status']}")
        if filters.get("min_saldo"):
            bits.append(f"Min: {filters['min_saldo']}")
        if filters.get("max_saldo"):
            bits.append(f"Maks: {filters['max_saldo']}")

        if not bits:
            return ""
        return "🔎 " + " | ".join(bits)

    @staticmethod
    def _to_int(value, default):
        try:
            n = int(value)
            return n if n > 0 else default
        except (TypeError, ValueError):
            return default

    # ============================================================
    # GENERATE — diperbarui (C.1 dalam scope A)
    # ============================================================
    def generate(self, parameter=None, parameter_type=None, *, filters=None):
        ptype = str(parameter_type or "").strip().lower()
        filters = dict(filters or {})

        dispatch = {
            "komisi_summary": lambda: self.summary(),
            "komisi_totals": lambda: self.totals(),
            "komisi_by_agent": lambda: self.by_agent(),
            "komisi_this_month": lambda: self.this_month(parameter),
            "komisi_unpaid_compact": lambda: self.unpaid_compact(),
            "komisi_paid_compact": lambda: self.paid_compact(),
            "komisi_top_saldo": lambda: self.top_saldo(
                self._to_int(parameter, self.TOP_LIMIT)),
            "komisi_top_komisi": lambda: self.top_komisi(
                self._to_int(parameter, self.TOP_LIMIT)),
            "komisi_by_customer": lambda: self.by_customer(),
            "komisi_by_agent_customer": lambda: self.by_agent_customer(),
            "komisi_by_date": lambda: self.by_date(parameter),
            "komisi_compare": lambda: self.compare_periods(),
            "komisi_export": lambda: self._render_export_message(
                str(parameter or "")),
            "komisi_send_recap": lambda: self.send_recap(),
            "komisi_by_rate": lambda: self.by_rate(
                qf.to_number(parameter) or 0),
            "komisi_detail_agent": lambda: self.detail_agent(
                str(parameter or "")),
            "komisi_paid_invoices": lambda: self.paid_invoices(),
            "komisi_unpaid_no_payment": lambda: self.unpaid_no_payment(),
            "komisi_validate": lambda: self.validate_saldo(),
        }
        if ptype in dispatch:
            return dispatch[ptype]()

        # [FIX-KOMISI-TEMPLATE-EXACT] Skenario 2: parameter_type="name"
        # memfilter kolom `nama_agen` (bukan nama_customer).
        if ptype == "name" and parameter:
            p = str(parameter).strip()
            has_explicit = any(
                filters.get(k) for k in (
                    "nama_customer", "customer", "sub_agent",
                    "sub_agen", "nama_agen", "agen", "sheet", "q",
                )
            )
            if p and not has_explicit:
                filters["nama_agen"] = p
                filters["sheet"] = p

        # [FIX-KOMISI-TEMPLATE-EXACT] `komisi_*` tak terdaftar + param →
        # dianggap pencarian `q` (mendukung skenario 15).
        elif ptype.startswith("komisi_") and parameter:
            filters.setdefault("q", str(parameter).strip())

        # Muat semua baris mentah yang sudah teragregasi.
        unfiltered = self._aggregate_per_sub_agen(self._all_rows())

        # Status filter — DITURUNKAN dari saldo (bukan kolom fisik).
        status = qf.norm(
            filters.get("status") or filters.get("status_komisi"),
        )
        if status in {"lunas", "cair"}:
            rows = [r for r in unfiltered
                    if float(r.get("saldo_komisi") or 0) == 0]
        elif status in {"semua", "all"}:
            rows = list(unfiltered)
        else:
            rows = [r for r in unfiltered
                    if float(r.get("saldo_komisi") or 0) > 0]

        if not rows:
            return {
                "status": "SUCCESS",
                "message": empty_state(
                    "Tidak ada data komisi untuk filter yang diminta."),
            }

        period = qf.resolve_period(parameter, parameter_type, filters)
        filtered = qf.filter_rows(
            rows, filters=filters, period=period, col=_KOMISI_COL,
            search_columns=_SEARCH_COLUMNS,
        )
        if not filtered:
            return {
                "status": "SUCCESS",
                "message": empty_state(
                    "Tidak ada data komisi untuk filter yang diminta."),
            }

        # [FIX-KOMISI-TEMPLATE-EXACT] Default sort agen DESC.
        sort_filters = dict(filters)
        if not sort_filters.get("sort_by") and not sort_filters.get("sort"):
            sort_filters["sort_by"] = _DEFAULT_SORT_BY
            sort_filters["sort_dir"] = _DEFAULT_SORT_DIR
        qf.sort_rows(
            filtered, sort_filters, _KOMISI_COL,
            default_sort=_DEFAULT_SORT_BY,
        )
        page = qf.paginate(
            filtered, filters,
            default_size=self.DISPLAY_LIMIT,
            max_size=self.MAX_PAGE_SIZE,
        )

        period_label = period.label or (
            str(parameter) if parameter else "Semua"
        )

        # [FIX-KOMISI-TEMPLATE-EXACT] Header → filter (opsional) → separator.
        lines: list[str] = [
            report_header(
                MONEY, "LAPORAN KOMISI", f"{CAL} {period_label}"),
        ]
        filter_line = self._render_filters(filters, unfiltered)
        if filter_line:
            lines.append(filter_line)
        lines.append(SEPARATOR_LIGHT)

        total_saldo = 0.0
        for idx, r in enumerate(page.rows):
            total_saldo += float(r.get("saldo_komisi") or 0)
            lines.append("")
            lines.extend(self._render_block(r))
            if idx < len(page.rows) - 1:
                lines.append("")

        if page.hidden > 0:
            lines.append(more_items(page.hidden, "sub agen"))
            lines.append(SEPARATOR_LIGHT)

        lines += [
            "",
            f"{CHART} Total Saldo: {format_idr(total_saldo)}",
            f"{PAGE} Halaman {page.page} · "
            f"{len(page.rows)} dari {page.total} agen",
            SEPARATOR_LIGHT,
        ]
        return {"status": "SUCCESS", "message": "\n".join(lines)}

    def unpaid_list(self):
        """Komisi belum dicairkan (saldo > 0)."""
        return self.generate(filters={"status": "BELUM CAIR"})

    # ============================================================
    # R1..R20 — IMPLEMENTASI (menggantikan placeholder sebelumnya).
    #
    # Sumber data : `self._all_rows()` → `transaksi.staging_master`
    #               via `_read_staging_master` / `_transform_raw`.
    # Agregasi    : helper existing `_aggregate_per_sub_agen`,
    #               `_aggregate_by_agen`, `_aggregate_by_agen_customer`,
    #               `_aggregate_by_date`.
    # Filter/sort : `qf.aggregate_rows`, `qf.filter_rows`,
    #               `qf.top_n_rows`, `qf.resolve_period`, `qf.parse_date`.
    # Format      : mengikuti 08_laporan_komisi.txt R1..R20.
    # ============================================================

    @staticmethod
    def _snapshot_label() -> str:
        return date.today().strftime("%d-%m-%Y")

    # --- R1 --------------------------------------------------------
    def summary(self) -> dict[str, Any]:
        rows = self._all_rows()
        if not rows:
            return {
                "status": "SUCCESS",
                "message": empty_state("Belum ada data komisi."),
            }
        subs = self._aggregate_per_sub_agen(rows)
        agens = {s["agen"] for s in subs}
        total_jumlah = qf.aggregate_rows(subs, "jumlah", op="sum")
        total_debit = qf.aggregate_rows(subs, "debit", op="sum")
        total_kredit = qf.aggregate_rows(subs, "kredit", op="sum")
        total_saldo = qf.aggregate_rows(subs, "saldo_komisi", op="sum")
        ranked = sorted(subs, key=lambda s: -float(s["saldo_komisi"]))
        top3 = ranked[:3]
        lines = [
            f"{MONEY} *RINGKASAN KOMISI*",
            f"{CAL} Snapshot: {self._snapshot_label()}",
            SEPARATOR_LIGHT,
            f"{CHART} Total Agen       : {len(agens)}",
            f"{RECEIPT} Jumlah Transaksi : {len(rows)}",
            f"{BANKNOTE} Total Penjualan  : {format_idr(total_jumlah)}",
            f"{MONEY} Total Debit      : {format_idr(total_debit)}",
            f"{CARD} Total Kredit     : {format_idr(total_kredit)}",
            f"{CHART} Total Saldo      : {format_idr(total_saldo)}",
            SEPARATOR_LIGHT,
            f"{CHART} Top 3 Saldo:",
        ]
        for i, s in enumerate(top3, 1):
            lines.append(
                f"   {i}. *{s['agen']}* · {format_idr(s['saldo_komisi'])}"
            )
        lines.append(SEPARATOR_LIGHT)
        return {"status": "SUCCESS", "message": "\n".join(lines)}

    # --- R2 --------------------------------------------------------
    def by_agent(self) -> dict[str, Any]:
        rows = self._all_rows()
        if not rows:
            return {"status": "SUCCESS",
                    "message": empty_state("Belum ada data komisi.")}
        agen_rows = self._aggregate_by_agen(rows)
        agen_rows.sort(key=lambda r: -float(r["saldo"]))
        lines = [
            f"{MONEY} *REKAP KOMISI PER AGEN*",
            f"{CAL} Snapshot: {self._snapshot_label()}",
            SEPARATOR_LIGHT,
        ]
        for i, r in enumerate(agen_rows[: self.DISPLAY_LIMIT], 1):
            lines.append(
                f"{i}. *{r['agen']}* · {format_idr(r['total_penjualan'])} · "
                f"Debit {format_idr(r['debit'])} · "
                f"Kredit {format_idr(r['kredit'])} · "
                f"Saldo {format_idr(r['saldo'])}"
            )
        if len(agen_rows) > self.DISPLAY_LIMIT:
            lines.append(
                more_items(len(agen_rows) - self.DISPLAY_LIMIT, "agen")
            )
        lines += [
            SEPARATOR_LIGHT,
            f"{MONEY} Total Debit  : "
            f"{format_idr(qf.aggregate_rows(agen_rows, 'debit', op='sum'))}",
            f"{CARD} Total Kredit : "
            f"{format_idr(qf.aggregate_rows(agen_rows, 'kredit', op='sum'))}",
            f"{CHART} Total Saldo  : "
            f"{format_idr(qf.aggregate_rows(agen_rows, 'saldo', op='sum'))}",
            SEPARATOR_LIGHT,
        ]
        return {"status": "SUCCESS", "message": "\n".join(lines)}

    # --- R3 --------------------------------------------------------
    def totals(self) -> dict[str, Any]:
        rows = self._all_rows()
        if not rows:
            return {"status": "SUCCESS",
                    "message": empty_state("Belum ada data komisi.")}
        subs = self._aggregate_per_sub_agen(rows)
        total_debit = qf.aggregate_rows(subs, "debit", op="sum")
        total_kredit = qf.aggregate_rows(subs, "kredit", op="sum")
        total_saldo = qf.aggregate_rows(subs, "saldo_komisi", op="sum")
        lines = [
            f"{MONEY} *TOTAL KOMISI*",
            f"{CAL} Snapshot: {self._snapshot_label()}",
            SEPARATOR_LIGHT,
            f"{MONEY} Debit  : {format_idr(total_debit)}",
            f"{CARD} Kredit : {format_idr(total_kredit)}",
            f"{CHART} Saldo  : {format_idr(total_saldo)}",
            SEPARATOR_LIGHT,
        ]
        return {"status": "SUCCESS", "message": "\n".join(lines)}

    # --- R4 --------------------------------------------------------
    def this_month(self, parameter: Any = None) -> dict[str, Any]:
        today = date.today()
        spec = str(parameter or "").strip() or today.strftime("%m-%Y")
        period = qf.resolve_period(spec, qf.PERIOD_MONTH, {})
        rows = self._all_rows()
        if not rows:
            return {"status": "SUCCESS",
                    "message": empty_state("Belum ada data komisi.")}
        filtered = qf.filter_rows(
            rows, filters={}, period=period,
            col=_KOMISI_COL, search_columns=_SEARCH_COLUMNS,
        )
        if not filtered:
            return {
                "status": "SUCCESS",
                "message": empty_state(
                    f"Tidak ada data komisi untuk periode {period.label}."
                ),
            }
        subs = self._aggregate_per_sub_agen(filtered)
        agen_rows = self._aggregate_by_agen(filtered)
        agen_rows.sort(key=lambda r: -float(r["debit"]))
        top = agen_rows[0] if agen_rows else None
        total_jumlah = qf.aggregate_rows(subs, "jumlah", op="sum")
        total_debit = qf.aggregate_rows(subs, "debit", op="sum")
        total_kredit = qf.aggregate_rows(subs, "kredit", op="sum")
        total_saldo = qf.aggregate_rows(subs, "saldo_komisi", op="sum")
        lines = [
            f"{MONEY} *KOMISI BULAN INI*",
            f"{CAL} {period.label}",
            SEPARATOR_LIGHT,
            f"{RECEIPT} Jumlah Agen     : {len(agen_rows)}",
            f"{BANKNOTE} Total Penjualan : {format_idr(total_jumlah)}",
            f"{MONEY} Debit           : {format_idr(total_debit)}",
            f"{CARD} Kredit          : {format_idr(total_kredit)}",
            f"{CHART} Saldo           : {format_idr(total_saldo)}",
            SEPARATOR_LIGHT,
        ]
        if top:
            lines.append(
                f"{CHART} Agen Debit Terbesar : {top['agen']} "
                f"({format_idr(top['debit'])})"
            )
            lines.append(SEPARATOR_LIGHT)
        return {"status": "SUCCESS", "message": "\n".join(lines)}

    # --- S4 (R5) ---------------------------------------------------
    def unpaid_compact(self) -> dict[str, Any]:
        rows = self._all_rows()
        if not rows:
            return {"status": "SUCCESS",
                    "message": empty_state("Belum ada data komisi.")}
        subs = self._aggregate_per_sub_agen(rows)
        unpaid = [s for s in subs if float(s["saldo_komisi"]) > 0]
        unpaid.sort(key=lambda s: -float(s["saldo_komisi"]))
        if not unpaid:
            return {"status": "SUCCESS",
                    "message": empty_state("Tidak ada komisi belum cair.")}
        total = sum(float(s["saldo_komisi"]) for s in unpaid)
        shown = unpaid[: self.DISPLAY_LIMIT]
        lines = [
            f"{MONEY} *KOMISI BELUM CAIR*",
            f"{CAL} Snapshot: {self._snapshot_label()}",
            f"{CHART} Total: {len(unpaid)} agen · {format_idr(total)}",
            SEPARATOR_LIGHT,
        ]
        for i, s in enumerate(shown, 1):
            lines.append(
                f"{i}. *{s['agen']}* · {format_idr(s['saldo_komisi'])}"
            )
        if len(unpaid) > self.DISPLAY_LIMIT:
            lines.append(
                more_items(len(unpaid) - self.DISPLAY_LIMIT, "agen")
            )
        lines += [
            SEPARATOR_LIGHT,
            f"{CHART} Total Saldo: {format_idr(total)}",
            SEPARATOR_LIGHT,
        ]
        return {"status": "SUCCESS", "message": "\n".join(lines)}

    # --- S5 (R6) ---------------------------------------------------
    def paid_compact(self) -> dict[str, Any]:
        rows = self._all_rows()
        if not rows:
            return {"status": "SUCCESS",
                    "message": empty_state("Belum ada data komisi.")}
        subs = self._aggregate_per_sub_agen(rows)
        paid = [s for s in subs if float(s["kredit"]) > 0]
        paid.sort(key=lambda s: -float(s["kredit"]))
        if not paid:
            return {
                "status": "SUCCESS",
                "message": empty_state("Belum ada komisi yang dicairkan."),
            }
        total = sum(float(s["kredit"]) for s in paid)
        shown = paid[: self.DISPLAY_LIMIT]
        lines = [
            f"{MONEY} *KOMISI SUDAH CAIR*",
            f"{CAL} Snapshot: {self._snapshot_label()}",
            f"{CHART} Total: {len(paid)} agen · {format_idr(total)}",
            SEPARATOR_LIGHT,
        ]
        for i, s in enumerate(shown, 1):
            lines.append(f"{i}. *{s['agen']}* · {format_idr(s['kredit'])}")
        if len(paid) > self.DISPLAY_LIMIT:
            lines.append(
                more_items(len(paid) - self.DISPLAY_LIMIT, "agen")
            )
        lines += [
            SEPARATOR_LIGHT,
            f"{CARD} Total Kredit: {format_idr(total)}",
            SEPARATOR_LIGHT,
        ]
        return {"status": "SUCCESS", "message": "\n".join(lines)}

    # --- R7 --------------------------------------------------------
    def top_saldo(self, limit: int = 5) -> dict[str, Any]:
        rows = self._all_rows()
        if not rows:
            return {"status": "SUCCESS",
                    "message": empty_state("Belum ada data komisi.")}
        subs = self._aggregate_per_sub_agen(rows)
        top = qf.top_n_rows(subs, "saldo_komisi", limit, reverse=True)
        if not top:
            return {"status": "SUCCESS",
                    "message": empty_state("Belum ada saldo komisi.")}
        total = sum(float(s["saldo_komisi"]) for s in top)
        lines = [
            f"{MONEY} *TOP SALDO KOMISI*",
            f"{CAL} Snapshot: {self._snapshot_label()}",
            SEPARATOR_LIGHT,
        ]
        for i, s in enumerate(top, 1):
            lines.append(
                f"{i}. *{s['agen']}* · {format_idr(s['saldo_komisi'])}"
            )
        lines += [
            SEPARATOR_LIGHT,
            f"{CHART} Total Top {len(top)}: {format_idr(total)}",
            SEPARATOR_LIGHT,
        ]
        return {"status": "SUCCESS", "message": "\n".join(lines)}

    # --- R8 --------------------------------------------------------
    def top_komisi(self, limit: int = 5) -> dict[str, Any]:
        rows = self._all_rows()
        if not rows:
            return {"status": "SUCCESS",
                    "message": empty_state("Belum ada data komisi.")}
        subs = self._aggregate_per_sub_agen(rows)
        top = qf.top_n_rows(subs, "debit", limit, reverse=True)
        if not top:
            return {"status": "SUCCESS",
                    "message": empty_state("Belum ada komisi.")}
        total = sum(float(s["debit"]) for s in top)
        lines = [
            f"{MONEY} *KOMISI TERBESAR*",
            f"{CAL} Snapshot: {self._snapshot_label()}",
            SEPARATOR_LIGHT,
        ]
        for i, s in enumerate(top, 1):
            lines.append(
                f"{i}. *{s['agen']}* · Debit {format_idr(s['debit'])} · "
                f"Kredit {format_idr(s['kredit'])} · "
                f"Saldo {format_idr(s['saldo_komisi'])}"
            )
        lines += [
            SEPARATOR_LIGHT,
            f"{CHART} Total Top {len(top)}: {format_idr(total)}",
            SEPARATOR_LIGHT,
        ]
        return {"status": "SUCCESS", "message": "\n".join(lines)}

    # --- R9 --------------------------------------------------------
    def by_customer(self) -> dict[str, Any]:
        rows = self._all_rows()
        if not rows:
            return {"status": "SUCCESS",
                    "message": empty_state("Belum ada data komisi.")}
        agg = self._aggregate_by_agen_customer(rows)
        if not agg:
            return {
                "status": "SUCCESS",
                "message": empty_state(
                    "Belum ada data komisi per customer."
                ),
            }
        agg.sort(key=lambda r: -float(r["debit"]))
        total_debit = sum(float(r["debit"]) for r in agg)
        total_kredit = sum(float(r["kredit"]) for r in agg)
        total_saldo = sum(float(r["saldo"]) for r in agg)
        lines = [
            f"{MONEY} *REKAP KOMISI PER CUSTOMER*",
            f"{CAL} Snapshot: {self._snapshot_label()}",
            SEPARATOR_LIGHT,
        ]
        for i, r in enumerate(agg[: self.DISPLAY_LIMIT], 1):
            lines.append(
                f"{i}. *{r['customer']}* · {r['agen']} · "
                f"Debit {format_idr(r['debit'])} · "
                f"Kredit {format_idr(r['kredit'])} · "
                f"Saldo {format_idr(r['saldo'])}"
            )
        if len(agg) > self.DISPLAY_LIMIT:
            lines.append(
                more_items(len(agg) - self.DISPLAY_LIMIT, "customer")
            )
        lines += [
            SEPARATOR_LIGHT,
            f"{MONEY} Total Debit  : {format_idr(total_debit)}",
            f"{CARD} Total Kredit : {format_idr(total_kredit)}",
            f"{CHART} Total Saldo  : {format_idr(total_saldo)}",
            SEPARATOR_LIGHT,
        ]
        return {"status": "SUCCESS", "message": "\n".join(lines)}

    # --- R10 -------------------------------------------------------
    def by_agent_customer(self) -> dict[str, Any]:
        rows = self._all_rows()
        if not rows:
            return {"status": "SUCCESS",
                    "message": empty_state("Belum ada data komisi.")}
        agg = self._aggregate_by_agen_customer(rows)
        if not agg:
            return {
                "status": "SUCCESS",
                "message": empty_state(
                    "Belum ada data komisi per agen-customer."
                ),
            }
        by_agen: dict[str, list[dict]] = defaultdict(list)
        for r in agg:
            by_agen[r["agen"]].append(r)
        lines = [
            f"{MONEY} *KOMISI PER AGEN & CUSTOMER*",
            f"{CAL} Snapshot: {self._snapshot_label()}",
            SEPARATOR_LIGHT,
        ]
        total_saldo = 0.0
        for agen in sorted(by_agen.keys(), key=lambda s: s.casefold()):
            lines.append(f"📎 *{agen}*")
            for r in by_agen[agen]:
                total_saldo += float(r["saldo"])
                lines.append(
                    f"   • {r['customer']} · "
                    f"Debit {format_idr(r['debit'])} · "
                    f"Kredit {format_idr(r['kredit'])} · "
                    f"Saldo {format_idr(r['saldo'])}"
                )
            lines.append("┈" * 16)
        lines += [
            f"{CHART} Total Saldo: {format_idr(total_saldo)}",
            SEPARATOR_LIGHT,
        ]
        return {"status": "SUCCESS", "message": "\n".join(lines).rstrip()}

    # --- R11 -------------------------------------------------------
    def by_date(self, parameter: Any = None) -> dict[str, Any]:
        rows = self._all_rows()
        if not rows:
            return {"status": "SUCCESS",
                    "message": empty_state("Belum ada data komisi.")}
        period_label = "Semua"
        if parameter:
            period = qf.resolve_period(parameter, None, {})
            filtered = qf.filter_rows(
                rows, filters={}, period=period,
                col=_KOMISI_COL, search_columns=_SEARCH_COLUMNS,
            )
            period_label = period.label or "Semua"
        else:
            filtered = rows
        agg = self._aggregate_by_date(filtered)
        if not agg:
            return {
                "status": "SUCCESS",
                "message": empty_state(
                    "Tidak ada data komisi untuk filter yang diminta."
                ),
            }
        agg.sort(
            key=lambda r: qf.parse_date(r["tanggal"]) or date.min,
            reverse=True,
        )
        total_debit = sum(float(r["debit"]) for r in agg)
        total_kredit = sum(float(r["kredit"]) for r in agg)
        total_saldo = sum(float(r["saldo"]) for r in agg)
        lines = [
            f"{MONEY} *REKAP KOMISI PER TANGGAL*",
            f"{CAL} Periode: {period_label}",
            SEPARATOR_LIGHT,
        ]
        for i, r in enumerate(agg[: self.DISPLAY_LIMIT], 1):
            lines.append(
                f"{i}. {format_date(r['tanggal'])} · "
                f"Debit {format_idr(r['debit'])} · "
                f"Kredit {format_idr(r['kredit'])} · "
                f"Saldo {format_idr(r['saldo'])}"
            )
        if len(agg) > self.DISPLAY_LIMIT:
            lines.append(
                more_items(len(agg) - self.DISPLAY_LIMIT, "tanggal")
            )
        lines += [
            SEPARATOR_LIGHT,
            f"{MONEY} Total Debit  : {format_idr(total_debit)}",
            f"{CARD} Total Kredit : {format_idr(total_kredit)}",
            f"{CHART} Total Saldo  : {format_idr(total_saldo)}",
            SEPARATOR_LIGHT,
        ]
        return {"status": "SUCCESS", "message": "\n".join(lines)}

    # --- R12 -------------------------------------------------------
    def compare_periods(self) -> dict[str, Any]:
        today = date.today()
        this_spec = today.strftime("%m-%Y")
        if today.month == 1:
            prev = date(today.year - 1, 12, 1)
        else:
            prev = date(today.year, today.month - 1, 1)
        last_spec = prev.strftime("%m-%Y")

        this_period = qf.resolve_period(this_spec, qf.PERIOD_MONTH, {})
        last_period = qf.resolve_period(last_spec, qf.PERIOD_MONTH, {})
        rows = self._all_rows()
        if not rows:
            return {"status": "SUCCESS",
                    "message": empty_state("Belum ada data komisi.")}
        this_rows = qf.filter_rows(
            rows, filters={}, period=this_period,
            col=_KOMISI_COL, search_columns=_SEARCH_COLUMNS,
        )
        last_rows = qf.filter_rows(
            rows, filters={}, period=last_period,
            col=_KOMISI_COL, search_columns=_SEARCH_COLUMNS,
        )

        def _agg(rr):
            subs = self._aggregate_per_sub_agen(rr)
            return {
                "debit": qf.aggregate_rows(subs, "debit", op="sum"),
                "kredit": qf.aggregate_rows(subs, "kredit", op="sum"),
                "saldo": qf.aggregate_rows(subs, "saldo_komisi", op="sum"),
            }

        this_agg = _agg(this_rows)
        last_agg = _agg(last_rows)
        diff_debit = this_agg["debit"] - last_agg["debit"]
        diff_kredit = this_agg["kredit"] - last_agg["kredit"]
        diff_saldo = this_agg["saldo"] - last_agg["saldo"]
        pct_debit = (diff_debit / last_agg["debit"] * 100.0) \
            if last_agg["debit"] else 0.0
        pct_kredit = (diff_kredit / last_agg["kredit"] * 100.0) \
            if last_agg["kredit"] else 0.0
        pct_saldo = (diff_saldo / last_agg["saldo"] * 100.0) \
            if last_agg["saldo"] else 0.0
        if diff_saldo > 0:
            status = "NAIK"
        elif diff_saldo < 0:
            status = "TURUN"
        else:
            status = "STABIL"

        def _signed(n: float) -> str:
            return "+" if n >= 0 else ""

        lines = [
            f"{MONEY} *PERBANDINGAN KOMISI*",
            f"{CAL} {this_period.label} vs {last_period.label}",
            SEPARATOR_LIGHT,
            f"{this_period.label}   : "
            f"Debit {format_idr(this_agg['debit'])} · "
            f"Kredit {format_idr(this_agg['kredit'])} · "
            f"Saldo {format_idr(this_agg['saldo'])}",
            f"{last_period.label} : "
            f"Debit {format_idr(last_agg['debit'])} · "
            f"Kredit {format_idr(last_agg['kredit'])} · "
            f"Saldo {format_idr(last_agg['saldo'])}",
            SEPARATOR_LIGHT,
            f"{CHART} Selisih Debit  : {_signed(diff_debit)}"
            f"{format_idr(abs(diff_debit))} "
            f"({_signed(pct_debit)}{pct_debit:.1f}%)",
            f"{MONEY} Selisih Kredit : {_signed(diff_kredit)}"
            f"{format_idr(abs(diff_kredit))} "
            f"({_signed(pct_kredit)}{pct_kredit:.1f}%)",
            f"{CHART} Selisih Saldo  : {_signed(diff_saldo)}"
            f"{format_idr(abs(diff_saldo))} "
            f"({_signed(pct_saldo)}{pct_saldo:.1f}%)",
            f"{CHART} Status         : {status}",
            SEPARATOR_LIGHT,
        ]
        return {"status": "SUCCESS", "message": "\n".join(lines)}

    # --- export (referenced by _DISPATCH) --------------------------
    def _render_export_message(self, fmt: str) -> dict[str, Any]:
        label = "EXCEL" if str(fmt).strip().lower() != "csv" else "CSV"
        path = "xlsx" if label == "EXCEL" else "csv"
        subs = self._aggregate_per_sub_agen(self._all_rows())
        lines = [
            f"📥 *DOWNLOAD {label} KOMISI*",
            f"{CAL} Periode : Semua",
            f"{RECEIPT} Jumlah  : {len(subs)} agen",
            SEPARATOR_LIGHT,
            f"🔗 Link    : http://localhost:8000/komisi/{path}",
            SEPARATOR_LIGHT,
            "ℹ️ Kolom: tanggal, nama_agen, nama_customer, kristal, serut,",
            "          kuantitas, harga, jumlah, batch_id, batch_seq,",
            "          debit, kredit, saldo",
        ]
        return {"status": "SUCCESS", "message": "\n".join(lines)}

    # --- send_recap (referenced by _DISPATCH) ---------------------
    def send_recap(self) -> dict[str, Any]:
        subs = self._aggregate_per_sub_agen(self._all_rows())
        if not subs:
            return {
                "status": "SUCCESS",
                "message": "\n".join([
                    f"{MONEY} *REKAP KOMISI*",
                    f"{CAL} {self._snapshot_label()}",
                    SEPARATOR_LIGHT,
                    empty_state("Tidak ada data komisi untuk dikirim."),
                    SEPARATOR_LIGHT,
                ]),
            }
        recipient = ""
        try:
            from src.config.settings import settings
            recipient = str(
                getattr(settings, "finance_admin_phone", "") or ""
            ).strip()
        except Exception:
            pass
        if not recipient:
            return {
                "status": "ERROR",
                "message": "❌ `FINANCE_ADMIN_PHONE` belum dikonfigurasi.",
            }
        total_saldo = qf.aggregate_rows(subs, "saldo_komisi", op="sum")
        text = "\n".join([
            f"{MONEY} *REKAP KOMISI*",
            f"{CAL} {self._snapshot_label()}",
            SEPARATOR_LIGHT,
            f"{CHART} Total agen : {len(subs)}",
            f"{CHART} Total saldo: {format_idr(total_saldo)}",
            SEPARATOR_LIGHT,
        ])
        try:
            from src.whatsapp.sender import WhatsAppSender
            from src.whatsapp.client import WhatsAppClient
            WhatsAppSender(client=WhatsAppClient()).send(recipient, text)
        except Exception as exc:
            return {
                "status": "ERROR",
                "message": f"❌ Gagal mengirim rekap: {exc}",
            }
        return {
            "status": "SUCCESS",
            "message": (
                f"✅ Rekap komisi dikirim ke admin finance ({recipient})."
            ),
        }

    # --- R15 -------------------------------------------------------
    def by_rate(self, rate: Any) -> dict[str, Any]:
        try:
            target = float(rate)
        except (TypeError, ValueError):
            return {"status": "SUCCESS",
                    "message": empty_state("Rate tidak valid.")}
        rows = self._all_rows()
        if not rows:
            return {"status": "SUCCESS",
                    "message": empty_state("Belum ada data komisi.")}
        agg = self._aggregate_by_agen_customer(rows)
        matched = []
        for r in agg:
            try:
                kuantitas = float(r.get("transaction_count") or 0)
            except (TypeError, ValueError):
                kuantitas = 0.0
            if kuantitas <= 0:
                continue
            derived = float(r["debit"]) / kuantitas
            if abs(derived - target) < 0.01:
                matched.append(r)
        if not matched:
            return {
                "status": "SUCCESS",
                "message": empty_state(
                    f"Tidak ada komisi dengan rate Rp{target:.0f}."
                ),
            }
        total_debit = sum(float(r["debit"]) for r in matched)
        total_kredit = sum(float(r["kredit"]) for r in matched)
        total_saldo = sum(float(r["saldo"]) for r in matched)
        lines = [
            f"{MONEY} *KOMISI RATE Rp{int(target)}*",
            f"{CAL} Snapshot: {self._snapshot_label()}",
            SEPARATOR_LIGHT,
        ]
        for i, r in enumerate(matched[: self.DISPLAY_LIMIT], 1):
            lines.append(
                f"{i}. *{r['customer']}* · {r['agen']} · "
                f"Debit {format_idr(r['debit'])} · "
                f"Kredit {format_idr(r['kredit'])} · "
                f"Saldo {format_idr(r['saldo'])}"
            )
        lines += [
            SEPARATOR_LIGHT,
            f"{MONEY} Total Debit  : {format_idr(total_debit)}",
            f"{CARD} Total Kredit : {format_idr(total_kredit)}",
            f"{CHART} Total Saldo  : {format_idr(total_saldo)}",
            SEPARATOR_LIGHT,
        ]
        return {"status": "SUCCESS", "message": "\n".join(lines)}

    # --- R16 -------------------------------------------------------
    def detail_agent(self, agent_name: Any) -> dict[str, Any]:
        target = str(agent_name or "").strip().casefold()
        if not target:
            return {"status": "SUCCESS",
                    "message": empty_state("Nama agen wajib diisi.")}
        rows = self._all_rows()
        filtered = [
            r for r in rows
            if str(r.get("agen") or "").casefold() == target
        ]
        if not filtered:
            return {
                "status": "SUCCESS",
                "message": empty_state(
                    f"Tidak ada data komisi untuk agen: {agent_name}."
                ),
            }
        subs = self._aggregate_per_sub_agen(filtered)
        if not subs:
            return {
                "status": "SUCCESS",
                "message": empty_state("Belum ada komisi per sub agen."),
            }
        agen = subs[0]["agen"]
        total_debit = qf.aggregate_rows(subs, "debit", op="sum")
        total_kredit = qf.aggregate_rows(subs, "kredit", op="sum")
        total_saldo = qf.aggregate_rows(subs, "saldo_komisi", op="sum")
        total_penjualan = qf.aggregate_rows(subs, "jumlah", op="sum")
        lines = [
            f"📋 *DETAIL KOMISI — {agen}*",
            f"👤 Agen            : {agen}",
            f"{CAL} Periode         : s/d {self._snapshot_label()}",
            SEPARATOR_LIGHT,
            f"{RECEIPT} Jumlah Transaksi : {len(filtered)}",
            f"{BANKNOTE} Total Penjualan  : {format_idr(total_penjualan)}",
            f"{MONEY} Debit            : {format_idr(total_debit)}",
            f"{CARD} Kredit           : {format_idr(total_kredit)}",
            f"{CHART} Saldo            : {format_idr(total_saldo)}",
            SEPARATOR_LIGHT,
            "📝 Rincian per Transaksi:",
        ]
        for i, r in enumerate(filtered[:10], 1):
            lines.append(
                f"   {i}. {format_date(r.get('tanggal'))} · "
                f"{format_idr(r.get('jumlah'))} · "
                f"Debit {format_idr(r.get('debit'))}"
            )
        lines += [
            SEPARATOR_LIGHT,
            "ℹ️ Debit  = komisi yang tercatat.",
            "   Kredit = komisi yang sudah dibayarkan.",
            "   Saldo  = Debit - Kredit.",
            SEPARATOR_LIGHT,
        ]
        return {"status": "SUCCESS", "message": "\n".join(lines)}

    # --- R18 -------------------------------------------------------
    def paid_invoices(self) -> dict[str, Any]:
        rows = self._all_rows()
        if not rows:
            return {"status": "SUCCESS",
                    "message": empty_state("Belum ada data komisi.")}
        subs = self._aggregate_per_sub_agen(rows)
        paid = [s for s in subs if float(s["kredit"]) > 0]
        paid.sort(key=lambda s: -float(s["kredit"]))
        if not paid:
            return {
                "status": "SUCCESS",
                "message": empty_state("Belum ada komisi yang dibayar."),
            }
        total = sum(float(s["kredit"]) for s in paid)
        shown = paid[: self.DISPLAY_LIMIT]
        lines = [
            f"{MONEY} *KOMISI SUDAH DIBAYAR*",
            f"{CAL} Snapshot: {self._snapshot_label()}",
            f"{CHART} Total: {len(paid)} agen · {format_idr(total)}",
            SEPARATOR_LIGHT,
        ]
        for i, s in enumerate(shown, 1):
            lines.append(f"{i}. *{s['agen']}* · {format_idr(s['kredit'])}")
        if len(paid) > self.DISPLAY_LIMIT:
            lines.append(
                more_items(len(paid) - self.DISPLAY_LIMIT, "agen")
            )
        lines += [
            SEPARATOR_LIGHT,
            f"{CHART} Total Dibayar: {format_idr(total)}",
            SEPARATOR_LIGHT,
        ]
        return {"status": "SUCCESS", "message": "\n".join(lines)}

    # --- R19 -------------------------------------------------------
    def unpaid_no_payment(self) -> dict[str, Any]:
        rows = self._all_rows()
        if not rows:
            return {"status": "SUCCESS",
                    "message": empty_state("Belum ada data komisi.")}
        subs = self._aggregate_per_sub_agen(rows)
        unpaid = [
            s for s in subs
            if float(s["kredit"]) == 0.0 and float(s["debit"]) > 0
        ]
        unpaid.sort(key=lambda s: -float(s["debit"]))
        if not unpaid:
            return {
                "status": "SUCCESS",
                "message": empty_state(
                    "Semua komisi sudah ada pembayaran."
                ),
            }
        total = sum(float(s["debit"]) for s in unpaid)
        shown = unpaid[: self.DISPLAY_LIMIT]
        lines = [
            f"{MONEY} *KOMISI BELUM ADA PEMBAYARAN*",
            f"{CAL} Snapshot: {self._snapshot_label()}",
            f"{CHART} Total: {len(unpaid)} agen · {format_idr(total)}",
            SEPARATOR_LIGHT,
        ]
        for i, s in enumerate(shown, 1):
            lines.append(f"{i}. *{s['agen']}* · {format_idr(s['debit'])}")
        if len(unpaid) > self.DISPLAY_LIMIT:
            lines.append(
                more_items(len(unpaid) - self.DISPLAY_LIMIT, "agen")
            )
        lines += [
            SEPARATOR_LIGHT,
            f"{CHART} Total: {format_idr(total)}",
            SEPARATOR_LIGHT,
        ]
        return {"status": "SUCCESS", "message": "\n".join(lines)}

    # --- R20 -------------------------------------------------------
    def validate_saldo(self) -> dict[str, Any]:
        rows = self._all_rows()
        if not rows:
            return {"status": "SUCCESS",
                    "message": empty_state("Belum ada data komisi.")}
        subs = self._aggregate_per_sub_agen(rows)
        if not subs:
            return {"status": "SUCCESS",
                    "message": empty_state("Belum ada data komisi.")}
        lines = [
            f"{MONEY} *VALIDASI SALDO KOMISI*",
            f"{CAL} Snapshot: {self._snapshot_label()}",
            SEPARATOR_LIGHT,
        ]
        for s in subs[: self.DISPLAY_LIMIT]:
            debit = float(s["debit"])
            kredit = float(s["kredit"])
            expected = debit - kredit
            actual = float(s["saldo_komisi"])
            mark = "✅" if abs(expected - actual) < 0.01 else "⚠️"
            note = "sesuai" if mark == "✅" else "perlu review"
            lines.append(f"{mark} *{s['agen']}* · {note}")
            lines.append(
                f"   Debit {format_idr(debit)} - "
                f"Kredit {format_idr(kredit)} = "
                f"Saldo {format_idr(actual)}"
            )
            lines.append("┈" * 16)
        if len(subs) > self.DISPLAY_LIMIT:
            lines.append(
                more_items(len(subs) - self.DISPLAY_LIMIT, "agen")
            )
        lines += [
            SEPARATOR_LIGHT,
            "📌 Saldo negatif otomatis dianggap Rp0 oleh sistem.",
            SEPARATOR_LIGHT,
        ]
        return {"status": "SUCCESS", "message": "\n".join(lines).rstrip()}
    
    def try_handle_chat(self, raw_text: str) -> dict[str, Any] | None:
        text = str(raw_text or "").strip()
        if not text or "komisi" not in text.lower():
            return None

        # 1) Mode resmi dari query_filter.find_parameter.
        param, ptype = qf.find_parameter(text)
        if ptype and ptype.startswith("komisi_"):
            result = self.generate(param, ptype, filters={})
            result["__perm__"] = "komisi.read"
            return result

        # 2) Fallback data-driven: "komisi X" / "cari komisi X".
        m = re.match(
            r"^\s*(?:cari\s+)?komisi\s+(.+?)\s*$", text, re.I,
        )
        if m:
            cand = m.group(1).strip()
            skip = {"belum cair", "sudah cair", "lunas", "semua", "all"}
            if cand and cand.lower() not in skip:
                all_agg = self._aggregate_per_sub_agen(self._all_rows())
                agen_set = {
                    str(r["agen"]).casefold()
                    for r in all_agg if r.get("agen")
                }
                if cand.casefold() in agen_set:
                    filters = {"nama_agen": cand, "sheet": cand}
                else:
                    filters = {"sub_agent": cand, "nama_customer": cand}
                result = self.generate(filters=filters)
                result["__perm__"] = "komisi.read"
                return result

        # 3) Bare "komisi" / "laporan komisi" → default list.
        if re.match(r"^\s*(?:laporan\s+)?komisi\s*$", text, re.I):
            result = self.generate()
            result["__perm__"] = "komisi.read"
            return result

        return None


__all__ = ["KomisiReport"]
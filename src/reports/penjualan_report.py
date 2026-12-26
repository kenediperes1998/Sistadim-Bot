# /home/nitesane98/Documents/Sistadim-ERP/src/reports/penjualan_report.py
"""Laporan penjualan — implementasi 24 skenario pada file 03_laporan_penjualan.txt.

[REFACTOR-QUERY-FILTER]
  Seluruh helper filter/sort/paginate/agregasi memakai
  `src.services.query_filter` — tidak ada duplikasi logika per-report.

Mode dispatch via `parameter_type`:
  - None / "today" / "yesterday" / "date" / "range" / "month" / "year" /
    "last_days" / "name" : daftar transaksi (skenario 1-6, 14, 15, 19, 20)
  - "summary"            : ringkasan total (skenario 7, 8)
  - "top"                : penjualan terbesar (skenario 9)
  - "rekap_agen"         : rekap per agen (skenario 10)
  - "rekap_tanggal"      : rekap per tanggal (skenario 11)
  - "rekap_produk"       : rekap per produk (skenario 12)
  - "daftar_agen"        : daftar agen penjualan (skenario 16)
  - "agen_kosong"        : agen tanpa penjualan (skenario 17)
  - "compare"            : perbandingan periode (skenario 18)
  - "batch"              : informasi batch (skenario 21)
  - "komisi"             : komisi agen (skenario 22)
  - "komisi_bulan"       : total komisi bulan ini (skenario 23)
  - "komisi_rekap"       : rekap komisi agen (skenario 24)

Periode untuk mode non-list di-override via `filters`:
  - `filters["date_preset"] = "this_month"`  → bulan ini
  - `filters["date_preset"] = "yesterday"`   → kemarin
  - `filters["start_date"] / ["end_date"]`   → range eksplisit
  Default (tanpa filter periode): "today" untuk mode summary/top/rekap/
  komisi/compare; "this_month" untuk komisi_bulan; semua data untuk
  daftar_agen/batch/compare.
"""
from __future__ import annotations

from datetime import date

from typing import Any

from src.repositories.penjualan_repository import (
    PenjualanRepository,
    SalesRepository,
)
from src.services import query_filter as qf
from src.ui import (
    BANKNOTE, BOX, CAL, CHART, CLIP, CRYSTAL, ID, MAX_ITEMS, MONEY,
    PAGE, RECEIPT, SEPARATOR_LIGHT, USER, WARN_PRE,
    empty_state, field_line, format_date, format_idr, format_qty,
    more_items, parse_date, report_header,
)


# ---------------------------------------------------------------------------
# ColumnMap untuk query_filter
# ---------------------------------------------------------------------------
_COL = qf.ColumnMap(
    date="tanggal",
    due=None,
    sheet=None,
    sub_agent="nama_customer",
    agent="nama_agen",
    status=None,
    outstanding=None,
    total_invoice="total",
    payment=None,
    no_inv=None,
)
_SEARCH_COLUMNS = ("nama_agen", "nama_customer")


# ---------------------------------------------------------------------------
# Mode constants
# ---------------------------------------------------------------------------
_MODE_SUMMARY = frozenset({"summary", "ringkasan"})
_MODE_TOP = frozenset({"top", "terbesar", "top_n", "largest"})
_MODE_REKAP_AGEN = frozenset({"rekap_agen", "rekap_per_agen"})
_MODE_REKAP_TANGGAL = frozenset({"rekap_tanggal", "rekap_per_tanggal", "harian"})
_MODE_REKAP_PRODUK = frozenset({"rekap_produk", "rekap_per_produk"})
_MODE_DAFTAR_AGEN = frozenset({"daftar_agen", "list_agen"})
_MODE_AGEN_KOSONG = frozenset({"agen_kosong", "agen_tanpa_penjualan"})
_MODE_COMPARE = frozenset({"compare", "bandingkan", "perbandingan"})
_MODE_BATCH = frozenset({"batch", "info_batch"})
_MODE_KOMISI = frozenset({"komisi", "info_komisi"})
_MODE_KOMISI_BULAN = frozenset({"komisi_bulan", "komisi_bulan_ini"})
_MODE_KOMISI_REKAP = frozenset({"komisi_rekap", "rekap_komisi"})

_ALL_MODES = (
    _MODE_SUMMARY | _MODE_TOP | _MODE_REKAP_AGEN | _MODE_REKAP_TANGGAL
    | _MODE_REKAP_PRODUK | _MODE_DAFTAR_AGEN | _MODE_AGEN_KOSONG
    | _MODE_COMPARE | _MODE_BATCH | _MODE_KOMISI | _MODE_KOMISI_BULAN
    | _MODE_KOMISI_REKAP
)


class PenjualanReport:
    DISPLAY_LIMIT = MAX_ITEMS
    FIELD_WIDTH = 12

    COL_TANGGAL = "tanggal"
    COL_AGEN = "nama_agen"
    COL_CUSTOMER = "nama_customer"
    COL_KRISTAL = "kristal"
    COL_SERUT = "serut"
    COL_HARGA = "harga"
    COL_JUMLAH = "jumlah"
    COL_BATCH = "batch_id"
    COL_KOMISI = "komisi_nominal"
    COL_KOMMISI_CAIR = "komisi_cair"

    def __init__(self, repository=None):
        self.repo = repository or PenjualanRepository()

    # ---------------------------------------------------------------
    # DATA HELPERS
    # ---------------------------------------------------------------
    @staticmethod
    def _num(value: Any) -> float:
        n = qf.to_number(value)
        return float(n) if n is not None else 0.0

    def _record_key(self, row: dict[str, Any], index: int) -> str:
        parts = [
            str(row.get(self.COL_TANGGAL) or "").strip(),
            str(row.get(self.COL_AGEN) or "").strip(),
            str(row.get(self.COL_CUSTOMER) or "").strip(),
        ]
        joined = "/".join(p for p in parts if p)
        return joined or f"#{index}"

    @staticmethod
    def _total_qty(rows: list[dict[str, Any]]) -> float:
        return sum(
            (qf.to_number(r.get("kristal")) or 0.0)
            + (qf.to_number(r.get("serut")) or 0.0)
            for r in rows
        )

    # ---------------------------------------------------------------
    # RENDER — SINGLE ROW (skenario 1)
    # ---------------------------------------------------------------
    def _render_row(self, row: dict[str, Any], index: int) -> list[str]:
        kristal = self._num(row.get(self.COL_KRISTAL))
        serut = self._num(row.get(self.COL_SERUT))
        qty = kristal + serut
        harga = self._num(row.get(self.COL_HARGA))
        total_value = self._num(row.get(self.COL_JUMLAH))
        komisi = self._num(row.get(self.COL_KOMISI))
        batch_id = str(row.get(self.COL_BATCH) or "").strip() or "-"

        return [
            f"{CLIP} *PENJUALAN #{index}*",
            field_line(
                CAL, "Tanggal",
                format_date(row.get(self.COL_TANGGAL)),
                width=self.FIELD_WIDTH,
            ),
            field_line(
                USER, "Agen",
                str(row.get(self.COL_AGEN) or "-").strip() or "-",
                width=self.FIELD_WIDTH,
            ),
            field_line(
                USER, "Customer",
                str(row.get(self.COL_CUSTOMER) or "-").strip() or "-",
                width=self.FIELD_WIDTH,
            ),
            field_line(
                ID, "Record",
                self._record_key(row, index),
                width=self.FIELD_WIDTH,
            ),
            field_line(BOX, "Batch", batch_id, width=self.FIELD_WIDTH),
            field_line(
                CRYSTAL, "Es Kristal",
                f"{format_qty(kristal)} qty",
                width=self.FIELD_WIDTH,
            ),
            field_line(
                CRYSTAL, "Es Serut",
                f"{format_qty(serut)} qty",
                width=self.FIELD_WIDTH,
            ),
            field_line(
                CRYSTAL, "Kuantitas",
                f"{format_qty(qty)} qty",
                width=self.FIELD_WIDTH,
            ),
            field_line(BANKNOTE, "Harga", format_idr(harga), width=self.FIELD_WIDTH),
            field_line(RECEIPT, "Total", format_idr(total_value), width=self.FIELD_WIDTH),
            field_line(MONEY, "Komisi", format_idr(komisi), width=self.FIELD_WIDTH),
            SEPARATOR_LIGHT,
        ]

    # ---------------------------------------------------------------
    # RENDER — LIST (skenario 1-6, 14, 15, 19, 20)
    # ---------------------------------------------------------------
    def _render_list(
        self,
        rows: list[dict[str, Any]],
        result: qf.QueryResult,
        parameter: Any,
        parameter_type: Any,
    ) -> dict[str, Any]:
        if not result.page.rows:
            # Skenario 20: agen tidak dikenal.
            if str(parameter_type or "").lower() == "name" and parameter:
                lines = [
                    f"{MONEY} *LAPORAN PENJUALAN*",
                    f"{CAL} Agen: {parameter}",
                    SEPARATOR_LIGHT,
                    "",
                    empty_state(
                        "Tidak ada data penjualan untuk agen tersebut."
                    ),
                    SEPARATOR_LIGHT,
                    "ℹ️ Pastikan nama agen sesuai dengan data yang terdaftar.",
                    SEPARATOR_LIGHT,
                ]
                return {"status": "SUCCESS", "message": "\n".join(lines)}
            # Skenario 5/6: periode kosong.
            return {
                "status": "SUCCESS",
                "message": empty_state(
                    f"Tidak ada data penjualan untuk periode: "
                    f"{parameter or 'Hari Ini'}"
                ),
            }

        period_label = result.period.label or parameter or "Hari Ini"
        lines = [
            report_header(
                MONEY, "LAPORAN PENJUALAN", f"{CAL} {period_label}"
            )
        ]
        lines.append(f"{CHART} Total Data: {result.page.total}")
        lines.append("")
        for i, row in enumerate(result.page.rows, 1):
            lines.extend(self._render_row(row, i))
            if i < len(result.page.rows):
                lines.append("")

        total_pages = (
            max((result.page.total + result.page.size - 1) // result.page.size, 1)
            if result.page.size > 0 else 1
        )

        if result.page.hidden > 0:
            lines.append(more_items(result.page.hidden, "transaksi"))
            lines.append(SEPARATOR_LIGHT)
        if result.page.page > 1 or result.page.hidden > 0:
            lines.append(
                f"{PAGE} Halaman {result.page.page} · "
                f"{len(result.page.rows)} dari {result.page.total}"
            )
            if total_pages > 1:
                lines.append(f"Ketik nomor halaman (1-{total_pages}) untuk pindah")
            lines.append(SEPARATOR_LIGHT)

        return {
            "status": "SUCCESS",
            "message": "\n".join(lines).rstrip(),
            "page_pagination": {
                "page":        result.page.page,
                "page_size":   result.page.size,
                "total":       result.page.total,
                "total_pages": total_pages,
            },
        }

    # ---------------------------------------------------------------
    # SUMMARY (skenario 7, 8)
    # ---------------------------------------------------------------
    def _render_summary(
        self,
        rows: list[dict[str, Any]],
        result: qf.QueryResult,
        parameter: Any,
        parameter_type: Any,
    ) -> dict[str, Any]:
        if not rows:
            return {
                "status": "SUCCESS",
                "message": empty_state(
                    f"Tidak ada data penjualan untuk periode: "
                    f"{result.period.label or parameter or 'Hari Ini'}"
                ),
            }
        total_trx = len(rows)
        total_qty = self._total_qty(rows)
        total_nilai = qf.aggregate_rows(rows, self.COL_JUMLAH, op="sum")
        total_komisi = qf.aggregate_rows(rows, self.COL_KOMISI, op="sum")
        period_label = result.period.label or "Hari Ini"

        is_month = str(result.period.kind or "") == "month"

        if is_month:
            grouped = qf.group_rows(rows, self.COL_AGEN)
            ranking: list[tuple[str, int, float]] = []
            for agen, agen_rows in grouped.items():
                ranking.append((
                    agen,
                    len(agen_rows),
                    qf.aggregate_rows(agen_rows, self.COL_JUMLAH, op="sum"),
                ))
            ranking.sort(key=lambda x: -x[2])
            top_agen = ranking[0] if ranking else None
            lines = [
                f"{MONEY} *RINGKASAN PENJUALAN BULAN INI*",
                f"{CAL} {period_label}",
                SEPARATOR_LIGHT,
                f"{RECEIPT} Jumlah Transaksi : {total_trx}",
                f"{CRYSTAL} Total Kuantitas  : {format_qty(total_qty)} qty",
                f"{BANKNOTE} Total Nilai      : {format_idr(total_nilai)}",
                f"{MONEY} Total Komisi     : {format_idr(total_komisi)}",
                SEPARATOR_LIGHT,
            ]
            if top_agen:
                lines.append(
                    f"{CHART} Agen Terbanyak   : {top_agen[0]} "
                    f"({top_agen[1]} transaksi · {format_idr(top_agen[2])})"
                )
                lines.append(SEPARATOR_LIGHT)
            return {"status": "SUCCESS", "message": "\n".join(lines)}

        # Skenario 7: ringkasan periode apa pun.
        agen_set = sorted({
            str(r.get(self.COL_AGEN) or "").strip()
            for r in rows
            if str(r.get(self.COL_AGEN) or "").strip()
        })
        lines = [
            f"{MONEY} *RINGKASAN PENJUALAN*",
            f"{CAL} {period_label}",
            SEPARATOR_LIGHT,
            f"{RECEIPT} Jumlah Transaksi : {total_trx}",
            f"{CRYSTAL} Total Kuantitas  : {format_qty(total_qty)} qty",
            f"{BANKNOTE} Total Nilai      : {format_idr(total_nilai)}",
            f"{MONEY} Total Komisi     : {format_idr(total_komisi)}",
            SEPARATOR_LIGHT,
        ]
        if agen_set:
            lines.append(f"{USER} Agen Terlibat    : {', '.join(agen_set)}")
            lines.append(SEPARATOR_LIGHT)
        return {"status": "SUCCESS", "message": "\n".join(lines)}

    # ---------------------------------------------------------------
    # TOP N (skenario 9)
    # ---------------------------------------------------------------
    def _render_top(
        self,
        rows: list[dict[str, Any]],
        result: qf.QueryResult,
        parameter: Any,
        parameter_type: Any,
    ) -> dict[str, Any]:
        if not rows:
            return {
                "status": "SUCCESS",
                "message": empty_state(
                    f"Tidak ada data penjualan untuk periode: "
                    f"{result.period.label or 'Hari Ini'}"
                ),
            }
        try:
            n = max(int(str(parameter).strip()), 1)
        except (TypeError, ValueError):
            n = 5
        top = qf.top_n_rows(rows, self.COL_JUMLAH, n, reverse=True)
        period_label = result.period.label or "Hari Ini"

        lines = [
            f"{MONEY} *PENJUALAN TERBESAR*",
            f"{CAL} {period_label}",
            SEPARATOR_LIGHT,
        ]
        total_top = 0.0
        total_komisi = 0.0
        for i, row in enumerate(top, 1):
            agen = str(row.get(self.COL_AGEN) or "-")
            customer = str(row.get(self.COL_CUSTOMER) or "-")
            nilai = self._num(row.get(self.COL_JUMLAH))
            qty = (
                self._num(row.get(self.COL_KRISTAL))
                + self._num(row.get(self.COL_SERUT))
            )
            komisi = self._num(row.get(self.COL_KOMISI))
            total_top += nilai
            total_komisi += komisi
            lines.append(
                f"{i}. *{agen}* · {format_idr(nilai)} · "
                f"{format_qty(qty)} qty · Komisi {format_idr(komisi)}"
            )
            lines.append(f"   🆔 {self._record_key(row, i)}")
            batch_id = str(row.get(self.COL_BATCH) or "").strip()
            if batch_id:
                lines.append(f"   📦 {batch_id}")
        lines.append(SEPARATOR_LIGHT)
        lines.append(f"{CHART} Total Top {len(top)}: {format_idr(total_top)}")
        lines.append(
            f"{MONEY} Total Komisi Top {len(top)}: {format_idr(total_komisi)}"
        )
        lines.append(SEPARATOR_LIGHT)
        return {"status": "SUCCESS", "message": "\n".join(lines)}

    # ---------------------------------------------------------------
    # REKAP per AGEN (skenario 10)
    # ---------------------------------------------------------------
    def _render_rekap_agen(
        self,
        rows: list[dict[str, Any]],
        result: qf.QueryResult,
        parameter: Any,
        parameter_type: Any,
    ) -> dict[str, Any]:
        if not rows:
            return {
                "status": "SUCCESS",
                "message": empty_state(
                    "Tidak ada data penjualan untuk filter yang diminta."
                ),
            }
        grouped = qf.group_rows(rows, self.COL_AGEN)
        ranking: list[dict[str, Any]] = []
        for agen, agen_rows in grouped.items():
            ranking.append({
                "agen": agen,
                "trx": len(agen_rows),
                "nilai": qf.aggregate_rows(
                    agen_rows, self.COL_JUMLAH, op="sum"
                ),
                "qty": self._total_qty(agen_rows),
                "komisi": qf.aggregate_rows(
                    agen_rows, self.COL_KOMISI, op="sum"
                ),
            })
        ranking.sort(key=lambda x: -x["nilai"])

        total_nilai = sum(a["nilai"] for a in ranking)
        total_komisi = sum(a["komisi"] for a in ranking)

        lines = [
            f"{MONEY} *REKAP PENJUALAN PER AGEN*",
            f"{CAL} Snapshot: {result.period.label or 'Hari Ini'}",
            SEPARATOR_LIGHT,
        ]
        for i, item in enumerate(ranking, 1):
            lines.append(
                f"{i}. *{item['agen']}* · {format_idr(item['nilai'])} "
                f"({item['trx']} transaksi · {format_qty(item['qty'])} qty)"
            )
            lines.append(f"   💰 Komisi: {format_idr(item['komisi'])}")
        lines.append(SEPARATOR_LIGHT)
        lines.append(f"{CHART} Total: {format_idr(total_nilai)}")
        lines.append(f"{MONEY} Total Komisi: {format_idr(total_komisi)}")
        lines.append(SEPARATOR_LIGHT)
        return {"status": "SUCCESS", "message": "\n".join(lines)}

    # ---------------------------------------------------------------
    # REKAP per TANGGAL (skenario 11)
    # ---------------------------------------------------------------
    def _render_rekap_tanggal(
        self,
        rows: list[dict[str, Any]],
        result: qf.QueryResult,
        parameter: Any,
        parameter_type: Any,
    ) -> dict[str, Any]:
        if not rows:
            return {
                "status": "SUCCESS",
                "message": empty_state(
                    "Tidak ada data penjualan untuk filter yang diminta."
                ),
            }
        grouped = qf.group_rows(rows, self.COL_TANGGAL)
        sorted_keys = sorted(
            grouped.keys(),
            key=lambda k: parse_date(k) or date.min,
            reverse=True,
        )
        lines = [
            f"{MONEY} *REKAP PENJUALAN PER TANGGAL*",
            f"{CAL} Periode: {result.period.label or 'Hari Ini'}",
            SEPARATOR_LIGHT,
        ]
        total_nilai = 0.0
        total_komisi = 0.0
        for i, key in enumerate(sorted_keys, 1):
            items = grouped[key]
            nilai = qf.aggregate_rows(items, self.COL_JUMLAH, op="sum")
            komisi = qf.aggregate_rows(items, self.COL_KOMISI, op="sum")
            total_nilai += nilai
            total_komisi += komisi
            lines.append(
                f"{i}. {format_date(key)} · {format_idr(nilai)} "
                f"({len(items)} transaksi) · Komisi {format_idr(komisi)}"
            )
        lines.append(SEPARATOR_LIGHT)
        lines.append(f"{CHART} Total: {format_idr(total_nilai)}")
        lines.append(f"{MONEY} Total Komisi: {format_idr(total_komisi)}")
        lines.append(SEPARATOR_LIGHT)
        return {"status": "SUCCESS", "message": "\n".join(lines)}

    # ---------------------------------------------------------------
    # REKAP per PRODUK (skenario 12)
    # ---------------------------------------------------------------
    def _render_rekap_produk(
        self,
        rows: list[dict[str, Any]],
        result: qf.QueryResult,
        parameter: Any,
        parameter_type: Any,
    ) -> dict[str, Any]:
        if not rows:
            return {
                "status": "SUCCESS",
                "message": empty_state(
                    "Tidak ada data penjualan untuk filter yang diminta."
                ),
            }
        total_kristal = qf.aggregate_rows(rows, self.COL_KRISTAL, op="sum")
        total_serut = qf.aggregate_rows(rows, self.COL_SERUT, op="sum")
        nilai_kristal = sum(
            (qf.to_number(r.get(self.COL_KRISTAL)) or 0.0)
            * (qf.to_number(r.get(self.COL_HARGA)) or 0.0)
            for r in rows
        )
        nilai_serut = sum(
            (qf.to_number(r.get(self.COL_SERUT)) or 0.0)
            * (qf.to_number(r.get(self.COL_HARGA)) or 0.0)
            for r in rows
        )
        total_komisi = qf.aggregate_rows(rows, self.COL_KOMISI, op="sum")

        lines = [
            f"{MONEY} *REKAP PENJUALAN PER PRODUK*",
            f"{CAL} Snapshot: {result.period.label or 'Hari Ini'}",
            SEPARATOR_LIGHT,
            f"{CRYSTAL} *Es Kristal* : {format_qty(total_kristal)} qty · "
            f"{format_idr(nilai_kristal)}",
            f"{CRYSTAL} *Es Serut*   : {format_qty(total_serut)} qty · "
            f"{format_idr(nilai_serut)}",
            SEPARATOR_LIGHT,
            f"{CHART} Total Kuantitas: "
            f"{format_qty(total_kristal + total_serut)} qty",
            f"{CHART} Total Nilai    : "
            f"{format_idr(nilai_kristal + nilai_serut)}",
            f"{MONEY} Total Komisi   : {format_idr(total_komisi)}",
            SEPARATOR_LIGHT,
        ]
        return {"status": "SUCCESS", "message": "\n".join(lines)}

    # ---------------------------------------------------------------
    # DAFTAR AGEN (skenario 16)
    # ---------------------------------------------------------------
    def _render_daftar_agen(
        self,
        rows: list[dict[str, Any]],
        result: qf.QueryResult,
        parameter: Any,
        parameter_type: Any,
    ) -> dict[str, Any]:
        if not rows:
            return {
                "status": "SUCCESS",
                "message": empty_state("Belum ada data agen penjualan."),
            }
        grouped = qf.group_rows(rows, self.COL_AGEN)
        ranking: list[dict[str, Any]] = []
        for agen, agen_rows in grouped.items():
            ranking.append({
                "agen": agen,
                "trx": len(agen_rows),
                "nilai": qf.aggregate_rows(
                    agen_rows, self.COL_JUMLAH, op="sum"
                ),
                "komisi": qf.aggregate_rows(
                    agen_rows, self.COL_KOMISI, op="sum"
                ),
            })
        ranking.sort(key=lambda x: -x["nilai"])

        total_trx = sum(a["trx"] for a in ranking)
        total_nilai = sum(a["nilai"] for a in ranking)
        total_komisi = sum(a["komisi"] for a in ranking)

        lines = [
            f"{MONEY} *DAFTAR AGEN PENJUALAN*",
            f"{CAL} Snapshot: {date.today().strftime('%d-%m-%Y')}",
            SEPARATOR_LIGHT,
        ]
        for i, item in enumerate(ranking, 1):
            lines.append(
                f"{i}. *{item['agen']}* · {item['trx']} transaksi · "
                f"{format_idr(item['nilai'])} · "
                f"Komisi {format_idr(item['komisi'])}"
            )
        lines.append(SEPARATOR_LIGHT)
        lines.append(
            f"{CHART} Total: {total_trx} transaksi · {format_idr(total_nilai)}"
        )
        lines.append(f"{MONEY} Total Komisi: {format_idr(total_komisi)}")
        lines.append(SEPARATOR_LIGHT)
        return {"status": "SUCCESS", "message": "\n".join(lines)}

    # ---------------------------------------------------------------
    # AGEN TANPA PENJUALAN (skenario 17)
    # ---------------------------------------------------------------
    def _render_agen_kosong(
        self,
        rows: list[dict[str, Any]],
        result: qf.QueryResult,
        parameter: Any,
        parameter_type: Any,
    ) -> dict[str, Any]:
        # rows = hasil filter periode (default: hari ini).
        all_rows = self.repo.all()
        all_agens = sorted({
            str(r.get(self.COL_AGEN) or "").strip()
            for r in all_rows
            if str(r.get(self.COL_AGEN) or "").strip()
        })
        active_agens = {
            str(r.get(self.COL_AGEN) or "").strip()
            for r in rows
            if str(r.get(self.COL_AGEN) or "").strip()
        }
        empty_agens = [a for a in all_agens if a not in active_agens]
        period_label = result.period.label or "Hari Ini"

        if not empty_agens:
            return {
                "status": "SUCCESS",
                "message": empty_state(
                    f"Semua agen memiliki penjualan untuk periode "
                    f"{period_label}."
                ),
            }

        lines = [
            f"{MONEY} *AGEN TANPA PENJUALAN {period_label.upper()}*",
            f"{CAL} {period_label}",
            SEPARATOR_LIGHT,
            f"{CHART} Jumlah agen : {len(empty_agens)}",
            SEPARATOR_LIGHT,
        ]
        for i, agen in enumerate(empty_agens, 1):
            lines.append(f"{i}. *{agen}*")
        lines.append(SEPARATOR_LIGHT)
        lines.append(
            f"{WARN_PRE}Agen di atas tidak memiliki transaksi penjualan "
            f"pada periode ini."
        )
        lines.append(SEPARATOR_LIGHT)
        return {"status": "SUCCESS", "message": "\n".join(lines)}

    # ---------------------------------------------------------------
    # PERBANDINGAN PERIODE (skenario 18)
    # ---------------------------------------------------------------
    def _render_compare(
        self,
        rows: list[dict[str, Any]],
        result: qf.QueryResult,
        parameter: Any,
        parameter_type: Any,
    ) -> dict[str, Any]:
        all_rows = self.repo.all()
        # Mode compare ditentukan oleh parameter ("month"/"day").
        mode = str(parameter or "day").strip().lower()
        if mode in {"month", "bulan"}:
            now_ptype, now_param = "month", date.today().strftime("%m-%Y")
            prev_month_year = (
                date.today().replace(day=1) - __import__("datetime").timedelta(days=1)
            )
            prev_ptype = "month"
            prev_param = prev_month_year.strftime("%m-%Y")
            label_now = f"Bulan Ini ({date.today().strftime('%m-%Y')})"
            label_prev = f"Bulan Lalu ({prev_param})"
        else:
            now_ptype, now_param = "today", None
            prev_ptype, prev_param = "yesterday", None
            label_now = f"Hari Ini ({date.today().strftime('%d-%m-%Y')})"
            label_prev = "Kemarin"

        r_now = qf.run_query(
            all_rows, parameter=now_param, parameter_type=now_ptype,
            col=_COL, search_columns=_SEARCH_COLUMNS,
            default_size=self.DISPLAY_LIMIT, max_size=self.DISPLAY_LIMIT,
        )
        r_prev = qf.run_query(
            all_rows, parameter=prev_param, parameter_type=prev_ptype,
            col=_COL, search_columns=_SEARCH_COLUMNS,
            default_size=self.DISPLAY_LIMIT, max_size=self.DISPLAY_LIMIT,
        )

        def _summarize(rset: qf.QueryResult) -> dict[str, Any]:
            return {
                "trx": len(rset.rows),
                "nilai": qf.aggregate_rows(
                    rset.rows, self.COL_JUMLAH, op="sum"
                ),
                "komisi": qf.aggregate_rows(
                    rset.rows, self.COL_KOMISI, op="sum"
                ),
            }

        now_s = _summarize(r_now)
        prev_s = _summarize(r_prev)
        diff_nilai = now_s["nilai"] - prev_s["nilai"]
        diff_komisi = now_s["komisi"] - prev_s["komisi"]
        pct_nilai = (
            diff_nilai / prev_s["nilai"] * 100.0
            if prev_s["nilai"] > 0 else 0.0
        )
        pct_komisi = (
            diff_komisi / prev_s["komisi"] * 100.0
            if prev_s["komisi"] > 0 else 0.0
        )

        def _signed(n: float) -> str:
            return "+" if n >= 0 else ""

        if diff_nilai > 0:
            status = "NAIK"
        elif diff_nilai < 0:
            status = "TURUN"
        else:
            status = "STABIL"

        lines = [
            f"{MONEY} *PERBANDINGAN PENJUALAN*",
            f"{CAL} {label_now} vs {label_prev}",
            SEPARATOR_LIGHT,
            f"{label_now} : {format_idr(now_s['nilai'])} "
            f"({now_s['trx']} transaksi) · "
            f"Komisi {format_idr(now_s['komisi'])}",
            f"{label_prev} : {format_idr(prev_s['nilai'])} "
            f"({prev_s['trx']} transaksi) · "
            f"Komisi {format_idr(prev_s['komisi'])}",
            SEPARATOR_LIGHT,
            f"{CHART} Selisih Nilai  : {_signed(diff_nilai)}"
            f"{format_idr(abs(diff_nilai))} "
            f"({_signed(pct_nilai)}{pct_nilai:.1f}%)",
            f"{MONEY} Selisih Komisi : {_signed(diff_komisi)}"
            f"{format_idr(abs(diff_komisi))} "
            f"({_signed(pct_komisi)}{pct_komisi:.1f}%)",
            f"{CHART} Status         : {status}",
            SEPARATOR_LIGHT,
        ]
        return {"status": "SUCCESS", "message": "\n".join(lines)}

    # ---------------------------------------------------------------
    # INFO BATCH (skenario 21)
    # ---------------------------------------------------------------
    def _render_batch(
        self,
        rows: list[dict[str, Any]],
        result: qf.QueryResult,
        parameter: Any,
        parameter_type: Any,
    ) -> dict[str, Any]:
        target = str(parameter or "").strip()
        if not target:
            return {
                "status": "SUCCESS",
                "message": empty_state(
                    "Masukkan nama agen atau batch_id untuk info batch."
                ),
            }

        # Cocokkan sebagai batch_id atau nama agen.
        matched_batch_id: str | None = None
        for r in rows:
            bid = str(r.get(self.COL_BATCH) or "").strip()
            if bid and bid.upper() == target.upper():
                matched_batch_id = bid
                break

        if matched_batch_id:
            matched = [
                r for r in rows
                if str(r.get(self.COL_BATCH) or "").strip() == matched_batch_id
            ]
        else:
            matched = [
                r for r in rows
                if str(r.get(self.COL_AGEN) or "").strip().upper()
                == target.upper()
            ]

        if not matched:
            return {
                "status": "SUCCESS",
                "message": empty_state(
                    f"Batch/agen tidak ditemukan: {target}"
                ),
            }

        batch_id = str(matched[0].get(self.COL_BATCH) or "").strip() or "-"
        agen = str(matched[0].get(self.COL_AGEN) or "").strip() or "-"
        customer = str(matched[0].get(self.COL_CUSTOMER) or "").strip() or "-"
        tanggal = format_date(matched[0].get(self.COL_TANGGAL))
        total_batch = qf.aggregate_rows(matched, self.COL_JUMLAH, op="sum")

        lines = [
            f"{BOX} *INFORMASI BATCH PENJUALAN*",
            field_line(USER, "Agen", agen, width=self.FIELD_WIDTH),
            field_line(CAL, "Tanggal", tanggal, width=self.FIELD_WIDTH),
            SEPARATOR_LIGHT,
            field_line(ID, "Batch ID", batch_id, width=self.FIELD_WIDTH),
            field_line(
                USER, "Customer", customer, width=self.FIELD_WIDTH,
            ),
            field_line(
                RECEIPT, "Total Batch",
                format_idr(total_batch), width=self.FIELD_WIDTH,
            ),
            SEPARATOR_LIGHT,
            f"{CLIP} *Transaksi dalam Batch*:",
        ]
        for i, r in enumerate(matched, 1):
            lines.append(
                f"   {i}. {format_date(r.get(self.COL_TANGGAL))} · "
                f"{format_idr(self._num(r.get(self.COL_JUMLAH)))}"
            )
        lines.append(SEPARATOR_LIGHT)
        return {"status": "SUCCESS", "message": "\n".join(lines)}

    # ---------------------------------------------------------------
    # KOMISI AGEN (skenario 22)
    # ---------------------------------------------------------------
    def _render_komisi(
        self,
        rows: list[dict[str, Any]],
        result: qf.QueryResult,
        parameter: Any,
        parameter_type: Any,
    ) -> dict[str, Any]:
        target = str(parameter or "").strip()
        if target:
            agen_rows = [
                r for r in rows
                if str(r.get(self.COL_AGEN) or "").strip().upper()
                == target.upper()
            ]
            if not agen_rows:
                return {
                    "status": "SUCCESS",
                    "message": empty_state(
                        f"Tidak ada data penjualan untuk agen: {target}"
                    ),
                }
            agen = target
        else:
            agen_rows = list(rows)
            agen = "Semua"

        total_trx = len(agen_rows)
        total_nilai = qf.aggregate_rows(
            agen_rows, self.COL_JUMLAH, op="sum"
        )
        komisi_nominal = qf.aggregate_rows(
            agen_rows, self.COL_KOMISI, op="sum"
        )
        komisi_cair = qf.aggregate_rows(
            agen_rows, self.COL_KOMMISI_CAIR, op="sum"
        )
        saldo = komisi_nominal - komisi_cair

        lines = [
            f"{MONEY} *INFORMASI KOMISI AGEN*",
            field_line(USER, "Agen", agen, width=self.FIELD_WIDTH),
            field_line(
                CAL, "Periode",
                f"s/d {date.today().strftime('%d-%m-%Y')}",
                width=self.FIELD_WIDTH,
            ),
            SEPARATOR_LIGHT,
            f"{RECEIPT} Jumlah Transaksi : {total_trx}",
            f"{BANKNOTE} Total Penjualan  : {format_idr(total_nilai)}",
            f"{MONEY} Komisi Nominal   : {format_idr(komisi_nominal)}",
            f"{MONEY} Komisi Cair      : {format_idr(komisi_cair)}",
            f"{MONEY} Saldo Komisi     : {format_idr(saldo)}",
            SEPARATOR_LIGHT,
            f"{CLIP} *Rincian per Transaksi*:",
        ]
        for i, r in enumerate(agen_rows[:10], 1):
            lines.append(
                f"   {i}. {format_date(r.get(self.COL_TANGGAL))} · "
                f"{format_idr(self._num(r.get(self.COL_JUMLAH)))} · "
                f"Komisi {format_idr(self._num(r.get(self.COL_KOMISI)))}"
            )
        lines.append(SEPARATOR_LIGHT)
        return {"status": "SUCCESS", "message": "\n".join(lines)}

    # ---------------------------------------------------------------
    # KOMISI BULAN INI (skenario 23)
    # ---------------------------------------------------------------
    def _render_komisi_bulan(
        self,
        rows: list[dict[str, Any]],
        result: qf.QueryResult,
        parameter: Any,
        parameter_type: Any,
    ) -> dict[str, Any]:
        if not rows:
            return {
                "status": "SUCCESS",
                "message": empty_state("Tidak ada data komisi bulan ini."),
            }
        total_trx = len(rows)
        total_nilai = qf.aggregate_rows(rows, self.COL_JUMLAH, op="sum")
        komisi_nominal = qf.aggregate_rows(rows, self.COL_KOMISI, op="sum")
        komisi_cair = qf.aggregate_rows(
            rows, self.COL_KOMMISI_CAIR, op="sum"
        )
        saldo = komisi_nominal - komisi_cair

        grouped = qf.group_rows(rows, self.COL_AGEN)
        ranking = [
            (agen, qf.aggregate_rows(agen_rows, self.COL_KOMISI, op="sum"))
            for agen, agen_rows in grouped.items()
        ]
        ranking.sort(key=lambda x: -x[1])
        top_agen = ranking[0] if ranking else None

        lines = [
            f"{MONEY} *TOTAL KOMISI BULAN INI*",
            f"{CAL} {result.period.label or 'Bulan Ini'}",
            SEPARATOR_LIGHT,
            f"{RECEIPT} Jumlah Transaksi : {total_trx}",
            f"{BANKNOTE} Total Penjualan  : {format_idr(total_nilai)}",
            f"{MONEY} Komisi Nominal   : {format_idr(komisi_nominal)}",
            f"{MONEY} Komisi Cair      : {format_idr(komisi_cair)}",
            f"{MONEY} Saldo Komisi     : {format_idr(saldo)}",
            SEPARATOR_LIGHT,
        ]
        if top_agen:
            lines.append(
                f"{CHART} Agen Komisi Terbesar : {top_agen[0]} "
                f"({format_idr(top_agen[1])})"
            )
            lines.append(SEPARATOR_LIGHT)
        return {"status": "SUCCESS", "message": "\n".join(lines)}

    # ---------------------------------------------------------------
    # REKAP KOMISI AGEN
    # ---------------------------------------------------------------
    def _render_komisi_rekap(
        self,
        rows: list[dict[str, Any]],
        result: qf.QueryResult,
        parameter: Any,
        parameter_type: Any,
    ) -> dict[str, Any]:
        if not rows:
            return {
                "status": "SUCCESS",
                "message": empty_state("Tidak ada data komisi agen."),
            }
        grouped = qf.group_rows(rows, self.COL_AGEN)
        ranking: list[dict[str, Any]] = []
        for agen, agen_rows in grouped.items():
            nominal = qf.aggregate_rows(
                agen_rows, self.COL_KOMISI, op="sum"
            )
            cair = qf.aggregate_rows(
                agen_rows, self.COL_KOMMISI_CAIR, op="sum"
            )
            ranking.append({
                "agen": agen,
                "nominal": nominal,
                "cair": cair,
                "saldo": nominal - cair,
            })
        ranking.sort(key=lambda x: -x["nominal"])

        total_nominal = sum(a["nominal"] for a in ranking)
        total_cair = sum(a["cair"] for a in ranking)
        total_saldo = sum(a["saldo"] for a in ranking)

        lines = [
            f"{MONEY} *REKAP KOMISI AGEN*",
            f"{CAL} Snapshot: {date.today().strftime('%d-%m-%Y')}",
            SEPARATOR_LIGHT,
        ]
        for i, item in enumerate(ranking, 1):
            lines.append(
                f"{i}. *{item['agen']}* · Nominal "
                f"{format_idr(item['nominal'])} · Cair "
                f"{format_idr(item['cair'])} · Saldo "
                f"{format_idr(item['saldo'])}"
            )
        lines.append(SEPARATOR_LIGHT)
        lines.append(f"{MONEY} Total Nominal : {format_idr(total_nominal)}")
        lines.append(f"{MONEY} Total Cair    : {format_idr(total_cair)}")
        lines.append(f"{MONEY} Total Saldo   : {format_idr(total_saldo)}")
        lines.append(SEPARATOR_LIGHT)
        return {"status": "SUCCESS", "message": "\n".join(lines)}

    # ---------------------------------------------------------------
    # DISPATCHER
    # ---------------------------------------------------------------    
    def generate(
        self,
        parameter=None,
        parameter_type=None,
        *,
        filters=None,
    ) -> dict[str, Any]:
        filters = dict(filters or {})
        rows = self.repo.all()
        ptype = str(parameter_type or "").strip().lower()
        
        if (
            ptype in ("today", "yesterday", "", None)
            and not any(filters.get(k) for k in
                        ("nama_customer", "agen", "sheet", "q"))
        ):
            rows = [
                r for r in rows
                if (qf.to_number(r.get(self.COL_JUMLAH)) or 0) != 0
            ]

        if ptype in _ALL_MODES:
            period_param: Any = None
            period_ptype: Any = "today"
            if ptype in _MODE_KOMISI_BULAN:
                if not filters.get("date_preset") and not filters.get("start_date"):
                    filters["date_preset"] = "this_month"
                period_ptype = None
            elif ptype in _MODE_DAFTAR_AGEN or ptype in _MODE_BATCH or ptype in _MODE_COMPARE:
                period_ptype = None
        else:
            period_param = parameter
            period_ptype = parameter_type

        result = qf.run_query(
            rows,
            parameter=period_param,
            parameter_type=period_ptype,
            filters=filters,
            col=_COL,
            search_columns=_SEARCH_COLUMNS,
            default_size=self.DISPLAY_LIMIT,
            max_size=self.DISPLAY_LIMIT,
        )

        # Dispatch mode.
        if ptype in _MODE_SUMMARY:
            return self._render_summary(
                result.rows, result, parameter, ptype,
            )
        if ptype in _MODE_TOP:
            return self._render_top(
                result.rows, result, parameter, ptype,
            )
        if ptype in _MODE_REKAP_AGEN:
            return self._render_rekap_agen(
                result.rows, result, parameter, ptype,
            )
        if ptype in _MODE_REKAP_TANGGAL:
            return self._render_rekap_tanggal(
                result.rows, result, parameter, ptype,
            )
        if ptype in _MODE_REKAP_PRODUK:
            return self._render_rekap_produk(
                result.rows, result, parameter, ptype,
            )
        if ptype in _MODE_DAFTAR_AGEN:
            return self._render_daftar_agen(
                result.rows, result, parameter, ptype,
            )
        if ptype in _MODE_AGEN_KOSONG:
            return self._render_agen_kosong(
                result.rows, result, parameter, ptype,
            )
        if ptype in _MODE_COMPARE:
            return self._render_compare(
                result.rows, result, parameter, ptype,
            )
        if ptype in _MODE_BATCH:
            return self._render_batch(
                result.rows, result, parameter, ptype,
            )
        if ptype in _MODE_KOMISI:
            return self._render_komisi(
                result.rows, result, parameter, ptype,
            )
        if ptype in _MODE_KOMISI_BULAN:
            return self._render_komisi_bulan(
                result.rows, result, parameter, ptype,
            )
        if ptype in _MODE_KOMISI_REKAP:
            return self._render_komisi_rekap(
                result.rows, result, parameter, ptype,
            )

        # Default: list mode (backward compatible).
        return self._render_list(
            result.rows, result, parameter, parameter_type,
        )


__all__ = ["PenjualanRepository", "SalesRepository", "PenjualanReport"]
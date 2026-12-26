# /home/nitesane98/Documents/Sistadim-ERP/src/formatters/output_formatter.py

"""Output formatter V2 untuk laporan ChatBot-MPA."""
from collections.abc import Mapping
from typing import Any
from src.formatters.table_formatter import format_table
from src.formatters.template_formatter import build_report_template
from src.ui import empty_state

REPORT_COLUMNS = {
    "delivery": ["delivery_id", "tanggal_pengiriman", "nama_customer", "no_mobil", "nama_supir", "nama_kenek", "nama_produk", "type_produk", "berat_satuan", "berat_total", "keterangan"],
    "production": ["production_id", "waktu_produksi", "shift", "nama_produk", "type_produk", "berat_satuan", "satuan", "mesin_1", "mesin_2", "mesin_3", "stock_awal", "jumlah"],
    "receivable": ["invoice_id", "nama_customer", "status", "jenis_pembayaran", "tanggal_jatuh_tempo", "tanggal_request", "nama_produk", "type_produk", "quantity_kg", "harga", "jumlah"],
    "unpaid": ["customer_id", "tanggal_invoice", "nama_customer", "nama_product", "type_product", "berat_satuan_kg", "subtotal", "jumlah"],
    "due_today": ["invoice_id", "nama_customer", "status", "jenis_pembayaran", "tanggal_jatuh_tempo", "tanggal_request", "nama_produk", "type_produk", "quantity_kg", "harga", "jumlah"],
}


def _display_rows(report_type: str, result: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Map legacy/source aliases to the locked report presentation fields."""
    mapped = []
    for row in result:
        item = dict(row)
        item.setdefault("no_mobil", item.get("nomor_kendaraan", item.get("no_kendaraan", "")))
        item.setdefault("nama_customer", item.get("name_customer", item.get("customer_name", "")))
        item.setdefault("nama_produk", item.get("nama_product", item.get("name_product", "")))
        item.setdefault("type_produk", item.get("type_product", ""))
        item.setdefault("berat_satuan", item.get("berat_satuan_kg", ""))
        item.setdefault("quantity_kg", item.get("quantity", item.get("berat_total", item.get("berat_satuan_kg", ""))))
        item.setdefault("harga", item.get("harga_rp", item.get("price", "")))
        item.setdefault("tanggal_request", item.get("tanggal_invoice", item.get("tanggal", "")))
        item.setdefault("waktu_produksi", item.get("tanggal_produksi", ""))
        item.setdefault("shift", item.get("shift", ""))
        item.setdefault("nama_produk", item.get("nama_product", ""))
        if not item.get("jumlah") and item.get("subtotal"):
            item["jumlah"] = item.get("subtotal")
        mapped.append(item)
    return mapped


def _format_rows(report_type: str, result: list[dict[str, Any]]) -> str:
    return format_table(_display_rows(report_type, result), REPORT_COLUMNS[report_type])


def format_output(report_type: str, result: Any) -> str:
    report_type = str(report_type or "").strip().lower()
    if report_type not in REPORT_COLUMNS:
        raise ValueError(f"Jenis report tidak didukung: {report_type}")
    if isinstance(result, str):
        return build_report_template(report_type, result)
    if isinstance(result, list):
        rows = [row for row in result if isinstance(row, Mapping)]
        return build_report_template(report_type, _format_rows(report_type, rows)) if rows else build_report_template(report_type, empty_state("Tidak ada data ditemukan."))
    raise TypeError("Output report harus berupa list atau string.")

# /home/nitesane98/Documents/Sistadim-ERP/src/ui/response_format.py
"""Helper builder format UI WhatsApp.

Seluruh template kanonik dibangun di sini agar output modul layanan seragam
dan mudah diuji. Helper ini HANYA menghasilkan teks; tidak ada logic bisnis.
Setiap fungsi memakai konstanta dari emojis/mobile sehingga tidak ada
literal emoji/separator yang hidup tersebar di modul lain.
"""

from __future__ import annotations

import re
from datetime import date, datetime, timedelta
from typing import Any

from src.ui.emojis import (
    ACTION_PROMPT,
    EMPTY,
    ERR,
    MENU_PROMPT_KEMBALI,
    MENU_PROMPT_LOGIN,
    OK,
    WARN_PRE,
)
from src.ui.mobile import BULLET, SEPARATOR_LIGHT

MAX_ITEMS = 10

_SECRET_KEYS = frozenset({
    "password", "password_hash", "passwd", "token", "access_token",
    "refresh_token", "secret", "api_key", "apikey",
    "claude_api_key",
})

_LABELS = {
    "user_id": "User ID",
    "nama": "Nama",
    "nama_lengkap": "Nama",
    "name": "Nama",
    "username": "Username",
    "role_name": "Role",
    "nama_role": "Role",
    "role_id": "Role",
    "role_code": "Role code",
    "status": "Status",
    "product_id": "Product ID",
    "nama_product": "Nama Produk",
    "name_product": "Nama Produk",
    "type_product": "Tipe",
    "satuan": "Satuan",
    "berat": "Berat",
    "berat_satuan_kg": "Berat (Kg)",
    "customer_id": "Kode Customer",
    "kode_pelanggan": "Kode",
    "nama_customer": "Nama Customer",
    "nomor_whatsapp": "WhatsApp",
    "timestamp": "Timestamp",
    "action": "Action",
    "entity_type": "Entity",
    "entity_id": "Entity ID",
    "reason": "Reason",
    "ip_address": "IP",
    "request_id": "Request ID",
    "audit_id": "Audit ID",
    "full_access": "Full access",
    "created_at": "Dibuat",
    "updated_at": "Diubah",
    "record_id": "Record",
    "transaction_count": "Transaksi",
    "due_note": "Jatuh tempo",
    "outstanding": "Piutang",
    "total": "Total",
    "invoice_count": "Invoice",

    # ============================================================
    # [LENGKAP-AI] Data tambahan dari src/ai/*
    # ============================================================
    "intent": "Intent",
    "entity": "Entity",
    "confidence": "Confidence",
    "date": "Tanggal",
    "date_preset": "Preset Tanggal",
    "sheet": "Sheet",
    "product": "Produk",
    "vehicle": "Kendaraan",
    "shift": "Shift",
    "parameter_type": "Tipe Parameter",
    "missing": "Slot Kosong",
    "notes": "Catatan",
    "layer": "Layer",
    "slots": "Slots",
    "claude_reason": "Alasan Claude",
    "parts": "Bagian",
    "raw_text": "Teks Asli",
    "normalized": "Teks Normal",
    "customer": "Customer",
    "agen": "Agen",
    "sub_agent": "Sub Agen",
    "sub_agen": "Sub Agen",
    "produk": "Produk",
    "mobil": "Mobil",
    "nomor_mobil": "Nomor Mobil",
    "kendaraan": "Kendaraan",
    "supir": "Supir",
    "driver": "Driver",
    "supir_kenek": "Supir/Kenek",
    "mesin": "Mesin",
    "status_transaksi": "Status Transaksi",
    "status_piutang": "Status Piutang",
    "status_pembayaran": "Status Pembayaran",
    "status_komisi": "Status Komisi",
    "ambil_kirim": "Ambil/Kirim",
    "invoice_id": "Invoice ID",
    "no_inv": "No. Invoice",
    "start_date": "Tanggal Mulai",
    "end_date": "Tanggal Akhir",
    "hanya_belum_lunas": "Hanya Belum Lunas",
    "unpaid": "Belum Lunas",
    "hanya_tanpa_pembayaran": "Hanya Tanpa Pembayaran",
    "no_payment": "Tanpa Pembayaran",
    "has_payment": "Sudah Dibayar",
    "min_piutang": "Min Piutang",
    "max_piutang": "Max Piutang",
    "min_outstanding": "Min Outstanding",
    "max_outstanding": "Max Outstanding",
    "min_pembayaran": "Min Pembayaran",
    "max_pembayaran": "Max Pembayaran",
    "min_total_invoice": "Min Total Invoice",
    "max_total_invoice": "Max Total Invoice",
    "min_saldo": "Min Saldo",
    "max_saldo": "Max Saldo",
    "min_sisa_piutang": "Min Sisa Piutang",
    "max_sisa_piutang": "Max Sisa Piutang",
    "page": "Halaman",
    "page_size": "Ukuran Halaman",
    "sort_by": "Urut Berdasarkan",
    "sort_dir": "Arah Urut",
    "q": "Kata Kunci",
    "phrase": "Frasa",
    "operation": "Operasi",
    "is_correct": "Benar?",
    "frequency": "Frekuensi",
    "operation_source": "Sumber Operasi",
}


def human_label(key: str) -> str:
    text = str(key or "").strip()
    if not text:
        return "??"
    lowered = text.casefold()
    if lowered in _LABELS:
        return _LABELS[lowered]
    parts = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", text)
    parts = parts.replace("_", " ").strip()
    return (parts[:1].upper() + parts[1:]) if parts else text


def _parse_nominal(value: Any) -> int:
    if isinstance(value, bool):
        return 0
    if isinstance(value, (int, float)):
        try:
            return int(round(float(value)))
        except (TypeError, ValueError, OverflowError):
            return 0

    text = str(value or "").strip()
    if not text:
        return 0
    
    for token in ("Rp.", "rp.", "IDR", "idr", "Rp", "rp", "RP"):
        text = text.replace(token, "")
    text = text.strip()

    clean = "".join(c for c in text if c.isdigit() or c in ".,-")
    if not clean or clean in {"-", ".", ",", "-.", "-,"}:
        return 0

    negative = clean.startswith("-")
    if negative:
        clean = clean[1:]

    has_dot = "." in clean
    has_comma = "," in clean

    def _to_int_from_digits(seq: str) -> int:
        digits = re.sub(r"[^\d]", "", seq)
        return int(digits) if digits else 0

    if has_dot and has_comma:
        if clean.rfind(",") > clean.rfind("."):
            integer_part = clean.rpartition(",")[0].replace(".", "")
        else:
            integer_part = clean.rpartition(".")[0].replace(",", "")
        result = _to_int_from_digits(integer_part)
        return -result if negative else result

    if has_dot:
        parts = clean.split(".")
        if len(parts) > 1 and all(len(p) == 3 for p in parts[1:]):
            result = _to_int_from_digits(clean)
            return -result if negative else result
        try:
            result = int(round(float(clean)))
        except ValueError:
            result = _to_int_from_digits(clean)
        return -result if negative else result

    if has_comma:
        parts = clean.split(",")
        if len(parts) > 1 and all(len(p) == 3 for p in parts[1:]):
            result = _to_int_from_digits(clean)
            return -result if negative else result
        try:
            result = int(round(float(clean.replace(",", "."))))
        except ValueError:
            result = _to_int_from_digits(clean)
        return -result if negative else result

    result = _to_int_from_digits(clean)
    return -result if negative else result


def format_idr(value: Any) -> str:
    number = _parse_nominal(value)
    sign = "-" if number < 0 else ""
    return f"{sign}Rp{abs(number):,}".replace(",", ".")


def format_qty(value: Any) -> str:
    if value is None or value == "":
        return "-"
    try:
        number = float(str(value).replace(",", "").strip())
    except (TypeError, ValueError):
        return str(value).strip() or "-"
    if number == int(number):
        return f"{int(number):,}".replace(",", ".")
    return f"{number:g}"


def header(title: str) -> str:
    return f"*{title}*"


def section(title: str) -> str:
    return f"*{title}*"


def divider() -> str:
    return SEPARATOR_LIGHT


def divider_heavy() -> str:
    return SEPARATOR_LIGHT


def menu_item(number, label) -> str:
    return f"{number} {label}"


def list_item(index, name) -> str:
    return f"{index}. {name}"


def bullet(text) -> str:
    return f"{BULLET} {text}"


def error(text) -> str:
    return f"{ERR}{text}"


def success(text) -> str:
    return f"{OK}{text}"


def warn(text) -> str:
    return f"{WARN_PRE}{text}"


def empty_state(text) -> str:
    return f"{EMPTY} {text}"


def prompt_step(spec, detail) -> str:
    return f"✅ OK. Langkah {spec}: {detail}"


def action_prompt(text="nomor pilihan") -> str:
    return f"{ACTION_PROMPT}{text}"


def menu_prompt_kembali() -> str:
    return MENU_PROMPT_KEMBALI


def menu_prompt_login() -> str:
    return MENU_PROMPT_LOGIN


def report_header(emoji: str, title: str, context: str = "") -> str:
    """Header laporan kanonik."""
    lines = [f"{emoji} *{title}*"]
    if context:
        lines.append(context)
    lines.append("")
    return "\n".join(lines)


def data_line(label: str, value, width: int = 15, *, tight: bool = False, indent: int = 2) -> str:
    label = str(label)
    col = max(width, len(label) + (0 if tight else 1))
    return f"{' ' * indent}{label:<{col}}: {value}"


def header_heavy(title: str) -> str:
    return f"{header(title)}\n{divider()}"


def list_renderer(entity: str, data: Any):
    """Format daftar ringkas produk/customer untuk command READ daftar."""
    if not isinstance(data, list) or not data:
        return None
    labels = {"customer": "CUSTOMER", "product": "PRODUK", "produk": "PRODUK"}
    label = labels.get(str(entity or "").lower())
    if label is None:
        return None
    lines = []
    for i, row in enumerate(data[:MAX_ITEMS], 1):
        if not isinstance(row, dict):
            return None
        if label == "CUSTOMER":
            name = row.get("nama_customer") or row.get("customer_id") or "-"
            wa = row.get("nomor_whatsapp") or ""
            lines.append(f"{i}. {name}" + (f" ({wa})" if wa else ""))
        else:
            name = row.get("nama_product") or row.get("product_id") or "-"
            lines.append(f"{i}. {name}")
    extra = f"\n{more_items(len(data) - MAX_ITEMS)}" if len(data) > MAX_ITEMS else ""
    return (
        f"📋 *DAFTAR {label}* ({len(data)})\n"
        f"{divider()}\n"
        + "\n".join(lines)
        + extra
    )


def detail_renderer(data: Any) -> str | None:
    if isinstance(data, dict):
        lines = []
        for key, value in data.items():
            if str(key).casefold() in _SECRET_KEYS:
                value = "********"
            lines.append(f"{human_label(key)} : {value}")
        return "\n".join(lines) if lines else None
    if data is None:
        return None
    return str(data)


def generic_list_renderer(data: Any, limit: int = MAX_ITEMS) -> str:
    if not isinstance(data, list):
        return detail_renderer(data) or "-"
    lines = []
    for index, item in enumerate(data[:limit], 1):
        if isinstance(item, dict):
            fields = list(item.items())[:4]
            parts = [f"{human_label(k)}: {v}" for k, v in fields]
            lines.append(f"{index}. {' • '.join(parts)}")
        else:
            lines.append(f"{index}. {item}")
    if len(data) > limit:
        lines.append(more_items(len(data) - limit))
    return "\n".join(lines) if lines else "-"


_EXCEL_EPOCH = date(1899, 12, 30)
_ISO_RE = re.compile(r"(\d{4})-(\d{1,2})-(\d{1,2})")
_SERIAL_MIN = 20000
_SERIAL_MAX = 80000
_TS_FORMATS = (
    "%d-%m-%Y",
    "%d/%m/%Y",
    "%Y-%m-%d",
    "%Y/%m/%d",
    "%Y-%m-%d %H:%M:%S",
)


def parse_date(value: Any, *, iso_search: bool = False, serial: bool = False):
    raw = str(value or "").strip().replace("Z", "+00:00")
    if not raw:
        return None
    try:
        return datetime.fromisoformat(raw).date()
    except ValueError:
        pass
    if iso_search:
        iso = _ISO_RE.search(raw)
        if iso:
            try:
                return date(int(iso.group(1)), int(iso.group(2)), int(iso.group(3)))
            except ValueError:
                return None
    for fmt in _TS_FORMATS:
        try:
            return datetime.strptime(raw, fmt).date()
        except ValueError:
            continue
    if serial:
        digits = raw.replace(",", "").replace(".", "", 1).strip()
        if digits.isdigit():
            number = int(digits)
            if _SERIAL_MIN < number < _SERIAL_MAX:
                return _EXCEL_EPOCH + timedelta(days=number)
    return None


def format_date(value: Any, **kwargs) -> str:
    parsed = parse_date(value, **kwargs)
    return parsed.strftime("%d-%m-%Y") if parsed else (str(value or "").strip() or "-")


def format_invoice_dates(values, **kwargs) -> list[str]:
    dates = []
    for value in values or []:
        text = str(value or "").strip()
        if text:
            dates.append(format_date(text, **kwargs))
    return dates


def field_line(emoji: str, label: str, value, width: int = 10) -> str:
    label = str(label or "")
    col = max(width, len(label))
    return f"{emoji} {label:<{col}}: {value}"


def more_items(hidden: int, noun: str = "lainnya") -> str:
    return f"… dan {hidden} {noun}."


REPORT_TITLES = {
    "delivery": "LAPORAN PENGIRIMAN",
    "production": "LAPORAN PRODUKSI",
    "receivable": "LAPORAN PIUTANG",
    "unpaid": "DAFTAR BELUM PEMBAYARAN",
    "due_today": "INVOICE JATUH TEMPO HARI INI",
}

REPORT_TITLE_EMOJI = {
    "delivery": "📦",
    "production": "🏭",
    "receivable": "💰",
    "unpaid": "💰",
    "due_today": "🧾",
}


def report_emoji(report_type: str) -> str:
    return REPORT_TITLE_EMOJI.get(str(report_type or "").strip().lower(), "")


def report_title(report_type: str) -> str:
    return REPORT_TITLES.get(str(report_type or "").strip().lower(), "LAPORAN")


def report_block(emoji: str, title: str, body: str = "") -> str:
    heading = f"{emoji} *{title}*".strip()
    body = str(body or "").strip()
    return heading if not body else f"{heading}\n\n{body}"
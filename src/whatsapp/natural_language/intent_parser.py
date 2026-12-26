# /home/nitesane98/Documents/Sistadim-ERP/src/whatsapp/natural_language/intent_parser.py
"""[REFACTOR-QUERY-FILTER] Sentralisasi parsing parameter/filter.

Seluruh logika `_find_parameter`, `_find_filters`, `_clean_name`,
`_is_all_stopwords`, `_name_terminators_alt`, `_catchall_stopwords_alt`,
dan konstanta stopword/honorifik terkait kini berada di
`src.services.query_filter`. Modul ini menyediakan **thin wrappers**
saja.

Kontrak publik `IntentParser` TIDAK BERUBAH:
    parser.parse(text) → ParsedIntent | None

Semua pemanggil lama (command_handler, intent_router, ai/command_interpreter,
QA tester) tetap menerima hasil identik dengan versi sebelum refactor.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any

from src.services import query_filter as qf


@dataclass(frozen=True)
class ParsedIntent:
    action: str
    entity: str | None = None
    parameter: str | None = None
    parameter_type: str | None = None
    record_id: str | None = None
    data: dict | None = None
    filters: dict | None = None


class IntentParser:

    _ENTITIES = {
        "produksi":     ("produksi", "prodksi", "pabrik", "mesin"),
        "penjualan":    ("penjualan", "transaksi", "trx", "sales", "jualan"),
        "pengiriman":   ("pengiriman", "delivery", "kirim", "pickup", "muat", "loading"),
        "invoice":      ("invoice", "faktur", "tagihan", "tenggang", "inv"),
        "piutang":      ("piutang", "receivable", "outstanding",
                         "penerimaan", "pendapatan"),
        "customer":     ("customer", "pelanggan", "agen"),
        "product":      ("produk", "product", "barang"),
        "riject":       ("riject", "reject", "retur", "pengembalian"),
        "cctv":         ("cctv", "kamera", "validasi cctv"),
        "pembayaran":   ("pembayaran", "bayaran", "payment", "pelunasan", "dibayar"),
        "komisi":       ("komisi", "commission"),
    }

    _GREETINGS = re.compile(
        r"^(hi|hai|halo|hello|hallo|hei|pagi|siang|sore|malam|"
        r"selamat(\s+(pagi|siang|sore|malam))?|"
        r"assalamualaikum|salam)[!,.\s]*$",
        re.I,
    )

    _POLITE_PREFIXES: tuple[str, ...] = (
        r"^(?:hai|hi|halo|hello|hei|pagi|siang|sore|malam)[,.\s]+",
        r"^(?:tolong|mohon)\s+",
        r"^(?:saya|aku|gue|gw)\s+(?:mau|ingin|pengen|butuh|minta)\s+"
        r"(?:lihat|lihatkan|lihatin|lht|dapatkan|terima|akses|buka|cek)?\s*",
        r"^(?:tolong\s+)?(?:kirim(?:kan)?|berikan|beri|minta|kasih)\s+"
        r"(?:saya\s+|kami\s+)?",
        r"^(?:mau|ingin|pengen|butuh)\s+"
        r"(?:lihat|lihatkan|lihatin|lht|dapatkan|terima|akses|buka|cek)?\s*",
    )

    _SYNONYMS: dict[str, str] = {
        r"\bdaya\s+terima\b": "penerimaan",
        r"\bdata\s+yang\s+diterima\b": "penerimaan",
        r"\byang\s+diterima\b": "penerimaan",
        r"\bditerima\b": "penerimaan",
        r"\bdata\s+terima\b": "penerimaan",
        r"\binv\b": "invoice",
    }

    _INPUT_PATTERNS = re.compile(
        r"\b(input|catat|masukkan|entri)\s+(?:data\s+)?"
        r"(penjualan|produksi|pengiriman|delivery)\b",
        re.I,
    )
    _INPUT_ENTITY_MAP = {"delivery": "pengiriman"}

    def __init__(self):
        pass

    # ==================================================================
    # THIN WRAPPERS — delegasi ke `query_filter` (single source of truth)
    # ==================================================================
    @staticmethod
    def _clean_name(value: str) -> str | None:
        return qf.clean_name(value)

    @staticmethod
    def _is_all_stopwords(candidate: str) -> bool:
        return qf.is_all_stopwords(candidate)

    @staticmethod
    def _name_terminators_alt() -> str:
        return qf._name_terminators_alt()

    @staticmethod
    def _catchall_stopwords_alt() -> str:
        return qf._catchall_stopwords_alt()

    @staticmethod
    def _to_number(value: Any):
        return qf.to_number(value)

    @staticmethod
    def _find_parameter(value: str) -> tuple[str | None, str | None]:
        return qf.find_parameter(value)

    @staticmethod
    def _find_filters(value: str, entity: str | None) -> dict:
        """Delegasi ke `query_filter.find_filters`."""
        return qf.find_filters(value, entity)

    # ==================================================================
    # NORMALISASI (tidak berubah)
    # ==================================================================
    @staticmethod
    def _normalize(text: str) -> str:
        value = " ".join(str(text or "").strip().lower().split())
        # Dedupe kata berulang berurutan.
        value = re.sub(r"\b(\w+)(?:\s+\1)+\b", r"\1", value)
        return value

    @classmethod
    def _strip_polite_prefix(cls, value: str) -> str:
        prev = None
        while prev != value:
            prev = value
            for pattern in cls._POLITE_PREFIXES:
                value = re.sub(pattern, "", value, count=1, flags=re.I).strip()
        return value

    @classmethod
    def _apply_synonyms(cls, value: str) -> str:
        for pattern, replacement in cls._SYNONYMS.items():
            value = re.sub(pattern, replacement, value, flags=re.I)
        return value

    @staticmethod
    def _extract_json_block(value: str) -> dict | None:
        match = re.search(r'\{\s*"', value)
        if not match:
            return None
        start = match.start()
        depth = 0
        in_string = False
        escape = False
        end = None
        for i in range(start, len(value)):
            ch = value[i]
            if escape:
                escape = False
                continue
            if ch == "\\":
                escape = True
                continue
            if ch == '"':
                in_string = not in_string
                continue
            if in_string:
                continue
            if ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
                if depth == 0:
                    end = i + 1
                    break
        if end is None:
            return None
        try:
            parsed = json.loads(value[start:end])
        except (json.JSONDecodeError, ValueError):
            return None
        if isinstance(parsed, dict) and parsed:
            return parsed
        return None

    # ==================================================================
    # ENTRY POINT (perilaku identik dengan versi sebelum refactor)
    # ==================================================================
    def parse(self, text: str) -> ParsedIntent | None:
        value = self._normalize(text)
        if not value:
            return None
        if self._GREETINGS.fullmatch(value):
            return ParsedIntent("GREETING")

        value = self._apply_synonyms(value)
        value = self._strip_polite_prefix(value)
        if not value:
            return ParsedIntent("GREETING")

        if re.fullmatch(r"(logout|keluar|log out)", value):
            return ParsedIntent("LOGOUT")
        if re.search(r"\b(help|bantuan|cara menggunakan)\b", value):
            return ParsedIntent("HELP")
        if re.search(
            r"\b(menu|menu utama|tampilkan menu|buka menu|kembali ke menu)\b",
            value,
        ):
            return ParsedIntent("MENU")

        if re.fullmatch(
            r"(?:laporan|report|lapor)\s+terbaru(?:\s+hari\s+ini)?",
            value,
        ):
            return ParsedIntent("REPORT_LATEST")

        user_crud_match = re.search(
            r"\b(create|tambah(?:kan)?|buat(?:kan)?|add|input|update|ubah|edit|"
            r"perbarui|perbaharui|delete|hapus(?:kan)?|remove|buang)\s+"
            r"(?:user|pengguna)\b",
            value, re.I,
        )
        if user_crud_match:
            verb = user_crud_match.group(1).lower()
            if verb in {"create", "tambah", "tambahkan", "buat", "buatkan", "add", "input"}:
                user_action = "CREATE"
            elif verb in {"update", "ubah", "edit", "perbarui", "perbaharui"}:
                user_action = "UPDATE"
            else:
                user_action = "DELETE"
            user_rid = None
            if user_action in {"UPDATE", "DELETE"}:
                rid_m = re.search(r"\b(USR\d+)\b", value, re.I)
                user_rid = rid_m.group(1) if rid_m else None
            return ParsedIntent(
                user_action,
                "user",
                record_id=user_rid,
                data=IntentParser._extract_json_block(value) or {},
            )

        if re.search(
            r"\b(siapa|role|peran|jabatan|permission|permissions|hak\s+akses|identitas)\b",
            value,
        ) and re.search(r"\bsaya\b", value) and not re.search(
            r"\b(laporan|report|lapor|input|daftar|lihat|cari)\b", value
        ):
            return ParsedIntent("WHOAMI")

        if re.search(r"\b(jatuh tempo|tempo|tenggang)\b", value) and (
            re.search(r"\b(invoice|faktur|tagihan|inv)\b", value)
            or re.search(r"\b(laporan|report|lapor|data|daftar|list)\b", value)
        ) and not re.search(
            r"\b(input|masukkan|memasukkan|isi|tambah|buat|buatkan|create)\b.*\bpenjualan\b",
            value,
        ):
            parameter, parameter_type = self._find_parameter(value)
            filters = self._find_filters(value, "invoice")

            if parameter_type in (None, "due_day"):
                m = re.search(
                    r"(?:tanggal\s+)?(\d{1,2})\s+"
                    r"(januari|februari|maret|april|mei|juni|juli|agustus|"
                    r"september|oktober|november|desember)\s+(\d{4})\b",
                    value, re.I,
                )
                if m:
                    day, month_name, year = m.groups()
                    month_map = {
                        "januari": 1, "februari": 2, "maret": 3, "april": 4,
                        "mei": 5, "juni": 6, "juli": 7, "agustus": 8,
                        "september": 9, "oktober": 10, "november": 11, "desember": 12,
                    }
                    month = month_map.get(month_name.lower())
                    if month:
                        parameter = f"{int(day):02d}-{month:02d}-{year}"
                        parameter_type = "date"

            # Fallback 1: nama setelah keyword invoice/faktur/tagihan/inv.
            if parameter is None and parameter_type is None:
                m = re.search(
                    r"\b(?:invoice|faktur|tagihan|tenggang|inv)\s+"
                    r"(?:jatuh\s+tempo\s+)?"
                    r"([a-z0-9 .,&'/-]+?)"
                    r"(?=\s+(?:yang\s+)?(?:jatuh\s+tempo|tempo|tenggang)\b|$)",
                    value, re.I,
                )
                if m:
                    candidate = m.group(1).strip()
                    if (
                        candidate
                        and not re.match(r"^\d+$", candidate)
                        and not self._is_all_stopwords(candidate)
                    ):
                        parameter = candidate
                        parameter_type = "name"
                        filters["nama_customer"] = candidate

            if parameter is None and parameter_type is None:
                m = re.search(
                    r"\b(?:agen|agent|customer|pelanggan|sheet)\s+"
                    r"([a-z0-9 .,&'/-]+?)$",
                    value, re.I,
                )
                if m:
                    candidate = self._clean_name(m.group(1))
                    if candidate:
                        parameter = candidate
                        parameter_type = "name"
                        filters["nama_customer"] = candidate

            return ParsedIntent(
                "INVOICE_DUE", "invoice",
                parameter, parameter_type, filters=filters,
            )

        # ---- REPORT ----
        if re.search(r"\b(laporan|report|lapor)\b", value):
            entity = self._find_entity(value)
            parameter, parameter_type = self._find_parameter(value)
            if entity:
                return ParsedIntent(
                    "REPORT", entity, parameter, parameter_type,
                    filters=self._find_filters(value, entity),
                )
            return ParsedIntent("REPORT_MENU")

        # ---- Entity + query ----
        entity = self._find_entity(value)
        if entity:
            is_report = bool(re.search(r"\b(laporan|report|lapor)\b", value))
            is_query = bool(re.search(
                r"\b(lihat|lihatkan|tampilkan|tunjukkan|buka|cek|cari|data|informasi|daftar|list)\b",
                value,
            ))
            is_time = bool(re.search(
                r"\b(hari ini|today|kemarin|kemaren|yesterday|sekarang|saat ini)\b",
                value,
            ))
            has_date = bool(re.search(r"\b\d{1,2}[/-]\d{1,2}[/-]\d{4}\b", value))
            has_per_group = bool(re.search(
                r"\b(per|berdasarkan)\s+(shift|produk|barang)\b", value,
            ))
            has_shift_or_mesin = bool(re.search(
                r"\b(shift\s+(?:s\s*)?\d|mesin\s+(?:m\s*)?\d)\b", value,
            ))

            if is_report or is_query or is_time or has_date or has_per_group or has_shift_or_mesin:
                parameter, parameter_type = self._find_parameter(value)
                return ParsedIntent(
                    "REPORT", entity, parameter, parameter_type,
                    filters=self._find_filters(value, entity),
                )

        m = self._INPUT_PATTERNS.search(value)
        if m:
            entity = self._INPUT_ENTITY_MAP.get(m.group(2).lower(), m.group(2).lower())
            if entity in {"penjualan", "produksi", "pengiriman"}:
                return ParsedIntent("INPUT", entity)

        crud = self._parse_crud(value)
        if crud is not None:
            return crud

        if re.search(
            r"\b(lihat|lihatkan|tampilkan|update|buka|cek|data|informasi|cari|tunjukkan)\b",
            value,
        ):
            entity = self._find_entity(value)
            if entity:
                parameter, parameter_type = self._find_parameter(value)
                return ParsedIntent(
                    "REPORT", entity, parameter, parameter_type,
                    filters=self._find_filters(value, entity),
                )
        return None

    # ================
    # CRUD helpers
    # ================
    def _parse_crud(self, value: str) -> ParsedIntent | None:
        entity = self._find_entity(value)
        if not entity:
            return None

        if re.search(r"\b(hapus|delete|hapuskan|buang)\b", value):
            record_id = self._extract_record_id(value, entity)
            return ParsedIntent("DELETE", entity, record_id=record_id)

        if re.search(r"\b(ubah|edit|update|perbarui|perbaharui)\b", value):
            record_id = self._extract_record_id(value, entity)
            data = self._extract_fields(value, entity)
            return ParsedIntent("UPDATE", entity, record_id=record_id, data=data)

        if re.search(r"\b(tambah|tambahkan|buat|buatkan|create|masukkan|input)\b", value):
            data = self._extract_fields(value, entity)
            return ParsedIntent("CREATE", entity, data=data)

        if re.search(
            r"\b(cari|temukan|ambil|lihat|lihatkan|tampilkan|tunjukkan|baca|daftar|list)\b",
            value,
        ):
            record_id = self._extract_record_id(value, entity)
            return ParsedIntent(
                "READ", entity, record_id=record_id,
                filters=self._find_filters(value, entity),
            )
        return None

    @staticmethod
    def _extract_record_id(value: str, entity: str) -> str | None:
        patterns = {
            "invoice":   r"\b(?:inv(?:oice)?[-/]?|nomor invoice\s*)[a-z0-9/_-]*\d+[a-z0-9/_-]*\b|\bINV\d+\b",
            "customer":  r"\bCUST\d+\b",
            "product":   r"\bPROD\d+\b",
            "penjualan": r"\b(?:PJ[-/]?\d+|\d{3,})\b",
            "payment":   r"\b(?:PAY|PEMB)\d+\b",
            "delivery":  r"\bDEL[-/]?[A-Z0-9-]+\b",
            "production":r"\bPROD[-/]?\d+\b",
            "penerimaan":r"\b\d{3,}\b",
            "commission":r"\bCOM\d+\b",
            "reject":    r"\b(?:REJ|RJC)\d+\b",
        }
        pattern = patterns.get(entity)
        if not pattern:
            return None
        m = re.search(pattern, value, re.I)
        return m.group(0) if m else None

    @staticmethod
    def _extract_fields(value: str, entity: str) -> dict:
        json_data = IntentParser._extract_json_block(value)
        if json_data is not None:
            return json_data

        data = {}
        aliases = {
            "customer": {
                "nama_customer": r"(?:nama(?:\s+customer)?|pelanggan|customer)\s*(?:menjadi|adalah|:)?\s*([a-z0-9 .&'/-]+?)(?=\s+(?:dengan|nomor|wa|whatsapp|status|alamat|email)\b|$)",
                "nomor_whatsapp": r"(?:nomor\s*(?:whatsapp|wa)|whatsapp|wa)\s*(?:menjadi|adalah|:)?\s*(\+?\d[\d -]{7,})",
            },
            "product": {
                "nama_product": r"(?:nama\s*produk|produk)\s*(?:menjadi|adalah|:)?\s*([a-z0-9 .&'/-]+?)(?=\s+(?:type|tipe|berat|harga|status)\b|$)",
                "type_product": r"(?:type|tipe)\s*(?:produk)?\s*(?:menjadi|adalah|:)?\s*([a-z0-9 .&'/-]+?)(?=\s+(?:berat|harga|status)\b|$)",
                "berat_satuan_kg": r"(?:berat|berat satuan)\s*(?:kg)?\s*(?:menjadi|adalah|:)?\s*(\d+(?:[.,]\d+)?)",
            },
            "penjualan": {
                "agen": r"(?:agen|pelanggan|customer)\s*(?:menjadi|adalah|:)?\s*([a-z0-9 .&'/-]+?)(?=\s+(?:produk|jumlah|qty|harga|jatuh tempo|pembayaran|ambil|kirim)\b|$)",
                "jumlah_penjualan": r"(?:jumlah|qty|kuantitas)\s*(?:menjadi|adalah|:)?\s*(\d+(?:[.,]\d+)?)",
                "harga": r"(?:harga|harga per unit)\s*(?:menjadi|adalah|:)?\s*(?:rp\s*)?([\d.,]+)",
                "jatuh_tempo": r"(?:jatuh tempo|tempo)\s*(?:menjadi|adalah|:)?\s*(\d{1,2}[/-]\d{1,2}[/-]\d{4}|-)",
                "pembayaran": r"(?:pembayaran|bayar)\s*(?:menjadi|adalah|:)?\s*(?:rp\s*)?([\d.,]+)",
                "ambil_kirim": r"\b(ambil|kirim)\b",
            },
            "invoice": {
                "nomor_invoice": r"(?:nomor invoice|invoice|faktur)\s*(?:menjadi|adalah|:)?\s*([a-z0-9/_-]+)",
                "nama_customer": r"(?:customer|pelanggan)\s*(?:menjadi|adalah|:)?\s*([a-z0-9 .&'/-]+?)(?=\s+(?:produk|total|status|jatuh tempo)\b|$)",
                "tanggal_jatuh_tempo": r"(?:jatuh tempo|tempo)\s*(?:menjadi|adalah|:)?\s*(\d{1,2}[/-]\d{1,2}[/-]\d{4})",
                "status_invoice": r"status\s*(?:invoice)?\s*(?:menjadi|adalah|:)?\s*([a-z0-9 _-]+)",
            },
        }
        clean = re.sub(
            r"\b(?:tambah(?:kan)?|buat(?:kan)?|create|input|masukkan|ubah|edit|update|"
            r"perbarui|perbaharui|hapus|delete|hapuskan|buang|cari|tampilkan|lihat|"
            r"lihatkan|tunjukkan)\b",
            " ", value, flags=re.I,
        )
        if entity in {"customer", "product", "penjualan", "invoice"}:
            clean = re.sub(
                r"\b(?:CUST|INV|PROD|PJ|PAY|PEMB|DEL|COM|REJ|RJC)[A-Z0-9/_-]*\b",
                " ", clean, flags=re.I,
            )
        for field, pattern in aliases.get(entity, {}).items():
            m = re.search(pattern, clean, re.I)
            if not m:
                continue
            raw = m.group(1).strip() if m.lastindex else m.group(0).strip()
            if field in {"jumlah_penjualan", "harga", "pembayaran", "berat_satuan_kg"}:
                raw = raw.replace(".", "").replace(",", ".") if field == "berat_satuan_kg" else raw.replace(".", "").replace(",", "")
                try:
                    data[field] = float(raw) if "." in raw else int(raw)
                except ValueError:
                    data[field] = raw
            else:
                data[field] = raw
        if entity == "penjualan":
            agen_match = re.search(
                r"\b(?:agen|pelanggan|customer)\s*(?:menjadi|adalah|:)?\s*"
                r"(.+?)(?=\s+produk\b|\s+jumlah\b|\s+qty\b|\s+harga\b|"
                r"\s+jatuh\s+tempo\b|\s+pembayaran\b|\s+(?:ambil|kirim)\b|$)",
                clean, re.I,
            )
            if agen_match:
                data["agen"] = agen_match.group(1).strip()

        name_match = re.search(
            r"\bnama(?:\s+(?:customer|pelanggan|produk))?\s*(?:menjadi|adalah|:)?\s*"
            r"([a-z0-9 .&'/-]+?)(?=\s+(?:dengan|nomor|wa|whatsapp|status|alamat|"
            r"email|produk|jumlah|qty|harga|jatuh tempo|pembayaran|ambil|kirim)\b|$)",
            clean, re.I,
        )
        if name_match and entity in {"customer", "product"}:
            data["nama_customer" if entity == "customer" else "nama_product"] = name_match.group(1).strip()

        if entity == "penjualan":
            m = re.search(
                r"(?:produk)\s*(?:menjadi|adalah|:)?\s*(es\s+[^,.;]+?)"
                r"(?=\s+(?:jumlah|qty|harga|jatuh tempo|pembayaran|ambil|kirim)\b|$)",
                value, re.I,
            )
            if m:
                product = re.sub(r"\s+", " ", m.group(1)).strip()
                product_map = {
                    "es kristal kecil 20kg": "Es Kristal Kecil 20Kg",
                    "es kristal kecil 10kg": "Es Kristal Kecil 10Kg",
                    "es kristal tanggung 20kg": "Es Kristal Tanggung 20Kg",
                    "es kristal tanggung 10kg": "Es Kristal Tanggung 10Kg",
                    "es serut 20kg": "Es Serut 20Kg",
                }
                product_col = product_map.get(product.lower())
                if product_col and "jumlah_penjualan" in data:
                    data[product_col] = data.pop("jumlah_penjualan")
                elif product_col:
                    data[product_col] = 0
                data.pop("produk", None)
            agen_final = re.search(
                r"\b(?:agen|pelanggan|customer)\s+(?:menjadi|adalah|:)?\s*"
                r"([^,.;]+?)(?=\s+produk\b|\s+jumlah\b|\s+qty\b|\s+harga\b|"
                r"\s+jatuh\s+tempo\b|\s+pembayaran\b|\s+(?:ambil|kirim)\b|$)",
                value, re.I,
            )
            if agen_final:
                data["agen"] = agen_final.group(1).strip()
        return data

    # ==================================================================
    # ENTITY finder (tidak berubah)
    # ==================================================================
    def _find_entity(self, value: str) -> str | None:
        if re.search(r"\bpiutang\b", value):
            return "piutang"
        for canonical, aliases in self._ENTITIES.items():
            for alias in aliases:
                if re.search(rf"\b{re.escape(alias)}\b", value):
                    return canonical
        return None


__all__ = ["IntentParser", "ParsedIntent"]
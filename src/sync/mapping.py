# /home/nitesane98/Documents/Sistadim-ERP/src/sync/mapping.py
from __future__ import annotations

from dataclasses import dataclass

from src.config.database_schema import A_SCHEMA


_A_SHEET_TO_TABLE: dict[str, str] = {
    "dB_users": "users",
    "dB_role": "role",
    "dB_permission": "permission",
    "dB_role_permission": "role_permission",
    "dB_user_role": "user_role",
    "dB_user_scope": "user_scope",
    "dB_audit_log": "audit_log",
    "dB_request": "request",
    "dB_output": "output",
    "dB_chat_log": "chat_log",
    "dB_setting": "setting",
    "dB_reference": "reference",
    "dB_action_matrix": "action_matrix",
    "dB_api_action": "api_action",
    "dB_security_model": "security_model",
    "dB_import_mapping": "import_mapping",
    "dB_data_dictionary": "data_dictionary",
    "dB_intent_pattern": "intent_pattern",
    "dB_constraint": "constraint",
    "dB_source_registry": "source_registry",
}


# ------------------------------------------------------------------
# [FIX-SEED-ONLY-SOURCE-REGISTRY] Sheet yang authoritative-nya adalah
# KODE (bukan Spreadsheet A). Sheet fisik mungkin tidak ada — PULL
# dari Sheets harus di-skip agar tidak menimbulkan warning HTTP 400
# ("Unable to parse range"). PUSH juga di-skip (tabel ini derivatif
# dari konstanta runtime `SOURCE_REGISTRY`).
# ------------------------------------------------------------------
SEED_ONLY_SHEETS: frozenset[str] = frozenset({
    "dB_source_registry",
})


@dataclass(frozen=True)
class TableMapping:
    sheet: str
    source: str
    schema: str
    table: str
    logical_key: tuple[str, ...]
    read_only: bool


MAPPINGS: tuple[TableMapping, ...] = (
    TableMapping("dB_users", "A", "security", "users", ("user_id",), False),
    TableMapping("dB_role", "A", "security", "role", ("role_id",), True),
    TableMapping("dB_permission", "A", "security", "permission", ("permission_id",), True),
    TableMapping("dB_role_permission", "A", "security", "role_permission",
                 ("role_permission_id",), True),
    TableMapping("dB_user_role", "A", "security", "user_role", ("user_role_id",), False),
    TableMapping("dB_user_scope", "A", "security", "user_scope", ("scope_id",), True),
    TableMapping("dB_audit_log", "A", "security", "audit_log", ("audit_id",), False),
    TableMapping("dB_request", "A", "security", "request", ("request_id",), False),
    TableMapping("dB_output", "A", "security", "output", ("output_id",), False),
    TableMapping("dB_chat_log", "A", "security", "chat_log", ("chat_log_id",), False),
    TableMapping("dB_setting", "A", "security", "setting", ("setting_id",), True),
    TableMapping("dB_reference", "A", "security", "reference", ("reference_id",), True),
    TableMapping("dB_action_matrix", "A", "security", "action_matrix",
                 ("role_id", "module", "action", "permission_id"), True),
    TableMapping("dB_api_action", "A", "security", "api_action",
                 ("module", "action"), True),
    TableMapping("dB_security_model", "A", "security", "security_model",
                 ("component",), True),
    TableMapping("dB_import_mapping", "A", "security", "import_mapping",
                 ("source_sheet", "source_field", "final_table", "final_field"), True),
    TableMapping("dB_data_dictionary", "A", "security", "data_dictionary",
                 ("table", "field"), True),
    TableMapping("dB_constraint", "A", "security", "constraint",
                 ("constraint_id",), True),
    TableMapping("dB_source_registry", "A", "security", "source_registry",
                 ("source_code",), True),
    TableMapping("dB_intent_pattern", "A", "security", "intent_pattern",
                 ("phrase", "intent"), True),
)

BY_SHEET: dict[str, TableMapping] = {m.sheet: m for m in MAPPINGS}
BY_TABLE: dict[tuple[str, str], TableMapping] = {
    (m.schema, m.table): m for m in MAPPINGS
}

#      TableMapping, MAPPINGS, BY_SHEET, BY_TABLE, B_SOURCE) ...

B_SOURCE: str = "B"


STAGING_MASTER: dict[str, dict] = {
    "schema": "transaksi",
    "table": "staging_master",
    "logical_key": (
        "tanggal", "nama_agen", "nama_customer",
        "kristal", "serut", "harga", "jumlah",
    ),
    "read_only": False,
    "replace_on_pull": True,
    "columns": (
        "tanggal", "nama_agen", "nama_customer",
        "kristal", "serut", "harga", "jumlah",
        "total_invoice", "jatuh_tempo", "pembayaran",
        "status_invoice", "piutang_berjalan", "pengiriman",
        "komisi", "debit", "kredit", "saldo", "catatan",
    ),
}

B_SOURCE_TABLES: frozenset[str] = frozenset({
    STAGING_MASTER["table"],
    "termin", "agen", "customer", "batch",
})


# ============================================================
# [FIX-INTEGRASI-4] B_TARGETS sebelumnya kosong (`{}`), sehingga
# scripts/db/audit_spreadsheet_vs_pg.py::audit_b tidak dapat
# mengiterasi apa pun. Sekarang diisi 5 entitas fisik schema
# transaksi.* sesuai scripts/db/003_transaksi_tables.sql:
#   staging_master, termin, agen, customer, batch.
#
# Kolom diselaraskan dengan COLUMNS yang dibangun di bawah.
# Semua read_only=True karena 5 entitas ini direbuild dari staging_master
# via DeriveWorker, bukan ditulis langsung oleh sync engine.
# ============================================================
B_TARGETS: dict[str, dict] = {
    "staging_master": {
        "schema": "transaksi",
        "table": "staging_master",
        "logical_key": ("master_id",),
        "read_only": True,
        "replace_on_pull": True,
        "columns": STAGING_MASTER["columns"],
    },
    "termin": {
        "schema": "transaksi",
        "table": "termin",
        "logical_key": ("termin_id",),
        "read_only": True,
        "replace_on_pull": True,
        "columns": (
            "termin_id", "kode", "hari", "deskripsi",
            "create_by", "create_at", "update_by", "update_at",
        ),
    },
    "agen": {
        "schema": "transaksi",
        "table": "agen",
        "logical_key": ("agen_id",),
        "read_only": True,
        "replace_on_pull": True,
        "columns": (
            "agen_id", "nama_agen", "termin_hari", "termin_label",
            "duedate",
            "status", "create_by", "create_at", "update_by", "update_at",
        ),
    },
    "customer": {
        "schema": "transaksi",
        "table": "customer",
        "logical_key": ("customer_id",),
        "read_only": True,
        "replace_on_pull": True,
        "columns": (
            "customer_id", "nama_customer", "alamat", "no_telpon",
            "status", "create_by", "create_at", "update_by", "update_at",
        ),
    },
    "batch": {
        "schema": "transaksi",
        "table": "batch",
        "logical_key": ("batch_id",),
        "read_only": True,
        "replace_on_pull": True,
        "columns": (
            "batch_id", "nama_agen", "nama_customer", "termin_hari",
            "tanggal_mulai", "tanggal_selesai", "keterangan",
            "seq", "total",
            "create_by", "create_at", "update_by", "update_at",
        ),
    },
}



C_SOURCE: str = "C"

C_TARGETS: dict[str, dict] = {
    "produksi": {
        "schema": "operasional", "table": "produksi",
        "logical_key": ("tanggal", "shift", "nama_produk"),
        "read_only": True, "replace_on_pull": True,
        "columns": (
            "tanggal", "shift", "nama_produk", "satuan", "stok_awal",
            "m1", "m2", "m3", "jumlah", "pengambilan_mobil",
            "stok_akhir", "catatan", "_source_sheet",
        ),
    },
    "cctv": {
        "schema": "operasional", "table": "cctv",
        "logical_key": ("mobil", "supir_kenek", "nama_produk"),
        "read_only": True, "replace_on_pull": True,
        "columns": (
            "mobil", "supir_kenek", "nama_produk", "qty_pengiriman",
            "qty_cctv", "selisih", "status", "validated_by",
            "validated_at", "catatan", "_source_sheet",
        ),
    },
    "pengiriman": {
        "schema": "operasional", "table": "pengiriman",
        "logical_key": ("tanggal", "shift", "mobil", "supir_kenek",
                        "nama_produk"),
        "read_only": True, "replace_on_pull": True,
        "columns": (
            "tanggal", "shift", "mobil", "supir_kenek", "nama_produk",
            "qty", "selisih", "catatan", "_source_sheet",
        ),
    },
    "riject": {
        "schema": "operasional", "table": "riject",
        "logical_key": ("tanggal", "shift", "mobil", "keterangan",
                        "nama_produk"),
        "read_only": True, "replace_on_pull": True,
        "columns": (
            "tanggal", "shift", "mobil", "supir_kenek", "keterangan",
            "rit", "jam", "nama_produk", "jumlah", "catatan",
            "_source_sheet",
        ),
    },
}

SHEET_TO_TABLE: dict[str, tuple[str, str, tuple[str, ...], str, bool]] = {
    m.sheet: (m.schema, m.table, m.logical_key, m.source, m.read_only)
    for m in MAPPINGS
}

COLUMNS: dict[tuple[str, str], tuple[str, ...]] = {}

for _sheet, _cols in A_SCHEMA.items():
    _table = _A_SHEET_TO_TABLE.get(_sheet)
    if _table:
        COLUMNS[("security", _table)] = tuple(_cols)

COLUMNS[("transaksi", STAGING_MASTER["table"])] = STAGING_MASTER["columns"]

COLUMNS[("transaksi", "termin")] = (
    "termin_id", "kode", "hari", "deskripsi",
    "create_by", "create_at", "update_by", "update_at",
)
COLUMNS[("transaksi", "agen")] = (
    "agen_id", "nama_agen", "termin_hari", "termin_label",
    "duedate",
    "status", "create_by", "create_at", "update_by", "update_at",
)
COLUMNS[("transaksi", "customer")] = (
    "customer_id", "nama_customer", "alamat", "no_telpon",
    "status", "create_by", "create_at", "update_by", "update_at",
)
COLUMNS[("transaksi", "batch")] = (
    "batch_id", "nama_agen", "nama_customer", "termin_hari",
    "tanggal_mulai", "tanggal_selesai", "keterangan",
    "seq", "total",
    "create_by", "create_at", "update_by", "update_at",
)

for _tbl, _info in B_TARGETS.items():
    COLUMNS[(_info["schema"], _info["table"])] = _info["columns"]

for _tbl, _info in C_TARGETS.items():
    COLUMNS[(_info["schema"], _info["table"])] = _info["columns"]

_PG_RESERVED: frozenset[str] = frozenset({
    "table", "constraint", "order", "group", "user", "select",
    "from", "where", "join", "union", "all", "and", "or", "not",
    "null", "true", "false", "default", "references", "primary",
    "foreign", "check", "unique", "index", "view", "grant",
})


def columns_for(schema: str, table: str) -> list[str]:
    return list(COLUMNS.get((schema, table), ()))


def quoted_columns(schema: str, table: str) -> frozenset[str]:
    out: set[str] = set()
    for col in columns_for(schema, table):
        if not col.isidentifier() or col.lower() in _PG_RESERVED:
            out.add(col)
    return frozenset(out)


def table_info(sheet: str) -> tuple[str, str, tuple[str, ...], str, bool]:
    if sheet not in SHEET_TO_TABLE:
        raise KeyError(f"Sheet '{sheet}' tidak terdaftar (source A).")
    return SHEET_TO_TABLE[sheet]


def mapping_for_sheet(sheet: str) -> TableMapping:
    try:
        return BY_SHEET[sheet]
    except KeyError as exc:
        raise KeyError(f"Sheet '{sheet}' tidak terdaftar sebagai mapping A.") from exc


def mapping_for_table(schema: str, table: str) -> TableMapping:
    try:
        return BY_TABLE[(schema, table)]
    except KeyError as exc:
        raise KeyError(f"Tabel {schema}.{table} tidak terdaftar.") from exc


def is_seed_only(sheet: str) -> bool:
    """True bila sheet authoritative-nya adalah KODE, bukan Spreadsheet A."""
    return str(sheet or "").strip() in SEED_ONLY_SHEETS


__all__ = [
    "TableMapping", "MAPPINGS", "BY_SHEET", "BY_TABLE",
    "SEED_ONLY_SHEETS", "is_seed_only",
    "B_SOURCE", "STAGING_MASTER", "B_TARGETS", "B_SOURCE_TABLES",
    "C_SOURCE", "C_TARGETS",
    "SHEET_TO_TABLE", "COLUMNS",
    "columns_for", "quoted_columns", "table_info",
    "mapping_for_sheet", "mapping_for_table",
]
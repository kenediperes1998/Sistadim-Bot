# /home/nitesane98/Documents/Sistadim-ERP/src/config/constants.py

"""
Konstanta global untuk ChatBot-MPA.

Berisi:
- SUPPORTED_COMMANDS: daftar perintah yang dikenali secara langsung.
- REPORT_COMMAND_TYPES: pemetaan perintah laporan ke tipe report.
- WORKSHEETS: pemetaan entity/nama logical ke nama worksheet di Google Sheets.
"""

# ============================================================
# PERINTAH YANG DIDUKUNG
# ============================================================

SUPPORTED_COMMANDS = (
    "laporan penjualan",
    "laporan pengiriman",
    "laporan produksi",
    "laporan piutang",
    "laporan pembayaran",
    "list belum pembayaran",
    "invoice jatuh tempo",
    "invoice report",
)

# ============================================================
# PEMETAAN PERINTAH LAPORAN → TIPE
# ============================================================

REPORT_COMMAND_TYPES = {
    "laporan penjualan": "penjualan",
    "laporan pengiriman": "delivery",
    "laporan produksi": "production",
    "laporan piutang": "receivable",
    "laporan pembayaran": "pembayaran",
    "list belum pembayaran": "unpaid",
    "invoice jatuh tempo": "due_today",
    "invoice report": "invoice",
}

# ============================================================
# PEMETAAN WORKSHEET GOOGLE SHEETS
# ============================================================
# Key = logical name (digunakan di kode)
# Value = nama worksheet aktual di Google Sheets

WORKSHEETS = {
    "users": "dB_users",
    "role": "dB_role",
    "permission": "dB_permission",
    "role_permission": "dB_role_permission",
    "user_role": "dB_user_role",
    "user_scope": "dB_user_scope",
    "request": "dB_request",
    "output": "dB_output",
    "chat_log": "dB_chat_log",
    "audit_log": "dB_audit_log",
    "setting": "dB_setting",
    "reference": "dB_reference",
    "action_matrix": "dB_action_matrix",
    "api_action": "dB_api_action",
    "intent_pattern": "dB_intent_pattern",

    "customer": None,
    "product": None,
    "penjualan": None,
    "invoice": None,
    "payment": None,
    "pembayaran": None,
    "receivable": None,
    "penerimaan": None,
    "commission": None,
    "komisi": None,
    "delivery": None,
    "pengiriman": None,
    "reject": None,
    "riject": None,

    "production": None,
    "produksi": None,
}

# Source spreadsheet IDs are kept separately from physical worksheet names.
# They identify the existing files only; no worksheet is created or renamed.
SPREADSHEET_SOURCES = {
    "A": "1N3l-XqBpOHlVXCJncG__Cu62lWuXZKmjQYATVhgSPFM",
    "B": "1-NAb-eKU5xp09uq9gnb15MW2G0Ve8dP0McXpvthnQdI",
    "C": "1KI9ujzOgfILLQcg_fnJB5b0xAl6tLweuenxJd7d2X6s",
}


# ============================================================
# KONSTANTA TAMBAHAN
# ============================================================

DEFAULT_SESSION_TTL = 3600
DEFAULT_HTTP_TIMEOUT = 30

DEFAULT_REGISTRATION_ROLES = [
    {"role_id": "ROLE001", "role_name": "OWNER", "full_access": "1"},
    {"role_id": "ROLE002", "role_name": "ADMIN CCTV"},
    {"role_id": "ROLE003", "role_name": "ADMIN Finance"},
    {"role_id": "ROLE004", "role_name": "ADMIN Operasional"},
    {"role_id": "ROLE005", "role_name": "Developer (IT)", "full_access": "1"},
    {"role_id": "ROLE006", "role_name": "Ketua Produksi"},
    {"role_id": "ROLE007", "role_name": "Driver"},
    {"role_id": "ROLE008", "role_name": "Supervisor Produksi"},
    {"role_id": "ROLE009", "role_name": "Accounting"},
    {"role_id": "ROLE010", "role_name": "Finance"},
]


# ============================================================
# VALIDASI (opsional)
# ============================================================

def validate_worksheets():
    required_keys = {
        "users", "role", "permission", "role_permission",
        "user_role", "user_scope", "customer", "product",
        "penjualan", "invoice", "payment", "receivable", "penerimaan",
        "commission", "delivery", "reject", "production",
        "request", "output", "chat_log", "audit_log",
        "setting", "reference", "action_matrix", "api_action",
        "intent_pattern",
    }
    missing = required_keys - set(WORKSHEETS.keys())
    if missing:
        raise KeyError(f"Missing worksheet keys: {missing}")
    return True

# (Opsional) Jalankan validasi saat modul di-load
# validate_worksheets()
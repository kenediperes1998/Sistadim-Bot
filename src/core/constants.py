# /home/nitesane98/Documents/Sistadim-ERP/src/core/constants.py

from __future__ import annotations

APP_NAME = "ChatBot-MPA"

# Physical worksheet names are centralized here.
WORKSHEETS = {
    "pengguna": "dB_users", "peran": "dB_role", "hak_akses": "dB_permission",
    "role_permission": "dB_role_permission", "user_role": "dB_user_role",
    "lingkup_akses": "dB_user_scope", "permintaan": "dB_request",
    "keluaran": "dB_output", "chat_log": "dB_chat_log", "audit": "dB_audit_log",
    "referensi": "dB_reference", "pengaturan": "dB_setting",
    "action_matrix": "dB_action_matrix", "api_action": "dB_api_action",
    "intent_pattern": "dB_intent_pattern", "security_model": "dB_security_model",
    "import_mapping": "dB_import_mapping", "data_dictionary": "dB_data_dictionary",
    "constraint": "dB_constraint",
    "source_registry": "dB_source_registry",
}

# B/C are physical ledgers/operational sheets, not dB_* worksheets.
PHYSICAL_SOURCES = {
    "invoice": ("B", "BInvoiceLedgerAdapter"),
    "pembayaran": ("B", "BPaymentLedgerAdapter"),
    "komisi": ("B", "BCommissionLedgerAdapter"),
    "penjualan": ("B", "BSalesLedgerAdapter"),
    "pengiriman": ("C", "CDeliveryAdapter"),
    "produksi": ("C", "CProductionAdapter"),
    "stok": ("C", "CStockReconciliationAdapter"),
    "pemuatan": ("C", "CLoadingAdapter"),
    "retur": ("C", "CReturnAdapter"),
}


ID_COLUMNS = {
    "pengguna": "user_id",
    "peran": "role_id",
    "hak_akses": "permission_id",
    "lingkup_akses": "scope_id",
    "permintaan": "request_id",
    "keluaran": "output_id",
    "audit": "audit_id",
    "pelanggan": "customer_id",
    "produk": "product_id",
    "penjualan": "sales_id",
    "invoice": "invoice_id",
    "pembayaran": "payment_id",
    "alokasi_pembayaran": "payment_allocation_id",
    "komisi": "commission_id",
    "pembayaran_komisi": "commission_payment_id",
    "pesanan_pembelian": "po_id",
    "pesanan_konsumen": "consumer_order_id",
    "produksi": "production_id",
    "stok": "stock_id",
    "mutasi_stok": "inventory_movement_id",
    "pemuatan": "loading_id",
    "pengiriman": "delivery_id",
    "cctv": "cctv_validation_id",
    "retur": "return_id",
    "penolakan": "reject_id",
    "susut": "waste_id",
    "penyesuaian_stok": "stock_adjustment_id",
}

STATUSES = {
    "produksi": {"DRAFT","SUBMITTED","APPROVED","POSTED","CANCELLED"},
    "pengiriman": {"DRAFT","LOADING","LOADED","CCTV_PENDING","VALIDATED","DELIVERED","RETURNED","CLOSED","CANCELLED"},
    "cctv": {"PENDING","MATCH","MISMATCH","APPROVED","REJECTED"},
    "retur": {"DRAFT","RECEIVED","INSPECTED","APPROVED","POSTED","CLOSED","CANCELLED"},
    "invoice": {"DRAFT","HOLD","READY","ISSUED","PARTIALLY_PAID","PAID","OVERDUE","VOID"},
    "pembayaran": {"DRAFT","SUBMITTED","VERIFIED","CANCELLED"},
    "komisi": {"DRAFT","CALCULATED","APPROVED","PAID","CANCELLED"},
    "permintaan": {"RECEIVED","PROCESSING","SUCCESS","FAILED","REJECTED"},
}


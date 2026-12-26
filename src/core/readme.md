================================================================
TUJUAN
================================================================

Direktori `src/core` menyediakan komponen inti (core primitives)
yang dipakai lintas lapisan aplikasi SISTADIM.

Modul di dalamnya berisi:
  - Konstanta domain & status workflow (core/constants.py).
  - Manajemen context percakapan step-by-step (core/context.py).
  - Klasifikasi error gateway/transport (core/error_classification.py).
  - Hirarki exception aplikasi (core/exceptions.py).
  - Utilitas nomor telepon WhatsApp (core/phone.py).

Seluruh modul di direktori ini bersifat generik, tanpa dependensi
ke database atau gateway. Dapat diimpor dari mana saja tanpa efek
samping.

================================================================
STRUKTUR DIREKTORI
================================================================

src/core/
├── __init__.py
├── constants.py
├── context.py
├── error_classification.py
├── exceptions.py
└── phone.py

================================================================
DETAIL FILE
================================================================

----------------------------------------------------------------
FILE: src/core/__init__.py
----------------------------------------------------------------
FUNGSI:
  - Penanda paket `src.core`.
  - Mengekspor simbol publik dari `error_classification`:
      ErrorClass, PERMANENT_APP_CODES,
      classify_http_status, classify_transport_error,
      classify_gateway_error, is_transient, is_permanent.

CATATAN:
  - Modul lain di `src/core` diimpor langsung sesuai kebutuhan
    (mis. `from src.core.phone import normalize_whatsapp_phone`).

----------------------------------------------------------------
FILE: src/core/constants.py
----------------------------------------------------------------
FUNGSI:
  - Konstanta domain ERP: nama aplikasi, worksheet fisik,
    pemetaan entity → sumber, kolom ID, dan status workflow
    per domain.

KONSTANTA:
  - APP_NAME = "SISTADIM"

  - WORKSHEETS
      Mapping nama logical (Bahasa Indonesia) → nama worksheet
      fisik Spreadsheet A:
        pengguna → dB_users
        peran → dB_role
        hak_akses → dB_permission
        role_permission → dB_role_permission
        user_role → dB_user_role
        lingkup_akses → dB_user_scope
        permintaan → dB_request
        keluaran → dB_output
        chat_log → dB_chat_log
        audit → dB_audit_log
        referensi → dB_reference
        pengaturan → dB_setting
        action_matrix → dB_action_matrix
        api_action → dB_api_action
        intent_pattern → dB_intent_pattern
        security_model → dB_security_model
        import_mapping → dB_import_mapping
        data_dictionary → dB_data_dictionary
        constraint → dB_constraint
        source_registry → dB_source_registry

  - PHYSICAL_SOURCES
      Mapping entity B/C → (source_code, adapter_class):
        invoice → (B, BInvoiceLedgerAdapter)
        pembayaran → (B, BPaymentLedgerAdapter)
        komisi → (B, BCommissionLedgerAdapter)
        penjualan → (B, BSalesLedgerAdapter)
        pengiriman → (C, CDeliveryAdapter)
        produksi → (C, CProductionAdapter)
        stok → (C, CStockReconciliationAdapter)
        pemuatan → (C, CLoadingAdapter)
        retur → (C, CReturnAdapter)

  - ID_COLUMNS
      Mapping nama logical → nama kolom ID kanonik:
        pengguna → user_id
        peran → role_id
        hak_akses → permission_id
        lingkup_akses → scope_id
        permintaan → request_id
        keluaran → output_id
        audit → audit_id
        pelanggan → customer_id
        produk → product_id
        penjualan → sales_id
        invoice → invoice_id
        pembayaran → payment_id
        alokasi_pembayaran → payment_allocation_id
        komisi → commission_id
        pembayaran_komisi → commission_payment_id
        pesanan_pembelian → po_id
        pesanan_konsumen → consumer_order_id
        produksi → production_id
        stok → stock_id
        mutasi_stok → inventory_movement_id
        pemuatan → loading_id
        pengiriman → delivery_id
        cctv → cctv_validation_id
        retur → return_id
        penolakan → reject_id
        susut → waste_id
        penyesuaian_stok → stock_adjustment_id

  - STATUSES
      Mapping domain → set status workflow yang valid:
        produksi    → {DRAFT, SUBMITTED, APPROVED, POSTED, CANCELLED}
        pengiriman  → {DRAFT, LOADING, LOADED, CCTV_PENDING,
                       VALIDATED, DELIVERED, RETURNED, CLOSED,
                       CANCELLED}
        cctv        → {PENDING, MATCH, MISMATCH, APPROVED,
                       REJECTED}
        retur       → {DRAFT, RECEIVED, INSPECTED, APPROVED,
                       POSTED, CLOSED, CANCELLED}
        invoice     → {DRAFT, HOLD, READY, ISSUED,
                       PARTIALLY_PAID, PAID, OVERDUE, VOID}
        pembayaran  → {DRAFT, SUBMITTED, VERIFIED, CANCELLED}
        komisi      → {DRAFT, CALCULATED, APPROVED, PAID,
                       CANCELLED}
        permintaan  → {RECEIVED, PROCESSING, SUCCESS, FAILED,
                       REJECTED}

CATATAN:
  - Digunakan oleh service dan validator untuk validasi status.
  - Selaras dengan `src/config/constants.py`, tetapi fokus pada
    konstanta domain inti.

----------------------------------------------------------------
FILE: src/core/context.py
----------------------------------------------------------------
FUNGSI:
  - Manajemen context percakapan per user untuk proses step-by-step
    (input produksi, penjualan, pengiriman, validasi CCTV, dll.).

KELAS:
  - ContextManager
      Constructor:
        ContextManager(expiry_minutes=30)

      Method:
        - set(user_id, data) -> None
            Menyimpan context untuk user; otomatis menambahkan
            `_expires_at` = now + expiry_minutes.
        - get(user_id) -> dict | None
            Mengembalikan context jika belum kedaluwarsa;
            menghapus context yang sudah expired.
        - clear(user_id) -> None
            Menghapus context user.
        - is_active(user_id) -> bool

CATATAN:
  - Context disimpan in-memory; hilang saat proses restart.
  - Dipakai oleh `WhatsAppCommandHandler` untuk state machine
    input operasional.
  - Default expiry 30 menit.

----------------------------------------------------------------
FILE: src/core/error_classification.py
----------------------------------------------------------------
FUNGSI:
  - Klasifikasi error gateway dan transport untuk keputusan
    retry/fallback.

ENUM:
  - ErrorClass
      TRANSIENT   → layak retry/fallback.
      PERMANENT   → tidak layak retry/fallback.
      UNKNOWN     → tidak dapat ditentukan.

KONSTANTA:
  - PERMANENT_APP_CODES
      Frozenset kode error aplikasi yang bersifat PERMANEN:
        RECORD_NOT_FOUND, FORBIDDEN, VALIDATION_ERROR,
        CONFIRMATION_REQUIRED, UNSUPPORTED_OPERATION,
        INVALID_SOURCE, MISSING_WORKSHEET, WORKSHEET_NOT_FOUND,
        CONTROL_SHEET_BLOCKED, WRITE_CONTRACT_UNAVAILABLE,
        TX_SOURCE_NOT_ALLOWED, TX_EMPTY_ENTRIES,
        TX_MISSING_WORKSHEET, TX_JOURNAL_NOT_FOUND,
        MISSING_ID_COLUMN, ID_COLUMN_NOT_FOUND, UNKNOWN_FIELD,
        FORMULA_FIELD_BLOCKED, EMPTY_HEADER, INVALID_ROW_NUMBER,
        DELETE_BLOCKED, DELETE_DISABLED, GATEWAY_UNAUTHORIZED,
        MISSING_SPREADSHEET_PROPERTY, SPREADSHEET_OPEN_FAILED,
        NO_RESPONSE.

FUNGSI:
  - classify_http_status(status: int) -> ErrorClass
      2xx → UNKNOWN (success)
      4xx → PERMANENT
      5xx → TRANSIENT
      Selainnya → UNKNOWN

  - classify_transport_error(exc: Exception) -> ErrorClass
      Mencari keyword transient pada pesan error:
        timeout, timed out, connection, connect, refused,
        reset, unreachable, dns, temporary, try again,
        rate limit, quota, busy, service unavailable.
      Jika ada → TRANSIENT; else → UNKNOWN.

  - classify_gateway_error(error, http_status=None,
                           app_code=None) -> ErrorClass
      Prioritas:
        1. app_code ∈ PERMANENT_APP_CODES → PERMANENT.
        2. http_status → classify_http_status.
        3. Exception/str → classify_transport_error.

  - is_transient(error, http_status=None, app_code=None) -> bool
  - is_permanent(error, http_status=None, app_code=None) -> bool

CATATAN:
  - Single source of truth untuk klasifikasi error gateway.
  - Digunakan oleh fallback queue di `src/whatsapp/request_log.py`.

----------------------------------------------------------------
FILE: src/core/exceptions.py
----------------------------------------------------------------
FUNGSI:
  - Hirarki exception aplikasi SISTADIM.

KELAS:
  - ChatBotMPAError(Exception)         → base error.
  - ValidationError(ChatBotMPAError)   → validasi gagal.
  - AuthorizationError(ChatBotMPAError) → otorisasi gagal.
  - BusinessRuleError(ChatBotMPAError) → aturan bisnis gagal.
  - GatewayError(ChatBotMPAError)      → gateway/downstream gagal.
  - NotFoundError(ChatBotMPAError)     → entity tidak ditemukan.

CATATAN:
  - Exception ini digunakan lintas layanan agar konsisten.
  - Exception action-specific ada di `src.actions.errors`.

----------------------------------------------------------------
FILE: src/core/phone.py
----------------------------------------------------------------
FUNGSI:
  - Utilitas nomor telepon WhatsApp.

FUNGSI:
  - is_lid(value) -> bool
      True jika nilai berakhir dengan "@lid" (privacy ID WhatsApp).

  - normalize_whatsapp_phone(value) -> str
      Kanonikalisasi nomor WhatsApp:
        * Hapus suffix @c.us / @s.whatsapp.net.
        * Konversi nilai numerik Sheets "+62...xx.0" → "+62...xx".
        * Buang karakter non-digit.
        * Awalan "0" → ganti "62".
        * Awalan "8" → ganti "62"+"8".
      Return "" jika bukan nomor valid atau @lid.

  - resolve_identity_phone(*, phone_number=None, sender=None,
                           provider_sender=None) -> str
      Resolve nomor telepon kanonik dari field webhook:
        * Iterasi field dalam prioritas urutan.
        * Lewati @lid dan JID grup (@g.us).
        * Normalisasi via normalize_whatsapp_phone.
        * Return "" jika tidak ada yang valid.

KONSTANTA INTERNAL:
  - Regex untuk @c.us / @s.whatsapp.net.

CATATAN:
  - Fungsi ini KRITIS untuk auto-login WhatsApp: nomor WhatsApp
    adalah identitas terverifikasi (bukan password).
  - JID grup dan @lid sengaja diabaikan agar identitas tidak
    ditebak.

================================================================
CATATAN UMUM
================================================================

1. `src/core` berisi primitives lintas lapisan, tanpa dependensi
   ke database/gateway.
2. `exceptions.py` adalah hirarki exception umum; action-specific
   ada di `src.actions.errors`.
3. `error_classification.py` adalah single source of truth untuk
   keputusan retry/fallback gateway.
4. `phone.py` menangani identitas nomor WhatsApp, termasuk
   resolve @lid dan normalisasi format Indonesia.
5. `context.py` menyediakan state machine in-memory untuk input
   operasional step-by-step.
6. `constants.py` menyimpan konstanta domain (worksheet, ID,
   status workflow, mapping B/C).

================================================================
SELESAI
================================================================
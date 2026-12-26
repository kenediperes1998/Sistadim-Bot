================================================================
TUJUAN
================================================================

Direktori `src/repositories` menyediakan lapisan repository untuk
mengakses data ERP SISTADIM. Repository bertanggung jawab atas:

  - Akses baca/tulis ke worksheet (Spreadsheet A) dan tabel
    PostgreSQL (schema security/transaksi/operasional).
  - Query sederhana, pencarian berdasarkan ID/kode/nama.
  - Fasade CRUD generik untuk entity master.
  - Kompatibilitas untuk pemanggil lama (nama English ↔ Indonesia).

Repository TIDAK menangani:
  - Autentikasi / otorisasi.
  - Business rule / workflow.
  - Audit log.
  - Formatting output.

Semua tanggung jawab itu ada di layer service.

================================================================
STRUKTUR DIREKTORI
================================================================

src/repositories/
├── __init__.py
├── audit_log_repository.py
├── audit_repository.py
├── base_repository.py
├── category_repository.py
├── chat_log_repository.py
├── customer_repository.py
├── factory.py
├── invoice_repository.py
├── komisi_repository.py
├── output_repository.py
├── pembayaran_repository.py
├── pendapatan_repository.py
├── pengiriman_repository.py
├── penjualan_repository.py
├── permission_repository.py
├── postgresql_crud.py
├── produk_repository.py
├── produksi_repository.py
├── reject_repository.py
├── request_repository.py
├── role_permission_repository.py
├── role_repository.py
├── sales_repository.py
├── spreadsheet_b_agent_repository.py
├── unit_repository.py
├── user_repository.py
├── user_role_repository.py
└── user_scope_repository.py

================================================================
DETAIL FILE
================================================================

----------------------------------------------------------------
FILE: src/repositories/__init__.py
----------------------------------------------------------------
FUNGSI:
  - Penanda paket `src.repositories`.
  - Mengekspor fasade dan alias canonical untuk seluruh entity ERP
    (Point A.4–A.9).

EKSPOR:
  - PostgreSQLCrud, PgCrudRepository, PostgresqlCrudRepository
  - PaymentRepository / PembayaranRepository
  - ReceivableRepository / PendapatanRepository
  - DeliveryRepository / PengirimanRepository
  - ProductionRepository / ProduksiRepository
  - ProductRepository / ProdukRepository

----------------------------------------------------------------
FILE: src/repositories/base_repository.py
----------------------------------------------------------------
FUNGSI:
  - Protokol `RepositoryProtocol` sebagai kontrak minimal
    repository.

KELAS:
  - RepositoryProtocol (Protocol)
      Method:
        - all() -> list[dict]
        - get_by_id(record_id) -> dict
        - create(data) -> dict
        - update(record_id, data) -> dict
        - delete(record_id) -> Any

CATATAN:
  - Hanya kontrak; tidak ada implementasi.

----------------------------------------------------------------
FILE: src/repositories/factory.py
----------------------------------------------------------------
FUNGSI:
  - Factory untuk membuat repository berdasarkan nama domain.

FUNGSI:
  - repo(domain) -> SheetsRepository
      - Memetakan `domain` (mis. "audit") ke worksheet fisik
        melalui `WORKSHEETS` dan `ID_COLUMNS`.
      - Raise KeyError jika domain tidak dikenal.

CATATAN:
  - Digunakan oleh service yang butuh akses cepat ke worksheet
    A.

----------------------------------------------------------------
FILE: src/repositories/postgresql_crud.py
----------------------------------------------------------------
FUNGSI:
  - Fasade CRUD generik PostgreSQL-native untuk seluruh entity
    ERP yang terdaftar.
  - Sejalan dengan point A.2 (write langsung ke PostgreSQL) dan
    A.9 (nama file canonical).

KELAS:
  - PostgreSQLCrud
      Konstanta internal:
        - _ENTITY_REGISTRY: entity → (schema, tabel, kolom_id)
        - _ENTITY_ALIASES: alias English ↔ Indonesia
        - _SYNC_COLS: kolom bantu sync yang disembunyikan

      Constructor:
        PostgreSQLCrud(engine=None)

      Method publik:
        - read_all(entity, *, filters=None, limit=None)
            → list[dict]
        - read_one(entity, record_id) → dict | None
        - create(entity, data) → dict
        - update(entity, record_id, data) → dict | None
        - delete(entity, record_id) → int

      Method/atribut static:
        - entities() → list[str]
        - aliases() → dict[str, str]
        - table_of(entity) → (schema, tabel, kolom_id)

ALIAS:
  - PgCrudRepository = PostgreSQLCrud
  - PostgresqlCrudRepository = PostgreSQLCrud

CATATAN:
  - Whitelist entity mencakup:
      security.* (user, role, permission, role_permission,
        user_role, user_scope, request, output, chat_log,
        audit_log, setting, reference, intent_pattern)
      transaksi.* (penjualan, piutang, invoice, pembayaran,
        pendapatan, komisi)
      operasional.* (produksi, cctv, pengiriman, riject)
  - Tabel composite-PK (action_matrix, api_action, dst.) tidak
    didaftarkan; gunakan PostgresGateway untuk kasus tsb.
  - Tidak ada tabel fisik "produk" di PostgreSQL; produk
    adalah data derivasi.

----------------------------------------------------------------
FILE: src/repositories/user_repository.py
----------------------------------------------------------------
FUNGSI:
  - Domain repository untuk worksheet dB_users.

KELAS:
  - UserRepository
      Konstanta:
        - WORKSHEET_NAME = "dB_users"
        - ID_COLUMN = "user_id"
        - USERNAME_COLUMN = "username"
        - WHATSAPP_COLUMN = "nomor_whatsapp"
        - ROLE_COLUMN = "role_id"
        - STATUS_COLUMN = "status"

      Constructor:
        UserRepository(repository=None, query=None)

      Method:
        - headers() -> list[str]
        - all() -> list[dict]
        - get_by_id(user_id) -> dict
        - get_by_username(username) -> dict | None
        - get_by_whatsapp(nomor_whatsapp) -> dict | None
            Normalisasi nomor + exact match + fallback scan.
        - get_by_role(role_id) -> list[dict]
        - get_by_status(status="AKTIF") -> list[dict]
        - exists_by_username(username) -> bool
        - exists_by_whatsapp(nomor_whatsapp) -> bool
        - create(data) -> dict
        - update(user_id, data) -> dict
        - delete(user_id) -> None

----------------------------------------------------------------
FILE: src/repositories/role_repository.py
----------------------------------------------------------------
FUNGSI:
  - Domain repository untuk worksheet dB_role.

KELAS:
  - RoleRepository
      Konstanta:
        - WORKSHEET_NAME = "dB_role"
        - ID_COLUMN = "role_id"
        - CODE_COLUMN = "role_code"
        - NAME_COLUMN = "role_name"
        - STATUS_COLUMN = "status"

      Constructor:
        RoleRepository(repository=None, query=None)

      Method:
        - headers(), all()
        - get_by_id(role_id) -> dict
        - get_by_code(role_code) -> dict | None
        - get_by_name(role_name) -> dict | None
        - get_by_status(status="AKTIF") -> list[dict]
        - active() -> list[dict]
        - inactive() -> list[dict]
        - exists_by_code(role_code) -> bool
        - exists_by_name(role_name) -> bool
        - create(data) -> dict
        - update(role_id, data) -> dict
        - delete(role_id) -> None

----------------------------------------------------------------
FILE: src/repositories/permission_repository.py
----------------------------------------------------------------
FUNGSI:
  - Domain repository untuk worksheet dB_permission.

KELAS:
  - PermissionRepository
      Konstanta:
        - WORKSHEET_NAME = "dB_permission"
        - ID_COLUMN = "permission_id"
        - MODULE_COLUMN = "module"
        - ACTION_COLUMN = "action"
        - CODE_COLUMN = "permission_code"
        - STATUS_COLUMN = "status"

      Constructor:
        PermissionRepository(repository=None, query=None)

      Method:
        - headers(), all()
        - get_by_id(permission_id) -> dict
        - get_by_code(permission_code) -> dict | None
        - get_by_module(module) -> list[dict]
        - get_by_action(action) -> list[dict]
        - get_by_status(status="AKTIF") -> list[dict]
        - active() -> list[dict]
        - inactive() -> list[dict]
        - exists_by_code(permission_code) -> bool
        - create(data) -> dict
        - update(permission_id, data) -> dict
        - delete(permission_id) -> None

----------------------------------------------------------------
FILE: src/repositories/role_permission_repository.py
----------------------------------------------------------------
FUNGSI:
  - Domain repository untuk worksheet dB_role_permission.

KELAS:
  - RolePermissionRepository
      Konstanta:
        - WORKSHEET_NAME = "dB_role_permission"
        - ID_COLUMN = "role_permission_id"
        - ROLE_COLUMN = "role_id"
        - PERMISSION_COLUMN = "permission_id"
        - STATUS_COLUMN = "status"

      Constructor:
        RolePermissionRepository(repository=None, query=None)

      Method:
        - headers(), all()
        - get_by_id(role_permission_id) -> dict
        - get_by_role(role_id) -> list[dict]
        - get_by_permission(permission_id) -> list[dict]
        - get_by_role_permission(role_id, permission_id) -> list[dict]
        - get_by_status(status="AKTIF") -> list[dict]
        - active(), inactive()
        - exists_role_permission(role_id, permission_id) -> bool
        - create(data) -> dict
            Menambahkan invalidasi cache RBAC.
        - update(role_permission_id, data) -> dict
            Menambahkan invalidasi cache RBAC.
        - delete(role_permission_id) -> None
            Menambahkan invalidasi cache RBAC.

FUNGSI INTERNAL:
  - _invalidate_rbac_cache()
      Membersihkan cache Redis "auth" dan Authorization.

----------------------------------------------------------------
FILE: src/repositories/user_role_repository.py
----------------------------------------------------------------
FUNGSI:
  - Domain repository untuk worksheet dB_user_role.

KELAS:
  - UserRoleRepository
      Konstanta:
        - WORKSHEET_NAME = "dB_user_role"
        - ID_COLUMN = "user_role_id"
        - USER_COLUMN = "user_id"
        - ROLE_COLUMN = "role_id"
        - PRIMARY_COLUMN = "is_primary"
        - STATUS_COLUMN = "status"

      Constructor:
        UserRoleRepository(repository=None, query=None)

      Method:
        - headers(), all()
        - get_by_id(user_role_id) -> dict
        - get_by_user(user_id) -> list[dict]
        - get_by_role(role_id) -> list[dict]
        - get_by_user_role(user_id, role_id) -> list[dict]
        - get_by_status(status="AKTIF") -> list[dict]
        - get_primary_by_user(user_id) -> dict | None
        - exists_user_role(user_id, role_id) -> bool
        - create(data) -> dict
        - update(user_role_id, data) -> dict
        - delete(user_role_id) -> None

----------------------------------------------------------------
FILE: src/repositories/user_scope_repository.py
----------------------------------------------------------------
FUNGSI:
  - Domain repository untuk worksheet dB_user_scope.

KELAS:
  - UserScopeRepository
      Konstanta:
        - WORKSHEET_NAME = "dB_user_scope"
        - ID_COLUMN = "scope_id"
        - USER_COLUMN = "user_id"
        - TYPE_COLUMN = "scope_type"
        - KEY_COLUMN = "scope_key"
        - VALUE_COLUMN = "scope_value"
        - STATUS_COLUMN = "status"

      Constructor:
        UserScopeRepository(repository=None, query=None)

      Method:
        - headers(), all()
        - get_by_id(scope_id) -> dict
        - get_by_user(user_id) -> list[dict]
        - get_by_scope_type(scope_type) -> list[dict]
        - get_by_scope_key(scope_key) -> list[dict]
        - get_by_user_scope(user_id, scope_key, scope_value)
            -> list[dict]
        - get_by_status(status="AKTIF") -> list[dict]
        - active(), inactive()
        - exists_user_scope(user_id, scope_key, scope_value) -> bool
        - create(data) -> dict
        - update(scope_id, data) -> dict
        - delete(scope_id) -> None

----------------------------------------------------------------
FILE: src/repositories/customer_repository.py
----------------------------------------------------------------
FUNGSI:
  - Repository customer pada Spreadsheet B.
  - Spreadsheet B menyimpan customer sebagai agen: tiap sheet
    = satu agen. Daftar customer = hasil LIST_SHEETS B.

KELAS:
  - CustomerRepository
      Konstanta:
        - WORKSHEET_NAME = "dB_customer" (legacy)
        - ID_COLUMN = "customer_id"
        - CODE_COLUMN = "kode_pelanggan"
        - NAME_COLUMN = "nama_customer"
        - WHATSAPP_COLUMN = "nomor_whatsapp"
        - STATUS_COLUMN = "status"

      Constructor:
        CustomerRepository(repository=None, query=None, client=None)

      Method:
        - _agent_sheets() -> list[str]
        - _shape(name) -> dict
        - headers()
        - all() → list _shape dari LIST_SHEETS B (cache 900s).
        - get_by_id(customer_id) -> dict
        - get_by_code(value) -> dict | None
        - get_by_name(value) -> dict | None
            Exact match dulu, fallback substring.
        - get_by_whatsapp(value) -> dict | None
        - get_by_status(status="AKTIF") -> list[dict]
        - active() → alias all()
        - inactive() → NONAKTIF
        - exists_by_code(value) -> bool
        - exists_by_whatsapp(value) -> bool
        - create(data) -> dict
        - update(customer_id, data) -> dict
        - delete(customer_id) -> dict (soft: NONAKTIF)

CATATAN:
  - Cache domain "customers" dengan TTL 900s.

----------------------------------------------------------------
FILE: src/repositories/produk_repository.py
----------------------------------------------------------------
FUNGSI:
  - Repository produk — derived entity (tidak ada tabel fisik).
  - Nama kelas: ProductRepository, alias ProdukRepository.
  - READ aktif (in-memory dari katalog runtime).
  - CREATE/UPDATE/DELETE raise ValueError.

KELAS:
  - BCProductCatalogSource
      Sumber katalog produk runtime dari Spreadsheet B/C.
      L1 in-memory cache 900s + L2 Redis cache.
      Method: refresh(), labels(), _collect().

  - ProductRepository
      Konstanta:
        - WORKSHEET_NAME = None
        - TABLE_NAME = None
        - ID_COLUMN = "product_id"
        - NAME_COLUMN = "nama_product"
        - UNIT_COLUMN = "satuan"
        - STATUS_COLUMN = "status"
        - TYPE_COLUMN = "type_product"
        - KNOWN_PRODUCTS
        - PRODUCT_ALIASES
        - NON_SALEABLE
        - HEADERS

      Constructor:
        ProductRepository(client=None, catalog_source=None)

      Method:
        - headers()
        - all() → gabungan KNOWN_PRODUCTS + label distinct B/C.
        - active(), inactive()
        - get_by_id(product_id)
        - get_by_name(value)
        - get_by_unit(value)
        - get_by_status(status="AKTIF")
        - get_by_type(value)
        - exists_by_id(value) -> bool
        - create(data) → raise ValueError
        - update(product_id, data) → raise ValueError
        - delete(product_id) → raise ValueError
        - find(filters) → filter in-memory

ALIAS:
  - ProdukRepository = ProductRepository

CATATAN:
  - Cache domain "products" TTL 900s.
  - Tidak ada worksheet/tabel fisik `produk`.

----------------------------------------------------------------
FILE: src/repositories/penjualan_repository.py
----------------------------------------------------------------
FUNGSI:
  - Repository penjualan berbasis tabel PostgreSQL
    `transaksi.penjualan` (SQLAlchemy pg_engine).

KELAS:
  - PenjualanRepository
      Konstanta:
        - SCHEMA = "transaksi"
        - TABLE = "penjualan"
        - ID_COLUMN = "_row_id"
        - DATE_COLUMN = "tanggal"
        - CUSTOMER_COLUMN = "agen"
        - KEY_COLUMNS = ("tanggal", "agen", "sub_agen")
        - PRODUCT_COLUMNS = ("kristal", "serut")
        - WRITABLE_COLUMNS
        - SYNC_COLUMNS
        - READABLE_COLUMNS
        - WORKSHEET_NAME = None

      Constructor:
        PenjualanRepository(connection=None, worksheet_name=None)
          - `connection` legacy, tidak dipakai.

      Method:
        - headers() -> list[str]
        - select_worksheet(worksheet_name) → filter agen default.
        - all() -> list[dict]
        - get_by_id(record_id) -> dict
        - get_by_date(date) -> list[dict]
        - get_by_customer(agen) -> list[dict]
        - get_by_product(product_column) -> list[dict]
        - create(data) -> dict
        - update(record_id, data) -> dict
        - delete(record_id) -> int

ALIAS:
  - SalesRepository = PenjualanRepository

CATATAN:
  - Validasi kolom via ALLOWED_COLUMNS.

----------------------------------------------------------------
FILE: src/repositories/invoice_repository.py
----------------------------------------------------------------
FUNGSI:
  - Fasade kompatibilitas untuk invoice dari ledger PostgreSQL
    (schema transaksi.*).
  - Tidak ada worksheet dB_invoice pada arsitektur final.

KELAS:
  - InvoiceRepository
      Konstanta:
        - WORKSHEET_NAME = None
        - ID_COLUMN = "invoice_id"
        - DATE_COLUMN = "tanggal_invoice"
        - DUE_DATE_COLUMN = "tanggal_jatuh_tempo"

      Constructor:
        InvoiceRepository(repository=None, query=None, adapter=None)

      Method:
        - sheets() -> list[str]
        - all() → semua batch lintas sheet.
        - headers() -> list[str]
        - get_by_date(date)
        - get_by_due_date(due_date)
        - get_by_id(invoice_id) → raise ValueError
        - insert(data) → raise ValueError
        - update_by_id(invoice_id, data) → raise ValueError
        - delete_by_id(invoice_id) → raise ValueError

----------------------------------------------------------------
FILE: src/repositories/komisi_repository.py
----------------------------------------------------------------
FUNGSI:
  - Fasade kompatibilitas untuk komisi dari ledger PostgreSQL
    (schema transaksi.*).

KELAS:
  - CommissionRepository
      Konstanta:
        - WORKSHEET_NAME = None
        - ID_COLUMN = "commission_id"
        - TRANSACTION_COLUMN = "transaction_id"

      Constructor:
        CommissionRepository(repository=None, query=None, adapter=None)

      Method:
        - sheets(), all(), headers()
        - get_by_id(value) → raise ValueError
        - get_by_transaction(value) → []
        - create(data) → raise ValueError
        - update(value, data) → raise ValueError
        - delete(value) → raise ValueError

----------------------------------------------------------------
FILE: src/repositories/pembayaran_repository.py
----------------------------------------------------------------
FUNGSI:
  - Fasade kompatibilitas untuk pembayaran dari ledger PostgreSQL.

KELAS:
  - PaymentRepository
      Konstanta:
        - WORKSHEET_NAME = None
        - ID_COLUMN = "id_pembayaran"
        - DATE_COLUMN = "tanggal"
        - RECEIPT_COLUMN = "id_penerimaan"

      Constructor:
        PaymentRepository(repository=None, query=None, adapter=None)

      Method:
        - sheets(), all(), headers()
        - get_by_date(date)
        - get_by_receipt(receipt)
        - get_by_id(value) → raise ValueError
        - insert(data) → raise ValueError
        - update_by_id(value, data) → raise ValueError
        - delete_by_id(value) → raise ValueError

ALIAS:
  - PembayaranRepository = PaymentRepository

----------------------------------------------------------------
FILE: src/repositories/pendapatan_repository.py
----------------------------------------------------------------
FUNGSI:
  - Fasade kompatibilitas untuk piutang dari ledger B.

KELAS:
  - ReceivableRepository
      Konstanta:
        - WORKSHEET_NAME = None
        - ID_COLUMN = "receivable_id"
        - DATE_COLUMN = "tanggal"

      Constructor:
        ReceivableRepository(repository=None, service=None)

      Method:
        - sheets() → list_sheets() invoice.
        - all() → summary per sheet.
        - headers() -> list[str]
        - get_by_id(value) → raise ValueError

ALIAS:
  - PendapatanRepository = ReceivableRepository

----------------------------------------------------------------
FILE: src/repositories/pengiriman_repository.py
----------------------------------------------------------------
FUNGSI:
  - Fasade kompatibilitas untuk delivery dari PostgreSQL
    (schema operasional.*).

KELAS:
  - DeliveryRepository
      Konstanta:
        - WORKSHEET_NAME = None
        - ID_COLUMN = "delivery_id"
        - DATE_COLUMN = "tanggal_pengiriman"

      Constructor:
        DeliveryRepository(repository=None, query=None,
                           admin_cctv_repository=None, adapter=None)

      Method:
        - sheets() -> list[str]
        - _date_sheets(date) -> list[str]
        - all() → list of {sheet, ...data}
        - headers() -> []
        - get_by_date(date)
        - get_details(delivery_id) → raise ValueError
        - get_by_id(delivery_id)
        - insert(data) → raise ValueError
        - update_detail(...) → raise ValueError

ALIAS:
  - PengirimanRepository = DeliveryRepository

----------------------------------------------------------------
FILE: src/repositories/produksi_repository.py
----------------------------------------------------------------
FUNGSI:
  - Fasade kompatibilitas untuk produksi di PostgreSQL
    (schema operasional.*).

KELAS:
  - ProductionRepository
      Konstanta:
        - WORKSHEET_NAME = None
        - ID_COLUMN = "production_id"
        - DATE_COLUMN = "tanggal_produksi"

      Constructor:
        ProductionRepository(repository=None, query=None,
                             worksheet_name=None, adapter=None)

      Method:
        - select_shift(day, shift) -> str
        - headers() -> list[str]
        - all() -> list[dict]
        - get_by_id(production_id) → raise ValueError
        - get_by_date(date_value) → raise ValueError
        - create(data) → raise ValueError
        - update(production_id, data) → raise ValueError
        - delete(production_id) → raise ValueError

ALIAS:
  - ProduksiRepository = ProductionRepository

----------------------------------------------------------------
FILE: src/repositories/reject_repository.py
----------------------------------------------------------------
FUNGSI:
  - Fasade kompatibilitas untuk reject di PostgreSQL
    (schema operasional.*).

KELAS:
  - RejectRepository
      Konstanta:
        - WORKSHEET_NAME = None
        - ID_COLUMN = "reject_id"

      Constructor:
        RejectRepository(repository=None, query=None, adapter=None)

      Method:
        - all() → sheets
        - headers() -> []
        - get_by_id(reject_id) → raise ValueError
        - get_by_production(production_id) → []
        - get_by_product(product_id) → []
        - create(data) → raise ValueError
        - update(reject_id, data) → raise ValueError
        - delete(reject_id) → raise ValueError

----------------------------------------------------------------
FILE: src/repositories/audit_repository.py
----------------------------------------------------------------
FUNGSI:
  - Repository sesuai schema aktual dB_audit_log pada Spreadsheet A.

KELAS:
  - AuditRepository
      Konstanta:
        - WORKSHEET_NAME = "dB_audit_log"
        - ID_COLUMN = "audit_id"

      Constructor:
        AuditRepository(repository=None, query=None)

      Method:
        - headers(), all()
        - get_by_id(audit_id) -> dict
        - get_by_user_id(user_id) -> list[dict]
        - get_by_module(module) → filter entity_type
        - get_by_action(action) -> list[dict]
        - get_by_record(entity_type, entity_id) -> list[dict]
        - create(data) -> dict

----------------------------------------------------------------
FILE: src/repositories/audit_log_repository.py
----------------------------------------------------------------
FUNGSI:
  - Domain repository untuk worksheet dB_audit_log (versi lebih
    lengkap dari audit_repository.py).

KELAS:
  - AuditLogRepository
      Konstanta:
        - WORKSHEET_NAME = "dB_audit_log"
        - ID_COLUMN = "audit_id"
        - REQUEST_ID_COLUMN = "request_id"
        - USER_ID_COLUMN = "user_id"
        - ENTITY_TYPE_COLUMN = "entity_type"
        - ENTITY_ID_COLUMN = "entity_id"
        - ACTION_COLUMN = "action"

      Constructor:
        AuditLogRepository(repository=None, query=None)

      Method:
        - headers(), all()
        - get_by_id(audit_id) -> dict
        - get_by_request(request_id) -> list[dict]
        - get_by_user(user_id) -> list[dict]
        - get_by_entity_type(entity_type) -> list[dict]
        - get_by_entity_id(entity_id) -> list[dict]
        - get_by_action(action) -> list[dict]
        - exists_by_id(audit_id) -> bool
        - create(data) -> dict

----------------------------------------------------------------
FILE: src/repositories/chat_log_repository.py
----------------------------------------------------------------
FUNGSI:
  - Repository untuk worksheet dB_chat_log.

KELAS:
  - ChatLogRepository
      Konstanta:
        - WORKSHEET_NAME = "dB_chat_log"
        - ID_COLUMN = "chat_log_id"

      Constructor:
        ChatLogRepository(repository=None)

      Method:
        - headers(), all()
        - get_by_id(id) -> dict
        - create(data) -> dict

----------------------------------------------------------------
FILE: src/repositories/output_repository.py
----------------------------------------------------------------
FUNGSI:
  - Repository untuk worksheet dB_output.

KELAS:
  - OutputRepository
      Konstanta:
        - WORKSHEET_NAME = "dB_output"
        - ID_COLUMN = "output_id"

      Constructor:
        OutputRepository(repository=None)

      Method:
        - headers(), all()
        - get_by_id(id) -> dict
        - create(data) -> dict
        - update(id, data) -> dict
        - delete(id) -> None

----------------------------------------------------------------
FILE: src/repositories/request_repository.py
----------------------------------------------------------------
FUNGSI:
  - Domain repository untuk worksheet dB_request.

KELAS:
  - RequestRepository
      Konstanta:
        - WORKSHEET_NAME = "dB_request"
        - ID_COLUMN = "request_id"
        - USER_ID_COLUMN = "user_id"
        - WHATSAPP_COLUMN = "nomor_whatsapp"
        - TYPE_COLUMN = "request_type"
        - MODULE_COLUMN = "module"
        - ACTION_COLUMN = "action"
        - STATUS_COLUMN = "status"

      Constructor:
        RequestRepository(repository=None, query=None)

      Method:
        - headers(), all()
        - get_by_id(request_id) -> dict
        - get_by_user(user_id) -> list[dict]
        - get_by_whatsapp(nomor_whatsapp) -> list[dict]
        - get_by_status(status) -> list[dict]
        - get_by_module(module) -> list[dict]
        - get_by_action(action) -> list[dict]
        - exists_by_id(request_id) -> bool
        - create(data) -> dict
        - update(request_id, data) -> dict
        - delete(request_id) -> None

----------------------------------------------------------------
FILE: src/repositories/category_repository.py
----------------------------------------------------------------
FUNGSI:
  - Repository untuk worksheet category.
  - Worksheet ditentukan oleh env `CHATBOT_CATEGORY_WORKSHEET`.

KELAS:
  - CategoryRepository
      Konstanta:
        - WORKSHEET_NAME = env
        - ID_COLUMN = "category_id"
        - NAME_COLUMN = "nama_category"
        - STATUS_COLUMN = "status"

      Method:
        - headers()
        - all() (cached, domain "categories", TTL 3600)
        - get_by_id(id) (cached)
        - get_by_name(name) (cached)
        - by_status(status) (cached)
        - create(data) → invalidate cache
        - update(id, data) → invalidate cache
        - delete(id) → invalidate cache

----------------------------------------------------------------
FILE: src/repositories/unit_repository.py
----------------------------------------------------------------
FUNGSI:
  - Repository untuk worksheet unit.
  - Worksheet ditentukan oleh env `CHATBOT_UNIT_WORKSHEET`.

KELAS:
  - UnitRepository
      Konstanta:
        - WORKSHEET_NAME = env
        - ID_COLUMN = "unit_id"
        - NAME_COLUMN = "nama_satuan"
        - STATUS_COLUMN = "status"

      Method:
        - headers()
        - all() (cached, domain "units", TTL 3600)
        - get_by_id(id) (cached)
        - get_by_name(name) (cached)
        - by_status(status) (cached)
        - create(data) → invalidate cache
        - update(id, data) → invalidate cache
        - delete(id) → invalidate cache

----------------------------------------------------------------
FILE: src/repositories/spreadsheet_b_agent_repository.py
----------------------------------------------------------------
FUNGSI:
  - Repository Spreadsheet B berbasis sheet=agen dan row=record
    identity.
  - Tidak membuat worksheet baru dan tidak mengubah nama sheet.

KELAS:
  - SpreadsheetBAgentRepository
      Konstanta:
        - SOURCE = "B"
        - DATA_HEADERS
        - FIELD_ALIASES

      Constructor:
        SpreadsheetBAgentRepository(client=None, discovery=None)

      Method:
        - list_agents() -> list[str]
        - validate_agent(sheet_name) -> str
        - record_id(sheet_name, row_number) -> str
        - split_record_id(record_id) -> (sheet, row_number)
        - headers(sheet_name) -> list[str]
        - all(sheet_name, *, sub_agent=None) -> list[dict]
        - get(record_id) -> dict
        - create(sheet_name, data) -> Any
            Memetakan field kanonik → header Spreadsheet B.
        - update(record_id, data) -> Any
            raise DatabaseValidationError (belum didukung).
        - delete(record_id) -> Any
            raise DatabaseValidationError (tidak diizinkan).

================================================================
CATATAN UMUM
================================================================

1. Repository A memakai `GoogleSheetsRepository` +
   `DatabaseQuery` untuk mengakses worksheet fisik Spreadsheet A.
2. Repository B/C berbasis PostgreSQL atau adaptor ledger
   (derivasi).
3. Repository untuk entity derivasi (invoice, komisi, pembayaran,
   penerimaan, pengiriman, produksi, produk) umumnya:
      - READ aktif,
      - WRITE raise ValueError karena tidak ada tabel fisik.
4. Cache Redis digunakan untuk kategori, unit, customer, dan
   produk (domain "categories", "units", "customers",
   "products").
5. Invalidasi cache RBAC dilakukan di
   `RolePermissionRepository` dan service canonical
   (`src.services.role_service`, `src.services.permission_service`).
6. Nama kelas dan alias mempertahankan istilah English ↔
   Indonesia (Point A.4–A.9):
      payment ↔ pembayaran
      receivable ↔ pendapatan
      delivery ↔ pengiriman
      production ↔ produksi
      product ↔ produk
7. Repository tidak menyimpan state, tidak punya business rule,
   dan tidak menulis audit log. Audit ditangani di service.

================================================================
SELESAI
================================================================
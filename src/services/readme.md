================================================================
TUJUAN
================================================================

Direktori `src/services` menyediakan seluruh business service untuk
aplikasi SISTADIM. Setiap service bertanggung jawab atas:

  - Business rule domain (user, role, cctv, komisi, produksi, invoice, penjualan, pengiriman, dll).
  - Orkestrasi repository / adapter / gateway.
  - Validasi input dan konsistensi data.
  - Mutasi audit (fail-closed) untuk operasi create ataupun CRUD
  - Integrasi gate antar-domain.

Service TIDAK menangani:
  - HTTP routing (ada di `api/routes`).
  - Formatting output WhatsApp (ada di `src/reports` / `src/ui`).
  - Penyimpanan langsung (ada di `src/repositories` / adaptor).

================================================================
STRUKTUR DIREKTORI
================================================================

src/services/
├── __init__.py
├── audit_service.py
├── authorization_service.py
├── category_service.py
├── cctv_service.py
├── customer_service.py
├── invoice_service.py
├── komisi_service.py
├── laporan_service.py
├── mutation_audit.py
├── pembayaran_service.py
├── pendapatan_service.py
├── pengiriman_service.py
├── penjualan_service.py
├── permission_service.py
├── produk_service.py
├── produksi_service.py
├── reject_service.py
├── request_service.py
├── role_service.py
├── stock_service.py
├── unit_service.py
├── user_service.py
└── validation.py

================================================================
DETAIL FILE
================================================================

----------------------------------------------------------------
FILE: src/services/__init__.py
----------------------------------------------------------------
FUNGSI:
  - Penanda paket `src.services`.
  - Tidak mengekspor simbol; setiap service diimpor langsung.

----------------------------------------------------------------
FILE: src/services/validation.py
----------------------------------------------------------------
FUNGSI:
  - Utility parsing & validasi kanonik yang dipakai lintas
    service dan sync transform.

KONSTANTA:
  - _FORMULA_ERROR_RE, _CURRENCY_RE, _PLAIN_NUMERIC_RE
  - _DATE_FORMATS

FUNGSI:
  - is_formula_error(value) -> bool
  - to_num(v) -> float
      Parsing angka Indonesia/English/mata uang/negatif.
      Raise ValueError untuk malformed / formula error.
  - has_numeric_value(value) -> bool
  - parse_date(v) -> datetime | None
  - format_date(v) -> str
  - is_date(v) -> bool
  - require_fields(data, fields, label) -> None
  - non_negative(value, field) -> None
  - validate_status(domain, status) -> None
  - validate_quantity(value, field="quantity") -> None
  - calculate_overdue(due_date, outstanding, today=None) -> int

CATATAN:
  - Single source of truth untuk parsing & format tanggal/nilai.

----------------------------------------------------------------
FILE: src/services/mutation_audit.py
----------------------------------------------------------------
FUNGSI:
  - Helper mutasi + audit yang fail-closed.

KELAS:
  - MutationAuditError(RuntimeError)

FUNGSI:
  - run_mutation_with_audit(
      mutation: Callable,
      *,
      user_id, entity_type, entity_id, action,
      before_data=None, reason=None, request_id=None,
    ) -> Any
      Alur:
        1. Jalankan `mutation()`.
        2. Susun payload audit (after_data dari result).
        3. Panggil `AuditService.record(...)`.
        4. Jika audit gagal → raise MutationAuditError.

CATATAN:
  - Digunakan oleh semua route mutasi (users, invoice,
    payment, commission, dll.).
  - Google Sheets tidak menyediakan transaksi lintas sheet;
    rollback lintas sheet tetap memerlukan recovery manual.

----------------------------------------------------------------
FILE: src/services/audit_service.py
----------------------------------------------------------------
FUNGSI:
  - Service pencatatan audit trail ke worksheet `audit`
    (dB_audit_log).

KELAS:
  - AuditService
      Constructor:
        AuditService()

      Method:
        - record(*, request_id, user_id, entity_type, entity_id,
                 action, before_data=None, after_data=None,
                 reason=None) -> dict
            Menyusun payload audit dan memanggil repository.
            [FIX C-02] before_data/after_data diserialisasi ke
            JSON string (kolom TEXT).
        - list(limit=100) -> list[dict]
        - get(audit_id) -> dict | None
        - by_user(user_id, limit=50) -> list[dict]

CONVENIENCE (referensi; ada di src/audit/audit_service.py):
  - record_login_success / failure / logout /
    permission_denied.

----------------------------------------------------------------
FILE: src/services/authorization_service.py
----------------------------------------------------------------
FUNGSI:
  - Fasade kompatibilitas untuk authorization.
  - Keputusan tetap dari `src.auth.authorization.Authorization`
    canonical.

KELAS:
  - AuthorizationService
      Method (classmethod):
        - allowed(user_id, permission, scope=None) -> bool
        - require(user_id, permission, scope=None) -> None

----------------------------------------------------------------
FILE: src/services/category_service.py
----------------------------------------------------------------
FUNGSI:
  - Service CRUD untuk kategori.

KELAS:
  - CategoryService
      Constructor:
        CategoryService(repository=None)
      Method:
        - list_categories()
        - list_active_categories()
        - list_inactive_categories()
        - get_category(id)
        - get_category_by_name(name)
        - create_category(data)     → invalidate cache
        - update_category(id, data) → invalidate cache
        - delete_category(id)       → invalidate cache

----------------------------------------------------------------
FILE: src/services/unit_service.py
----------------------------------------------------------------
FUNGSI:
  - Service CRUD untuk satuan.

KELAS:
  - UnitService
      Constructor:
        UnitService(repository=None)
      Method:
        - list_units()
        - list_active_units()
        - list_inactive_units()
        - get_unit(id)
        - get_unit_by_name(name)
        - create_unit(data)     → invalidate cache
        - update_unit(id, data) → invalidate cache
        - delete_unit(id)       → invalidate cache

----------------------------------------------------------------
FILE: src/services/customer_service.py
----------------------------------------------------------------
FUNGSI:
  - Business service untuk pengelolaan customer/agen.

KELAS:
  - CustomerService
      Constructor:
        CustomerService(customer_repository=None)

      Method:
        - list_customers()
        - list_active_customers()
        - list_inactive_customers()
        - get_customer(customer_id)
        - get_customer_by_code(customer_code)
        - has_customer_code(customer_code) -> bool
        - create_customer(data)              → invalidate cache
        - update_customer(customer_id, data) → invalidate cache
        - delete_customer(customer_id)       → invalidate cache

      Fungsi internal:
        - _validate_customer_data(data, require_id, require_all)

----------------------------------------------------------------
FILE: src/services/produk_service.py
----------------------------------------------------------------
FUNGSI:
  - Product service + business rules katalog produk.

KONSTANTA:
  - PRODUK_MAP          : mapping label → kode (KT/KK/SERUT 20KG).
  - PRODUKSI_NAME_MAP   : mapping label produksi → kode kanonik.
  - PRODUCT_ALIASES     : mapping alias → nama kanonik.
  - NON_SALEABLE        : set label non-saleable.
  - KNOWN_PRODUCTS      : tuple nama produk kanonik.

FUNGSI MODUL:
  - canonical_produk_code(label, block="pengiriman") -> str
  - canonical_saleable_name(label) -> str | None
  - aggregate_cctv_kristal_kecil(q20, q10) -> float

KELAS:
  - ProductService
      Constructor:
        ProductService(repository=None)

      Method READ:
        - list_products()
        - list_active_products()
        - list_inactive_products()
        - get_product(product_id)
        - get_product_by_name(nama_product)
        - list_products_by_unit(satuan)
        - list_products_by_type(type_product)

      Method WRITE (raise ValueError; derived entity):
        - create_product(data)
        - update_product(product_id, data)
        - delete_product(product_id)

      Kompatibilitas:
        - list(), get(), create()

ALIAS:
  - ProdukService = ProductService

----------------------------------------------------------------
FILE: src/services/penjualan_service.py
----------------------------------------------------------------
FUNGSI:
  - Business logic domain penjualan → tabel transaksi.penjualan.

KELAS:
  - PenjualanService
      Constructor:
        PenjualanService(repository=None,
                         validator=PenjualanValidator,
                         worksheet_name=None)

      Method:
        - list()
        - get(transaction_id)
        - by_date(date)
        - by_customer(customer_id)
        - by_product(product_id)
        - create(data)
            Validasi: data dict, worksheet_name/agen, agen,
            jumlah.
        - update(transaction_id, data)
        - delete(transaction_id)

----------------------------------------------------------------
FILE: src/services/invoice_service.py
----------------------------------------------------------------
FUNGSI:
  - Invoice Gate + business rules siklus & penerbitan invoice.

KONSTANTA:
  - DEFAULT_CYCLE = 30
  - MIN_CYCLE = 3
  - MAX_CYCLE = 90
  - _INVOICE_TEXT = "TERBITKAN INVOICE"

FUNGSI MODUL:
  - detect_cycle_from_h(rows, col_catatan_jt, col_tanggal,
                        col_invoice_trigger, ...) -> (cycle, source, detail)
      Deteksi cycle dari kolom H (gap tanggal atau mode).
  - has_invoice_text(g_value) -> bool
  - cycle_hit(counter, cycle) -> bool
  - is_real_invoice(...) -> (bool, piutang_per_invoice, source)

KELAS:
  - InvoiceService
      Constructor:
        InvoiceService(adapter=None)

      Method utama:
        - list_sheets() -> list[str]
        - list_invoices(sheet_name=None, sub_agent=None)
        - list_invoices_with_meta(sheet_name=None, sub_agent=None)
        - get_invoice(sheet_name, batch_index, sub_agent=None)
        - evaluate_gate(**kwargs) -> dict
            Memeriksa 10 kondisi (source_valid, status_validated,
            customer_valid, vehicle_valid, rit_valid,
            delivery_validated, has_unresolved_mismatch,
            cctv_available, cctv_match, required_approval).
        - enforce_gate(**kwargs) -> dict
            Raise BusinessRuleError("Invoice HOLD: <reason>") jika
            gate tidak READY.
            Cek dual control: actor != inputter.
        - process_gate = enforce_gate
        - post_invoice(sheet_name, batch_index, *,
                       sub_agent, due_date, due_note) -> dict
            Menulis kolom manual JATUH TEMPO dan
            CATATAN JATUH TEMPO pada end_row batch.

      Method business logic:
        - business_rows(sheet_name, sub_agent=None, today=None)
            Mengembalikan baris invoice yang sudah diproses
            logika bisnis (status, catatan, jatuh tempo, dll.).

----------------------------------------------------------------
FILE: src/services/pembayaran_service.py
----------------------------------------------------------------
FUNGSI:
  - Service pembayaran: menulis ke kolom PEMBAYARAN Spreadsheet B.

KELAS:
  - PaymentService
      Constructor:
        PaymentService(adapter=None)

      Method:
        - list_payments(sheet_name=None) -> list[dict]
        - total(sheet_name) -> float
        - get_payment(record_id) -> dict
        - record_payment(record_id, amount) -> dict
            Menulis kolom PEMBAYARAN = current + amount.

ALIAS:
  - PembayaranService = PaymentService

----------------------------------------------------------------
FILE: src/services/pendapatan_service.py
----------------------------------------------------------------
FUNGSI:
  - Receivable service + business rules piutang.

FUNGSI MODUL:
  - compute_running_receivable(prev, jumlah, pembayaran) -> float
  - apply_payment(sisa, akumulasi, pembayaran) -> (sisa, akumulasi)
  - get_status(sisa_piutang, piutang_berjalan, catatan, jt_date,
               today=None) -> str
      Status: Batal / Lunas / Jatuh Tempo / Belum Lunas.
  - is_unpaid_sheet(running_receivable, invoice_marker) -> bool

KELAS:
  - ReceivableService
      Constructor:
        ReceivableService(invoice_adapter=None,
                          payment_adapter=None)
      Method:
        - list_sheets() -> list[str]
        - summary(sheet_name, sub_agent=None) -> dict
            Fields: sheet, sub_agent, invoice_count,
            invoice_total, payment_total, piutang_berjalan,
            outstanding, last_transaction_date, due_date,
            invoice_marker.

ALIAS:
  - PendapatanService = ReceivableService

----------------------------------------------------------------
FILE: src/services/piutang_service.py
----------------------------------------------------------------
FUNGSI:
  - Domain service piutang (terpisah dari pendapatan).
  - Menggunakan ledger B sebagai sumber tunggal.

KELAS:
  - PiutangService
      Constructor:
        PiutangService(adapter=None)
      Method:
        - list_sheets() -> list[str]
        - summary_per_sub_agent(sheet_name) -> list[dict]
            Fields: tanggal, agen, sub_agen, kristal, serut,
            harga, jumlah, pembayaran, piutang_berjalan.
            Diurutkan berdasarkan nama sub_agen (A→Z).

----------------------------------------------------------------
FILE: src/services/komisi_service.py
----------------------------------------------------------------
FUNGSI:
  - Commission service + business rules komisi.

KONSTANTA:
  - BASE = Decimal("750")
  - AMBIL_THRESHOLD = Decimal("10500")
  - KIRIM_THRESHOLD = Decimal("12000")

FUNGSI MODUL:
  - calculate_rate(mode, price) -> Decimal
  - calculate_nominal(mode, price, crystal, shaved) -> Decimal
  - calculate_balance(previous, debit, paid) -> Decimal
  - fallback_debit(explicit_nominal, rate, price, crystal,
                   shaved, mode) -> Decimal
  - resolve_kredit(explicit_kredit, running_receivable,
                   balance) -> Decimal

KELAS:
  - CommissionService
      Constructor:
        CommissionService(adapter=None)

      Method:
        - calculate_rate(mode, price) -> float
        - calculate_nominal(mode, price, crystal, shaved) -> float
        - calculate(sheet_name, sub_agent=None) -> list[dict]
        - get_commission(record_id) -> dict
        - pay_commission(record_id, amount) -> dict
            Cek saldo; raise ValueError jika amount > saldo.
            Menulis kolom "Komisi Cair".
        - _available_balance(sheet, row_number) -> Decimal

----------------------------------------------------------------
FILE: src/services/pengiriman_service.py
----------------------------------------------------------------
FUNGSI:
  - Delivery service + business rules delivery.

FUNGSI MODUL:
  - norm_text(value) -> str
  - build_supir_lookup(rows) -> dict
  - lookup_supir(supir_lookup, mobil) -> str

KELAS:
  - DeliveryService
      Konstanta:
        - REQUIRED_FIELDS = (tanggal, shift, kendaraan, driver,
                             rit, customer, produk, jumlah)

      Constructor:
        DeliveryService(adapter=None)
          - Menginstansiasi CCTVValidationService.

      Method:
        - get_delivery(date, shift)
        - validate_create(data) -> dict
            Raise BusinessRuleError jika field wajib kurang
            atau jumlah <= 0.
        - parse_delivery_id(delivery_id) -> dict
            Parse "SHEET:NO_MOBIL".
        - locate_delivery(delivery_id) -> dict
        - validate_cctv(delivery_id, cctv_payload) -> dict

ALIAS:
  - PengirimanService = DeliveryService

----------------------------------------------------------------
FILE: src/services/produksi_service.py
----------------------------------------------------------------
FUNGSI:
  - Production service + business rules produksi.

FUNGSI MODUL:
  - aggregate_m2(m2, m2_10) -> float | None
  - compute_jumlah(m1, m2, m3) -> float | None
  - pick_stok_akhir(sa_20, sa_10) -> Any
  - is_empty_produksi_row(...) -> bool

KELAS:
  - ProductionService
      Konstanta:
        - STATUS_FLOW = {
            DRAFT: {SUBMITTED, CANCELLED},
            SUBMITTED: {APPROVED, CANCELLED},
            APPROVED: {POSTED, CANCELLED},
            POSTED: set(),
            CANCELLED: set(),
          }

      Constructor:
        ProductionService(adapter=None)

      Method:
        - get_production(date, shift)
        - get_reconciliation(date, shift)
        - get_production_detail(record_id) -> dict
            Parse record_id "SHEET:KETERANGAN".
        - validate_create(data) -> dict
        - transition(current, target) -> str
            Raise BusinessRuleError jika transisi tidak diizinkan.
        - approve_production(current) -> str
        - post_production(current, *, inventory_movement_created)
            Raise BusinessRuleError jika inventory_movement belum
            dibuat.

ALIAS:
  - ProduksiService = ProductionService

----------------------------------------------------------------
FILE: src/services/reject_service.py
----------------------------------------------------------------
FUNGSI:
  - Service reject/riject.

KELAS:
  - RejectService
      Constructor:
        RejectService(repository=None)
      Method:
        - list_rejects()
        - get_reject(reject_id)
        - by_production(production_id)
        - by_product(product_id)
        - create_reject(data)
        - update_reject(reject_id, data)
        - delete_reject(reject_id)

----------------------------------------------------------------
FILE: src/services/stock_service.py
----------------------------------------------------------------
FUNGSI:
  - Kalkulasi stok.

KELAS:
  - StockCalculator
      Method (staticmethod):
        - ending(opening, production, good_return, outbound,
                 waste, adjustment=0) -> float
            Raise BusinessRuleError jika hasil negatif.
        - variance(actual, expected) -> dict
            Return {actual, expected, variance, status}.

----------------------------------------------------------------
FILE: src/services/cctv_service.py
----------------------------------------------------------------
FUNGSI:
  - Validasi CCTV terhadap delivery.

KONSTANTA:
  - TOLERANCE = 0.001
  - DELIVERY_FLOW = (DRAFT, LOADING, LOADED, CCTV_PENDING,
                     VALIDATED, DELIVERED, CLOSED, CANCELLED)

FUNGSI MODUL:
  - _norm_product(value) -> str
  - _qty(value) -> float
  - _product_map(products) -> dict[str, float]
  - compute_selisih(qty_cctv, qty_pengiriman) -> float
  - classify_status(selisih, tolerance=TOLERANCE) -> str
  - classify_verification_status(qty_verifikasi,
                                 qty_pengiriman, ...) -> str
  - cctv_catatan(qty_cctv, qty_pengiriman) -> str

DATACLASS:
  - ProductResult
      Fields: product, delivery_qty, cctv_qty, selisih, status.

KELAS:
  - CCTVService
      Method (classmethod):
        - compare(jumlah_cctv, jumlah_pengiriman) -> dict
        - validate(data) -> dict
            Raise ValidationError jika field wajib kosong.

  - CCTVValidationService
      Konstanta:
        - REQUIRED_FIELDS = (tanggal, shift, kendaraan, rit,
                             produk, jumlah)

      Method:
        - compare(delivery, cctv) -> dict
            Membandingkan seluruh field + jumlah.
        - require_match(delivery, cctv) -> bool
        - compare_product(delivery, cctv) -> ProductResult
        - validate(delivery, cctv) -> dict
            Mengembalikan:
              validation_id, status (MATCH/MISMATCH/INVALID/
              DUPLICATE/PENDING), delivery_status, invoice_status,
              results, reasons, base, cctv.

----------------------------------------------------------------
FILE: src/services/user_service.py
----------------------------------------------------------------
FUNGSI:
  - Business service untuk pengelolaan user.
  - Termasuk registrasi, approval, dan cache identity.

KONSTANTA:
  - _PROTECTED_FIELDS
  - _SELF_REGISTER_BLOCKED_ROLE_IDS = {ROLE001, ROLE005}
  - _SELF_REGISTER_BLOCKED_ROLE_CODES = {OWNER, DEVELOPER, IT}
  - _SELF_REGISTER_BLOCKED_ROLE_NAMES
  - _ACTIVE_FLAGS

FUNGSI MODUL:
  - _invalidate_shared_identity(user_id=None, phone=None)
  - _is_privileged_role(role) -> bool

KELAS:
  - UserService
      Konstanta:
        - _WHATSAPP_CACHE_TTL_SECONDS = 60
        - _WHATSAPP_CACHE_MAX = 2048
        - _USER_CACHE_TTL_SECONDS = 60
        - _USER_CACHE_MAX = 2048

      Constructor:
        UserService(user_repository=None,
                    role_repository=None,
                    user_role_repository=None)

      Properti:
        - repository, role_repository, user_role_repository

      Method cache:
        - _cache_get / _cache_set
        - invalidate_whatsapp_cache(nomor=None)
        - invalidate_user_cache(user_id=None)

      Method registrasi:
        - registration_roles(limit=10) -> list[dict]
        - register_user(*, nama, jabatan, username, password,
                        confirm_password, nomor_whatsapp) -> dict
            Alur:
              1. Normalisasi input.
              2. Validasi field wajib.
              3. PasswordHasher.validate_strength.
              4. Password == confirm_password.
              5. Cek duplikat username/nomor.
              6. Lookup role.
              7. Tolak role privileged.
              8. Buat user_id (USR<NNNN>).
              9. Status PENDING jika SELF_REGISTER_REQUIRES_
                 APPROVAL=true, else AKTIF.
             10. Insert user + user_role.
             11. Invalidate cache.

      Method read:
        - list_users()
        - list_active_users()
        - list_inactive_users()
        - list_pending_users()
        - approve_user(user_id, actor_user_id=None) -> dict
        - get_user(user_id) -> dict (cache + single-flight)
        - get_user_by_id(user_id) -> dict | None
        - get_user_by_username(username) -> dict | None
        - get_user_by_whatsapp(nomor) -> dict | None (cache 60s)
        - get_users_by_role(role_id) -> list[dict]
        - has_username(username) -> bool
        - has_whatsapp(nomor) -> bool

      Method write:
        - create_user(data)
        - update_user(user_id, data)
        - delete_user(user_id) → soft delete (status NONAKTIF)

      Fungsi internal:
        - _next_id(prefix, rows, column) -> str
        - _validate_user_data(...)

----------------------------------------------------------------
FILE: src/services/role_service.py
----------------------------------------------------------------
FUNGSI:
  - Business service untuk role.

KELAS:
  - RoleService
      Constructor:
        RoleService(role_repository=None)

      Method read:
        - list_roles()
        - list_active_roles()
        - get_role(role_id)
        - get_role_by_code(role_code)
        - has_role_code(role_code) -> bool

      Method write:
        - create_role(data)     → invalidate RBAC cache
        - update_role(role_id, data) → invalidate RBAC cache
        - delete_role(role_id)  → invalidate RBAC cache

      Fungsi internal:
        - _invalidate_rbac_cache()
        - _validate_role_data(...)

----------------------------------------------------------------
FILE: src/services/permission_service.py
----------------------------------------------------------------
FUNGSI:
  - Business service untuk permission.

KELAS:
  - PermissionService
      Constructor:
        PermissionService(permission_repository=None)

      Method read:
        - list_permissions()
        - list_active_permissions()
        - list_inactive_permissions()
        - get_permission(permission_id)
        - get_permission_by_code(code)
        - has_permission_code(code) -> bool

      Method write:
        - create_permission(data)     → invalidate RBAC cache
        - update_permission(id, data) → invalidate RBAC cache
        - delete_permission(id)       → invalidate RBAC cache

      Fungsi internal:
        - _invalidate_rbac_cache()
        - _validate_permission_data(...)

----------------------------------------------------------------
FILE: src/services/request_service.py
----------------------------------------------------------------
FUNGSI:
  - Service idempotency & pencatatan request.

KELAS:
  - RequestService
      Constructor:
        RequestService()
      Method:
        - get_existing(request_id) -> dict | None
        - ensure_idempotent(request_id) -> dict | None
        - record(data) -> dict

----------------------------------------------------------------
FILE: src/services/laporan_service.py
----------------------------------------------------------------
FUNGSI:
  - Facade laporan lintas modul (delivery/production/receivable).

KELAS:
  - ReportService
      Constructor:
        ReportService(service_factory=None)

      Atribut:
        - delivery: DeliveryReport
        - production: ProductionReport
        - receivable: ReceivableReport

      Method:
        - run(report_type, parameter=None, parameter_type=None)
          report_type ∈ {delivery, production, receivable,
                         unpaid, due_today}

CATATAN:
  - Menggunakan cache domain "reports" dengan TTL 300s.

================================================================
POLA UMUM SERVICE
================================================================

1. Constructor menerima dependency opsional (repository,
   adapter, service lain). Jika tidak diberikan, service akan
   menginstansiasi default.

2. Business rule tersedia sebagai fungsi modul (dapat dipakai
   ulang oleh sync layer), dan service sebagai kelas yang
   menggunakannya.

3. Mutasi tulis biasanya dibungkus `run_mutation_with_audit`
   pada route handler; service sendiri hanya melakukan
   perubahan data.

4. Cache Redis dipakai via decorator `@cached` dan
   `@cache_invalidate` untuk domain: categories, units,
   customers, products, reports, auth.

5. Invalidate cache RBAC dilakukan oleh role_service,
   permission_service, dan repository role_permission saat
   ada mutasi.

6. Service yang berurusan dengan entitas derivasi (invoice,
   payment, commission, receivable, product) selalu raise
   ValueError untuk operasi CRUD langsung yang tidak
   diizinkan; hanya READ/workflow yang tersedia.

7. Service tidak menangani HTTP; error bisnis dibedakan:
     - ValueError → 422 / 400 (di route)
     - PermissionError → 403
     - BusinessRuleError → 409
     - GatewayError → 502
     - MutationAuditError → 500

================================================================
SELESAI
================================================================
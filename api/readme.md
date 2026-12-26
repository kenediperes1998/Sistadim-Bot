================================================================
README — API
================================================================

TUJUAN
------
Direktori `api` menyediakan Interface HTTP publik FastAPI untuk aplikasi
SISTADIM. Isinya meliputi:

  - Entry point aplikasi (`api/app.py`).
  - Dependency bersama FastAPI (`api/dependencies/`).
  - Seluruh route HTTP (`api/routes/`).

Direktori ini adalah satu-satunya tempat yang mengetahui kontrak
HTTP (path, method, status code, header). Logika bisnis tetap
berada di `src/*`.

================================================================
STRUKTUR DIREKTORI
================================================================

api/
├── __init__.py
├── app.py
├── dependencies/
│   ├── __init__.py
│   └── scope.py
└── routes/
    ├── __init__.py
    ├── actions_gateway.py
    ├── audit.py
    ├── auth.py
    ├── categories.py
    ├── core_live.py
    ├── customers.py
    ├── health.py
    ├── invoice.py
    ├── komisi.py
    ├── nlu_hybrid.py
    ├── nlu_metrics.py
    ├── openclaw.py            (DEPRECATED)
    ├── openclaw_actions.py    (DEPRECATED)
    ├── pembayaran.py
    ├── pendapatan.py
    ├── pengiriman.py
    ├── penjualan.py
    ├── produk.py
    ├── produksi.py
    ├── registration.py
    ├── reject.py
    ├── units.py
    ├── users.py
    └── whatsapp_live.py

================================================================
DETAIL FILE — TOP LEVEL
================================================================

----------------------------------------------------------------
FILE: api/__init__.py
----------------------------------------------------------------
FUNGSI:
  - Penanda paket `api`.
  - Tidak berisi logika bisnis.

----------------------------------------------------------------
FILE: api/app.py
----------------------------------------------------------------
FUNGSI:
  - Entry point minimal untuk menjalankan FastAPI via uvicorn.
  - Mengimpor `app` dari `src.main`.

ISI:
  from src.main import app

  if __name__ == '__main__':
      import uvicorn
      uvicorn.run('src.main:app', host='0.0.0.0', port=8000,
                  reload=False)

CATATAN:
  - `reload=False` pada produksi.
  - Untuk development, aktifkan reload via uvicorn CLI manual.
  - Aplikasi utama (middleware, router, lifespan) didefinisikan
    di `src/main.py` — bukan di file ini.

================================================================
SUBDIREKTORI: api/dependencies
================================================================

----------------------------------------------------------------
FILE: api/dependencies/__init__.py
----------------------------------------------------------------
FUNGSI:
  - Penanda paket `api.dependencies`.
  - Docstring: "Shared FastAPI dependencies for the web service."
  - Tidak mengekspor simbol; setiap dependency diimpor langsung
    dari modulnya.

----------------------------------------------------------------
FILE: api/dependencies/scope.py
----------------------------------------------------------------
FUNGSI:
  - Dependency scope filter untuk web service.
  - Membaca `dB_user_scope` (Spreadsheet A) via
    `ScopeAuthorization` dan memetakan nilai scope ke:
      * Nama sheet Spreadsheet B (customer/agen).
      * Nama sheet C operasional "<DD> <SHIFT>".

ATURAN:
  - Tidak ada baris scope B/C → user TIDAK dibatasi
    (permission-only).
  - Ada baris scope B/C → user hanya boleh akses sheet yang
    terdaftar.
  - Format key sheet C: "<DD> <SHIFT>" (mis. "01 S1").

KONSTANTA:
  - _B_SCOPE_TYPES = {customer, sheet, agen, agent, b_sheet,
                      spreadsheet_b}
  - _C_SCOPE_TYPES = {operational, operation, shift, c_sheet,
                      spreadsheet_c}
  - _scope_auth = ScopeAuthorization()

FUNGSI INTERNAL:
  - _scopes(session) -> list[dict]
      Fail-closed: kalau lookup scope gagal, return [].
  - _values(session, scope_types) -> list[str]
  - _has_any(session, scope_types) -> bool

FUNGSI PUBLIK:
  - scoped_b_sheets(session) -> set[str] | None
      None  → user tidak punya scope B (permission-only).
      set() → user punya scope B tapi kosong → tolak semua.
  - scoped_c_sheets(session) -> set[str] | None
  - assert_b_sheet(session, sheet) -> None
      Raise HTTP 403 jika sheet di luar scope.
  - assert_c_sheet(session, sheet) -> None
  - filter_b(session, sheets) -> list[str]
      Jika scope None → semua sheet dikembalikan.
  - filter_c(session, sheets) -> list[str]
  - sheet_from_record_id(record_id) -> str
      Parse "NAMA_SHEET:ROW_NUMBER" → NAMA_SHEET.
      Raise HTTP 422 jika format salah.
  - operational_sheet(date, shift) -> str
      Membentuk "<DD> <SHIFT>" (zfill DD, uppercase SHIFT).

CATATAN:
  - Digunakan oleh route B/C untuk memvalidasi sheet yang
    diakses terhadap scope user.

================================================================
SUBDIREKTORI: api/routes
================================================================

Lihat README terpisah untuk `/api/routes` untuk detail lengkap.
Ringkasan per modul di bawah.

----------------------------------------------------------------
FILE: api/routes/__init__.py
----------------------------------------------------------------
FUNGSI:
  - Penanda paket `api.routes`.
  - Tidak berisi logika bisnis.

----------------------------------------------------------------
FILE: api/routes/auth.py
----------------------------------------------------------------
FUNGSI:
  - Handler autentikasi user (kompatibilitas).

KELAS:
  - AuthHandler
      Method:
        - login(username, password) -> dict
            Raise DatabaseValidationError jika input kosong.
            Return user dict jika autentikasi berhasil.

CATATAN:
  - Login canonical adalah `POST /auth/login` di `core_live.py`.

----------------------------------------------------------------
FILE: api/routes/core_live.py
----------------------------------------------------------------
FUNGSI:
  - Router canonical untuk autentikasi, dashboard, dan endpoint
    lintas domain.

ENDPOINT:
  POST /auth/login
  POST /auth/logout
  POST /auth/logout-all
  GET  /auth/me
  GET  /dashboard/me
  GET  /dashboard/overview
  GET  /invoice
  GET  /payment
  GET  /commission/{sheet}
  GET  /receivable/{sheet}
  GET  /delivery/{date}/{shift}
  GET  /production/{date}/{shift}
  GET  /stock/{date}/{shift}
  GET  /architecture

FUNGSI INTERNAL:
  - _public_user(user) → filter field sensitif
  - _user_permissions(user_id) → set permission codes
  - _MODULES: mapping modul → (permission_code, source)

CATATAN:
  - Identitas aktor selalu dari session server.
  - Field sensitif (password_hash, failed_login_count,
    locked_until, internal_notes) tidak pernah dikembalikan.

----------------------------------------------------------------
FILE: api/routes/registration.py
----------------------------------------------------------------
FUNGSI:
  - Router `/auth` untuk self-registration dashboard.

ENDPOINT:
  GET  /auth/registration-options
  POST /auth/signup (status 201)

KELAS:
  - SignupRequest (Pydantic, extra="forbid")
      Field: nama, jabatan, username, nomor_whatsapp,
             password (SecretStr), confirm_password (SecretStr)

CATATAN:
  - Password tidak pernah di-echo dalam error response.
  - Body dibatasi maksimum 8192 byte.
  - Duplikat → 409; validasi → 422; error tak terduga → 503.

----------------------------------------------------------------
FILE: api/routes/health.py
----------------------------------------------------------------
FUNGSI:
  - Health check endpoint aplikasi dan Redis.

ENDPOINT:
  GET /           → {status: healthy, service, version}
  GET /ping       → {status: pong}
  GET /redis      → health Redis cache
      * healthy → 200
      * disabled → 200 (bukan error)
      * unhealthy → 503

CATATAN:
  - Path ini bersifat publik (tidak butuh session).

----------------------------------------------------------------
FILE: api/routes/audit.py
----------------------------------------------------------------
FUNGSI:
  - Router `/audit` untuk mengakses audit log.

ENDPOINT:
  GET  /audit/                    (audit_log.read)
  GET  /audit/owner/{user_id}     (audit_log.read)
  GET  /audit/{audit_id}          (audit_log.read)
  POST /audit/events              (audit_log.create)

CATATAN:
  - Identitas aktor selalu dari session server.

----------------------------------------------------------------
FILE: api/routes/users.py
----------------------------------------------------------------
FUNGSI:
  - Router `/users` untuk manajemen user.

ENDPOINT:
  GET    /users/                    (users.read)
  GET    /users/active              (users.read)
  GET    /users/inactive            (users.read)
  GET    /users/pending             (users.read)
  GET    /users/by-username         (users.read)
  GET    /users/by-whatsapp         (users.read)
  GET    /users/by-role             (users.read)
  GET    /users/{user_id}           (users.read)
  POST   /users/                    (users.create)
  PUT    /users/{user_id}           (users.update)
  POST   /users/{user_id}/approve   (users.update)
  DELETE /users/{user_id}           (users.disable)

KONSTANTA:
  - _DASHBOARD_USER_FIELDS: whitelist field yang boleh tampil.

CATATAN:
  - Mutasi dilindungi `run_mutation_with_audit` (fail-closed).
  - DELETE = soft delete (status NONAKTIF).

----------------------------------------------------------------
FILE: api/routes/customers.py
----------------------------------------------------------------
FUNGSI:
  - Router `/customers` untuk CRUD customer/agen.

ENDPOINT:
  GET    /customers/                 (customers.read)
  GET    /customers/active           (customers.read)
  GET    /customers/inactive         (customers.read)
  GET    /customers/by-name          (customers.read)
  GET    /customers/{customer_id}    (customers.read)
  POST   /customers/                 (customers.create)
  PUT    /customers/{customer_id}    (customers.update)
  DELETE /customers/{customer_id}    (customers.delete)

CATATAN:
  - Identitas aktor dari session, bukan header X-User-ID.

----------------------------------------------------------------
FILE: api/routes/categories.py
----------------------------------------------------------------
FUNGSI:
  - Router `/categories` untuk CRUD kategori.

ENDPOINT:
  GET    /categories/            (categories.read)
  GET    /categories/active      (categories.read)
  GET    /categories/inactive    (categories.read)
  GET    /categories/by-name     (categories.read)
  GET    /categories/{id}        (categories.read)
  POST   /categories/            (categories.create)
  PUT    /categories/{id}        (categories.update)
  DELETE /categories/{id}        (categories.delete)

CATATAN:
  - Mutasi dilindungi `run_mutation_with_audit`.

----------------------------------------------------------------
FILE: api/routes/units.py
----------------------------------------------------------------
FUNGSI:
  - Router `/units` untuk CRUD satuan.

ENDPOINT:
  GET    /units/            (units.read)
  GET    /units/active      (units.read)
  GET    /units/inactive    (units.read)
  GET    /units/by-name     (units.read)
  GET    /units/{id}        (units.read)
  POST   /units/            (units.create)
  PUT    /units/{id}        (units.update)
  DELETE /units/{id}        (units.delete)

CATATAN:
  - Mutasi dilindungi `run_mutation_with_audit`.

----------------------------------------------------------------
FILE: api/routes/produk.py
----------------------------------------------------------------
FUNGSI:
  - Router `/products` untuk katalog produk (derived entity).

ENDPOINT:
  GET    /products/              (produk.read)
  GET    /products/active        (produk.read)
  GET    /products/inactive      (produk.read)
  GET    /products/by-name       (produk.read)
  GET    /products/by-unit       (produk.read)
  GET    /products/by-type       (produk.read)
  GET    /products/{product_id}  (produk.read)
  POST   /products/              (produk.create)
  PUT    /products/{product_id}  (produk.update)
  DELETE /products/{product_id}  (produk.disable)

CATATAN:
  - Produk adalah data derivasi; READ aktif, WRITE ditolak
    (raise ValueError dari service).

----------------------------------------------------------------
FILE: api/routes/penjualan.py
----------------------------------------------------------------
FUNGSI:
  - Router `/penjualan` untuk penjualan Spreadsheet B.

ENDPOINT:
  GET    /penjualan/             (penjualan.read)
  GET    /penjualan/{record_id}  (penjualan.read)
  POST   /penjualan/             (penjualan.create)
  PUT    /penjualan/{record_id}  (penjualan.update)
  DELETE /penjualan/{record_id}  (penjualan.update)

CATATAN:
  - Mendukung scope dinamis via query param:
    scope_type / scope_key / scope_value.
  - Sheet = agen Spreadsheet B.

----------------------------------------------------------------
FILE: api/routes/invoice.py
----------------------------------------------------------------
FUNGSI:
  - Router `/invoice` untuk siklus invoice.

ENDPOINT:
  GET  /invoice/                            (invoice.read)
  GET  /invoice/{sheet_name}/{batch_index}  (invoice.read)
  POST /invoice/gate                        (invoice.approve)
  POST /invoice/process                     (invoice.approve)

KONSTANTA:
  - service = InvoiceService()

CATATAN:
  - Mutasi diproteksi `run_mutation_with_audit` (fail-closed).
  - BusinessRuleError → 409, GatewayError → 502.

----------------------------------------------------------------
FILE: api/routes/pembayaran.py
----------------------------------------------------------------
FUNGSI:
  - Router `/payment` untuk pencatatan pembayaran.

ENDPOINT:
  GET  /payment/             (pembayaran.read)
  GET  /payment/{record_id}  (pembayaran.read)
  POST /payment/             (pembayaran.create)
  PUT  /payment/{record_id}  (pembayaran.update)
      * DILARANG; return 409.

KONSTANTA:
  - service = PaymentService()

----------------------------------------------------------------
FILE: api/routes/komisi.py
----------------------------------------------------------------
FUNGSI:
  - Router `/commission` untuk perhitungan & pencairan komisi.

ENDPOINT:
  GET  /commission/                 (komisi.read)
  GET  /commission/{record_id}      (komisi.read)
  POST /commission/{record_id}/pay  (komisi.create)
  POST /commission/                 (komisi.create)
      * DILARANG; return 409.
  PUT  /commission/{record_id}      (komisi.update)
      * DILARANG; return 409.
  DELETE /commission/{record_id}    (komisi.cancel)
      * DILARANG; return 409.

KONSTANTA:
  - service = CommissionService()

----------------------------------------------------------------
FILE: api/routes/pendapatan.py
----------------------------------------------------------------
FUNGSI:
  - Router `/receivable` untuk laporan piutang.

ENDPOINT:
  GET /receivable/           (invoice.read)
  GET /receivable/unpaid     (invoice.read)
  GET /receivable/due-today  (invoice.read)
  GET /receivable/overview   (invoice.read)
  GET /receivable/{sheet}    (invoice.read)

KONSTANTA:
  - _report = ReceivableReport()

----------------------------------------------------------------
FILE: api/routes/pengiriman.py
----------------------------------------------------------------
FUNGSI:
  - Router `/delivery` untuk operasional delivery.

ENDPOINT:
  POST /delivery/input                            (pengiriman.create)
      * DIBLOKIR.
  GET  /delivery/cctv                             (pengiriman.verify)
  GET  /delivery/{delivery_id}/cctv               (pengiriman.verify)
  POST /delivery/{delivery_id}/cctv-verification  (pengiriman.verify)
  GET  /delivery/                                 (pengiriman.read)
  GET  /delivery/{record_id}                      (pengiriman.read)
  POST /delivery/                                 (pengiriman.create)
      * DIBLOKIR.
  PUT  /delivery/{record_id}                      (pengiriman.update)
      * DILARANG; return 409.
  DELETE /delivery/{record_id}                    (pengiriman.cancel)
      * DILARANG; return 409.

KONSTANTA:
  - service = DeliveryService()

CATATAN:
  - [FIX C-03] `list_cctv_candidates` mengiterasi seluruh shift.

----------------------------------------------------------------
FILE: api/routes/produksi.py
----------------------------------------------------------------
FUNGSI:
  - Router `/production` untuk operasional produksi.

ENDPOINT:
  GET  /production/              (produksi.read)
  GET  /production/{record_id}   (produksi.read)
  POST /production/              (produksi.create)
      * DIBLOKIR.
  PUT  /production/{record_id}   (produksi.update)
      * DILARANG; return 409.
  DELETE /production/{record_id} (produksi.delete)
      * DILARANG; return 409.

KONSTANTA:
  - service = ProductionService()

----------------------------------------------------------------
FILE: api/routes/reject.py
----------------------------------------------------------------
FUNGSI:
  - Router `/reject` untuk data reject/riject.

ENDPOINT:
  GET  /reject/             (riject.read)
  GET  /reject/{record_id}  (riject.read)
  POST /reject/             (riject.create)
  PUT  /reject/{record_id}  (riject.update)
  DELETE /reject/{record_id} (riject.cancel)
      * DILARANG; return 409.

KONSTANTA:
  - service = RejectService()

----------------------------------------------------------------
FILE: api/routes/nlu_hybrid.py
----------------------------------------------------------------
FUNGSI:
  - Router `/nlu` untuk NLU hybrid (L1–L4).
  - Endpoint canonical (sebelumnya `/openclaw/nlu`).

ENDPOINT:
  POST /nlu/hybrid         → jalankan pipeline.
  GET  /nlu/hybrid/health  → status ringkas pipeline.

KELAS:
  - NLUHybridRequest (Pydantic)

FUNGSI INTERNAL:
  - _get_pipeline() → singleton NLUPipeline (thread-safe).
  - _require_service_secret(x_service_secret, x_openclaw_secret)
  - _user_id(request)

CATATAN:
  - Header canonical: X-Service-Secret; alias: X-OpenClaw-Secret.
  - Memanggil `pipeline.resolve_async` agar tidak memblokir
    event loop.

----------------------------------------------------------------
FILE: api/routes/nlu_metrics.py
----------------------------------------------------------------
FUNGSI:
  - Router observability NLU (additive).

ENDPOINT:
  GET  /nlu/metrics  → snapshot metrics NLU.
  GET  /nlu/health   → status pipeline NLU + gemini_configured.
  POST /nlu/reset    → reset metrics (audit_log.create).

CATATAN:
  - Tidak mengeksekusi transaksi.

----------------------------------------------------------------
FILE: api/routes/actions_gateway.py
----------------------------------------------------------------
FUNGSI:
  - Deterministic Action Gateway (canonical, prefix `/actions`).

ENDPOINT:
  POST /actions/invoke    → usulkan action.
  POST /actions/confirm   → konfirmasi action mutasi.
  GET  /actions/catalog   → daftar action sesuai permission.

FUNGSI INTERNAL:
  - _require_service_secret(...)
  - _require_actions_enabled()
  - _user_id(request)

KONSTANTA:
  - _executor = ActionExecutor(registry=registry,
                               access_manager=access_manager)

CATATAN:
  - Header canonical: X-Service-Secret; alias: X-OpenClaw-Secret.
  - Identitas aktor selalu dari session server.

----------------------------------------------------------------
FILE: api/routes/openclaw.py
----------------------------------------------------------------
STATUS: DEPRECATED
FUNGSI:
  - Alias impor untuk `api.routes.nlu_hybrid.router`.
  - Router TIDAK didaftarkan di app.
  - Memunculkan DeprecationWarning.

----------------------------------------------------------------
FILE: api/routes/openclaw_actions.py
----------------------------------------------------------------
STATUS: DEPRECATED
FUNGSI:
  - Alias impor untuk `api.routes.actions_gateway.router`.
  - Router TIDAK didaftarkan di app.
  - Memunculkan DeprecationWarning.

----------------------------------------------------------------
FILE: api/routes/whatsapp_live.py
----------------------------------------------------------------
FUNGSI:
  - Webhook OpenWA, worker background, dan metrics WhatsApp.
  - Fast-ACK: validasi minimal → enqueue → HTTP 200 cepat.

ENDPOINT:
  POST /whatsapp/webhook   → terima webhook.
  GET  /whatsapp/metrics   → metrik latency & kesehatan webhook.
  GET  /whatsapp/health    → {status: ok}

KOMPONEN:
  - _ensure_worker() / _worker_loop() → worker background.
  - _submit_webhook_job(job)
  - _run_webhook_job(job) → proses utama webhook.
  - _is_duplicate_event(event) → dedup.
  - _metrics_snapshot() → snapshot metrik.

INSTANCE:
  - MultiWorksheetRepository
  - UserService, WhatsAppClient, WhatsAppSender
  - OnboardingHandler, WhatsAppCommandHandler
  - WhatsAppWebhook

CATATAN:
  - [FIX C-06] `sender_for_recovery` diinisialisasi di luar try.

================================================================
ALUR REQUEST & MIDDLEWARE
================================================================

Client (WhatsApp / Dashboard / OpenClaw / internal)
        │
        ▼
FastAPI (src/main.py:app)
        │
        ├─ AuthenticationSecurityMiddleware
        │     ├─ Cek path public.
        │     ├─ Validasi Bearer JWT atau X-Session-ID.
        │     ├─ Cek konsistensi X-User-ID.
        │     ├─ Override X-User-ID = session.user_id.
        │     ├─ Cek permission via _permission_for(path, method).
        │     └─ Simpan session + user_id di request.state.
        │
        ▼
api.routes.<module>.router
        │
        ├─ require_permission(...) dependency
        │     └─ Authorization.check → 403 jika ditolak.
        │
        ├─ (opsional) scope assertion via api.dependencies.scope
        │     └─ assert_b_sheet / assert_c_sheet / filter_b /
        │        filter_c.
        │
        ├─ (opsional) service-secret header untuk /nlu dan
        │   /actions.
        │
        └─ Panggil service/report/repository.

================================================================
KONVENSI & ATURAN
================================================================

1. Envelope respons standar:
     {"ok": bool, "message": str, "data": {...}}

2. Autentikasi:
   - Bearer JWT (canonical) atau X-Session-ID (alias).
   - Header X-User-ID TIDAK dipercaya sebagai credential.
   - Service-to-service: X-Service-Secret
     (alias: X-OpenClaw-Secret).

3. Otorisasi:
   - Menggunakan `require_permission("code")` di setiap route.
   - Scope dinamis via `scope_resolver` (mis. penjualan).

4. Mutasi:
   - Dilindungi `run_mutation_with_audit` (fail-closed).
   - Kegagalan audit → HTTP 500 dengan pesan recovery.

5. Operasional C (delivery, production):
   - CREATE dan UPDATE diblokir; hanya workflow yang diizinkan.

6. Derivasi B (invoice, payment, commission, receivable):
   - Tidak ada CRUD langsung; menggunakan service/workflow.

7. Path publik:
   /, /health, /openapi.json, /docs, /redoc,
   /docs/*, /redoc/*,
   /dashboard, /dashboard/*, /dashboard/*.css, /dashboard/*.js,
   /auth/login, /auth/signup, /auth/registration-options,
   /whatsapp/webhook.

8. Route legacy `openclaw*` hanya re-ekspor dan tidak
   didaftarkan di app.

9. Semua router didaftarkan di `src/main.py`:
   - core_router (core_live)
   - registration_router
   - whatsapp_router (prefix /whatsapp)
   - nlu_hybrid_router
   - actions_gateway_router
   - audit_router, commission_router, delivery_router,
     invoice_router, payment_router, penjualan_router,
     production_router, receivable_router, reject_router,
     users_router
   - nlu_router (metrics)

================================================================
SELESAI
================================================================
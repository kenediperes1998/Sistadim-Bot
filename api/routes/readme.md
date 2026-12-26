================================================================
TUJUAN
================================================================

Direktori `api/routes` menyediakan seluruh route HTTP FastAPI untuk
aplikasi SISTADIM. Setiap modul mendefinisikan APIRouter dengan
prefix dan tag tersendiri.

Semua route:

  - Wajib melewati middleware `AuthenticationSecurityMiddleware`
    (kecuali path publik).
  - Memakai dependency `require_permission(...)` untuk otorisasi
    berbasis RBAC.
  - Mengambil identitas aktor dari session server yang tervalidasi
    (BUKAN dari header `X-User-ID`).
  - Mengembalikan respons envelope standar `{ok, message, data}`
    atau struktur sesuai kontrak masing-masing modul.

Route dikelompokkan menurut domain:
  - Autentikasi & identitas (auth, registration, users).
  - Laporan & transaksi (invoice, payment, commission, receivable,
    penjualan).
  - Operasional (delivery, production, reject).
  - Master (categories, units, products, customers).
  - Audit.
  - NLU hybrid + metrics.
  - Actions Gateway.
  - WhatsApp webhook & metrics.

================================================================
STRUKTUR DIREKTORI
================================================================

api/routes/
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
├── openclaw.py           (DEPRECATED)
├── openclaw_actions.py   (DEPRECATED)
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
DETAIL FILE
================================================================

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
  - Handler autentikasi user (kompatibilitas). Bukan FastAPI
    router, tetapi kelas `AuthHandler`.

KELAS:
  - AuthHandler
      Constructor:
        AuthHandler(authentication=None)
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
  - Menyediakan endpoint:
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

KELAS:
  - InvoiceLive (helper)

CATATAN:
  - Identitas aktor selalu dari session server.
  - Field sensitif user (password_hash, failed_login_count,
    locked_until, internal_notes) tidak pernah dikembalikan.

----------------------------------------------------------------
FILE: api/routes/customers.py
----------------------------------------------------------------
FUNGSI:
  - Router `/customers` untuk CRUD customer/agen.

ENDPOINT:
  GET    /customers/                    (permission customers.read)
  GET    /customers/active              (customers.read)
  GET    /customers/inactive            (customers.read)
  GET    /customers/by-name             (customers.read)
  GET    /customers/{customer_id}       (customers.read)
  POST   /customers/                    (customers.create)
  PUT    /customers/{customer_id}       (customers.update)
  DELETE /customers/{customer_id}       (customers.delete)

CATATAN:
  - Identitas aktor dari session, bukan header X-User-ID.

----------------------------------------------------------------
FILE: api/routes/health.py
----------------------------------------------------------------
FUNGSI:
  - Endpoint health check aplikasi dan Redis cache.

ENDPOINT:
  GET /                       → {status: healthy, service, version}
  GET /ping                   → {status: pong}
  GET /redis                  → health Redis cache
      * healthy → 200
      * disabled → 200 (bukan error)
      * unhealthy → 503

CATATAN:
  - Path ini bersifat publik (tidak butuh session).

----------------------------------------------------------------
FILE: api/routes/invoice.py
----------------------------------------------------------------
FUNGSI:
  - Router `/invoice` untuk siklus invoice.

ENDPOINT:
  GET  /invoice/                              (invoice.read)
      * list invoice lintas sheet (filter scope B).
  GET  /invoice/{sheet_name}/{batch_index}    (invoice.read)
  POST /invoice/gate                          (invoice.approve)
      * Enforce Invoice Gate READY.
  POST /invoice/process                       (invoice.approve)
      * Gate + posting invoice + audit log.

KONSTANTA:
  - service = InvoiceService()

CATATAN:
  - Mutasi diproteksi dengan `run_mutation_with_audit` (fail-closed).
  - Error dibedakan: BusinessRuleError → 409, GatewayError → 502.

----------------------------------------------------------------
FILE: api/routes/pembayaran.py
----------------------------------------------------------------
FUNGSI:
  - Router `/payment` untuk pencatatan pembayaran.

ENDPOINT:
  GET  /payment/               (pembayaran.read)
      * list pembayaran lintas sheet (filter scope B).
  GET  /payment/{record_id}    (pembayaran.read)
  POST /payment/               (pembayaran.create)
      * Catat pembayaran + audit log.
  PUT  /payment/{record_id}    (pembayaran.update)
      * DILARANG; return 409.

KONSTANTA:
  - service = PaymentService()

----------------------------------------------------------------
FILE: api/routes/komisi.py
----------------------------------------------------------------
FUNGSI:
  - Router `/commission` untuk perhitungan dan pencairan komisi.

ENDPOINT:
  GET  /commission/                 (komisi.read)
  GET  /commission/{record_id}      (komisi.read)
  POST /commission/{record_id}/pay  (komisi.create)
      * Pencairan komisi + audit log.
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
  GET /receivable/                (invoice.read)
  GET /receivable/unpaid          (invoice.read)
  GET /receivable/due-today       (invoice.read)
  GET /receivable/overview        (invoice.read)
  GET /receivable/{sheet}         (invoice.read)

KONSTANTA:
  - _report = ReceivableReport()

CATATAN:
  - Report canonical: `src.reports.pendapatan_report.ReceivableReport`.

----------------------------------------------------------------
FILE: api/routes/pengiriman.py
----------------------------------------------------------------
FUNGSI:
  - Router `/delivery` untuk operasional delivery.

ENDPOINT:
  POST /delivery/input                              (pengiriman.create)
      * DIBLOKIR (Spreadsheet C ber-policy R).
  GET  /delivery/cctv                               (pengiriman.verify)
  GET  /delivery/{delivery_id}/cctv                 (pengiriman.verify)
  POST /delivery/{delivery_id}/cctv-verification    (pengiriman.verify)
  GET  /delivery/                                   (pengiriman.read)
  GET  /delivery/{record_id}                        (pengiriman.read)
  POST /delivery/                                   (pengiriman.create)
      * DIBLOKIR.
  PUT  /delivery/{record_id}                        (pengiriman.update)
      * DILARANG; return 409.
  DELETE /delivery/{record_id}                      (pengiriman.cancel)
      * DILARANG; return 409.

KONSTANTA:
  - service = DeliveryService()

CATATAN:
  - [FIX C-03] `list_cctv_candidates` mengiterasi seluruh shift
    untuk tanggal tersebut.

----------------------------------------------------------------
FILE: api/routes/penjualan.py
----------------------------------------------------------------
FUNGSI:
  - Router `/penjualan` untuk penjualan Spreadsheet B.

ENDPOINT:
  GET    /penjualan/                (penjualan.read)
  GET    /penjualan/{record_id}     (penjualan.read)
  POST   /penjualan/                (penjualan.create)
  PUT    /penjualan/{record_id}     (penjualan.update)
  DELETE /penjualan/{record_id}     (penjualan.update)

FUNGSI INTERNAL:
  - _service(worksheet_name) → PenjualanService
  - _scope(scope_type, scope_key, scope_value)
  - _scope_resolver(request, session)
  - _worksheet_name(value)
  - _worksheet_name_from_body(data)

CATATAN:
  - Mendukung scope dinamis via query param:
    scope_type / scope_key / scope_value.
  - Sheet = agen Spreadsheet B.

----------------------------------------------------------------
FILE: api/routes/produk.py
----------------------------------------------------------------
FUNGSI:
  - Router `/products` untuk katalog produk (derived entity).

ENDPOINT:
  GET    /products/                (produk.read)
  GET    /products/active          (produk.read)
  GET    /products/inactive        (produk.read)
  GET    /products/by-name         (produk.read)
  GET    /products/by-unit         (produk.read)
  GET    /products/by-type         (produk.read)
  GET    /products/{product_id}    (produk.read)
  POST   /products/                (produk.create)
      * Akan raise ValueError (derived entity).
  PUT    /products/{product_id}    (produk.update)
      * Akan raise ValueError.
  DELETE /products/{product_id}    (produk.disable)
      * Akan raise ValueError.

CATATAN:
  - Produk adalah data derivasi; READ aktif, WRITE ditolak.

----------------------------------------------------------------
FILE: api/routes/produksi.py
----------------------------------------------------------------
FUNGSI:
  - Router `/production` untuk operasional produksi.

ENDPOINT:
  GET  /production/                     (produksi.read)
  GET  /production/{record_id}          (produksi.read)
  POST /production/                     (produksi.create)
      * DIBLOKIR (Spreadsheet C ber-policy R).
  PUT  /production/{record_id}          (produksi.update)
      * DILARANG; return 409.
  DELETE /production/{record_id}        (produksi.delete)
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
      * Create + audit log.
  PUT  /reject/{record_id}  (riject.update)
      * Update + audit log.
  DELETE /reject/{record_id} (riject.cancel)
      * DILARANG; return 409.

KONSTANTA:
  - service = RejectService()

----------------------------------------------------------------
FILE: api/routes/users.py
----------------------------------------------------------------
FUNGSI:
  - Router `/users` untuk manajemen user.

ENDPOINT:
  GET    /users/                       (users.read)
      * Hanya field aman (_DASHBOARD_USER_FIELDS).
  GET    /users/active                 (users.read)
  GET    /users/inactive               (users.read)
  GET    /users/pending                (users.read)
  GET    /users/by-username            (users.read)
  GET    /users/by-whatsapp            (users.read)
  GET    /users/by-role                (users.read)
  GET    /users/{user_id}              (users.read)
  POST   /users/                       (users.create)
  PUT    /users/{user_id}              (users.update)
  POST   /users/{user_id}/approve      (users.update)
  DELETE /users/{user_id}              (users.disable)

KONSTANTA:
  - _DASHBOARD_USER_FIELDS: whitelist field yang boleh tampil.

CATATAN:
  - Mutasi dilindungi `run_mutation_with_audit`.
  - DELETE = soft delete (status NONAKTIF).

----------------------------------------------------------------
FILE: api/routes/categories.py
----------------------------------------------------------------
FUNGSI:
  - Router `/categories` untuk CRUD kategori.

ENDPOINT:
  GET    /categories/                (categories.read)
  GET    /categories/active          (categories.read)
  GET    /categories/inactive        (categories.read)
  GET    /categories/by-name         (categories.read)
  GET    /categories/{id}            (categories.read)
  POST   /categories/                (categories.create)
  PUT    /categories/{id}            (categories.update)
  DELETE /categories/{id}            (categories.delete)

KONSTANTA:
  - service = CategoryService()

CATATAN:
  - Mutasi dilindungi `run_mutation_with_audit`.

----------------------------------------------------------------
FILE: api/routes/units.py
----------------------------------------------------------------
FUNGSI:
  - Router `/units` untuk CRUD satuan.

ENDPOINT:
  GET    /units/                (units.read)
  GET    /units/active          (units.read)
  GET    /units/inactive        (units.read)
  GET    /units/by-name         (units.read)
  GET    /units/{id}            (units.read)
  POST   /units/                (units.create)
  PUT    /units/{id}            (units.update)
  DELETE /units/{id}            (units.delete)

KONSTANTA:
  - service = UnitService()

CATATAN:
  - Mutasi dilindungi `run_mutation_with_audit`.

----------------------------------------------------------------
FILE: api/routes/audit.py
----------------------------------------------------------------
FUNGSI:
  - Router `/audit` untuk mengakses audit log.

ENDPOINT:
  GET  /audit/                        (audit_log.read)
      * list audit terbaru (limit 1–500).
  GET  /audit/owner/{user_id}         (audit_log.read)
  GET  /audit/{audit_id}              (audit_log.read)
  POST /audit/events                  (audit_log.create)
      * Catat event audit baru.

KONSTANTA:
  - _service = AuditService()

CATATAN:
  - Identitas aktor selalu dari session server.
  - Event yang wajib diisi: `event_type` dan `action`.

----------------------------------------------------------------
FILE: api/routes/registration.py
----------------------------------------------------------------
FUNGSI:
  - Router `/auth` untuk self-registration user melalui dashboard.

ENDPOINT:
  GET  /auth/registration-options
      * Daftar role non-privileged untuk self-registration.
  POST /auth/signup  (status 201)
      * Registrasi user baru.
      * Body: SignupRequest (nama, jabatan, username, nomor_whatsapp,
        password, confirm_password).

KELAS:
  - SignupRequest (Pydantic, extra="forbid")
      Field:
        - nama (Text)
        - jabatan (Text)
        - username
        - nomor_whatsapp (regex ^\+?[0-9][0-9 ()-]{7,24}$)
        - password (SecretStr, min 6)
        - confirm_password (SecretStr, min 6)

CATATAN:
  - Password tidak pernah di-echo dalam error response.
  - Body dibatasi maksimum 8192 byte.
  - Duplikat → 409; validasi → 422; error tak terduga → 503.

----------------------------------------------------------------
FILE: api/routes/nlu_hybrid.py
----------------------------------------------------------------
FUNGSI:
  - Router `/nlu` untuk NLU hybrid (L1–L4).
  - Endpoint canonical (sebelumnya `/openclaw/nlu`).

ENDPOINT:
  POST /nlu/hybrid         → jalankan pipeline, kembalikan NLUResult.
  GET  /nlu/hybrid/health  → status ringkas pipeline.

KELAS:
  - NLUHybridRequest (Pydantic)
      Field: text (1–4000), context (opsional), request_id (opsional).

FUNGSI INTERNAL:
  - _get_pipeline() → singleton NLUPipeline (thread-safe).
  - _require_service_secret(x_service_secret, x_openclaw_secret)
  - _user_id(request)

CATATAN:
  - Header canonical: X-Service-Secret; alias: X-OpenClaw-Secret.
  - Wajib session/JWT dari middleware global.
  - Memanggil `pipeline.resolve_async` agar tidak memblokir event loop.

----------------------------------------------------------------
FILE: api/routes/nlu_metrics.py
----------------------------------------------------------------
FUNGSI:
  - Router observability NLU (additive).

ENDPOINT:
  GET  /nlu/metrics  → snapshot metrics NLU.
  GET  /nlu/health   → status pipeline NLU + gemini_configured.
  POST /nlu/reset    → reset metrics (butuh audit_log.create).

CATATAN:
  - Tidak mengeksekusi transaksi.
  - Tidak menyentuh Google Sheets atau Apps Script.

----------------------------------------------------------------
FILE: api/routes/actions_gateway.py
----------------------------------------------------------------
FUNGSI:
  - Deterministic Action Gateway (canonical route, prefix
    `/actions`).

ENDPOINT:
  POST /actions/invoke    → usulkan action (bisa berhenti di
                            confirmation).
  POST /actions/confirm   → konfirmasi action mutasi yang tertunda.
  GET  /actions/catalog   → daftar action yang tersedia untuk
                            user.

FUNGSI INTERNAL:
  - _require_service_secret(x_service_secret, x_openclaw_secret)
  - _require_actions_enabled()
  - _user_id(request)

KONSTANTA:
  - _executor = ActionExecutor(registry=registry,
                               access_manager=access_manager)

CATATAN:
  - Header canonical: X-Service-Secret; alias: X-OpenClaw-Secret.
  - Identitas aktor selalu dari session server.
  - Wajib session/JWT dari middleware global.

----------------------------------------------------------------
FILE: api/routes/openclaw.py
----------------------------------------------------------------
STATUS: DEPRECATED
FUNGSI:
  - Alias impor untuk `api.routes.nlu_hybrid.router`.
  - Router yang diekspor TIDAK didaftarkan di app.
  - Memunculkan DeprecationWarning.

CATATAN:
  - Pemanggil baru WAJIB memakai `api.routes.nlu_hybrid.router`.

----------------------------------------------------------------
FILE: api/routes/openclaw_actions.py
----------------------------------------------------------------
STATUS: DEPRECATED
FUNGSI:
  - Alias impor untuk `api.routes.actions_gateway.router`.
  - Router yang diekspor TIDAK didaftarkan di app.
  - Memunculkan DeprecationWarning.

CATATAN:
  - Pemanggil baru WAJIB memakai
    `api.routes.actions_gateway.router`.

----------------------------------------------------------------
FILE: api/routes/whatsapp_live.py
----------------------------------------------------------------
FUNGSI:
  - Webhook OpenWA, worker background, dan metrics WhatsApp.
  - Fast-ACK: validasi minimal → enqueue → HTTP 200 cepat.

ENDPOINT:
  POST /whatsapp/webhook   → terima webhook WhatsApp.
  GET  /whatsapp/metrics   → metrik latency & kesehatan webhook.
  GET  /whatsapp/health    → {status: ok}

KONSTANTA:
  - SOURCE_BUILD = "2026-09-23-step2-fast-ack-worker"
  - _WEBHOOK_DEDUP_TTL_SECONDS = 300
  - _WEBHOOK_SHORT_TTL_SECONDS = 120
  - _WORKER_QUEUE_MAX = 256

KOMPONEN:
  - _ensure_worker() / _worker_loop() → thread worker background.
  - _submit_webhook_job(job)
  - _run_webhook_job(job) → proses utama webhook.
  - _is_duplicate_event(event) → dedup berbasis message_id /
    payload hash.
  - _record_accepted(), _latency_summary(values),
    _metrics_snapshot()

INSTANCE:
  - repository = MultiWorksheetRepository()
  - user_service = UserService()
  - client = WhatsAppClient()
  - whatsapp_sender = WhatsAppSender(client=client)
  - onboarding_handler = OnboardingHandler(...)
  - command_handler = WhatsAppCommandHandler(...)
  - webhook = WhatsAppWebhook()

CATATAN:
  - [FIX C-06] `sender_for_recovery` diinisialisasi di luar try
    agar jalur pemulihan GatewayError berfungsi.
  - Menyediakan multi-worksheet repository untuk operasional
    onboarding/CRUD.

================================================================
ALUR MIDDLEWARE & OTORISASI
================================================================

Setiap request ke path non-publik akan melalui:

  AuthenticationSecurityMiddleware (src/security/middleware.py)
        │
        ├─ Validasi Bearer JWT atau X-Session-ID.
        ├─ Cek X-User-ID konsisten dengan session (jika dikirim).
        ├─ Override X-User-ID = session.user_id (legacy).
        ├─ Cek permission via _permission_for(path, method).
        └─ Lanjut ke handler.

Ringkasan permission per module:

  users        → users.read / create / update / disable
  categories   → categories.read / create / update / delete
  units        → units.read / create / update / delete
  penjualan    → penjualan.read / create / update
  invoice      → invoice.read / approve / update / void
  payment      → pembayaran.read / create / update / cancel
  commission   → komisi.read / create / update / cancel
  delivery     → pengiriman.read / create / update / cancel
                 pengiriman.verify (cctv-verification)
  production   → produksi.read / create / update / delete
  reject       → riject.read / create / update / cancel
  audit        → audit_log.read / audit_log.create

Path publik (tidak butuh session):
  /, /health, /openapi.json, /docs, /redoc
  /docs/*, /redoc/*
  /dashboard, /dashboard/*, /dashboard/*.css, /dashboard/*.js
  /auth/login, /auth/signup, /auth/registration-options
  /whatsapp/webhook

================================================================
KONVENSI UMUM
================================================================

1. Respons envelope standar:
      {"ok": bool, "message": str, "data": {...}}
2. Mutasi dilindungi `run_mutation_with_audit` (fail-closed).
3. Identitas aktor selalu dari session server.
4. Header X-User-ID TIDAK dipercaya sebagai credential.
5. Route legacy (openclaw*) hanya re-ekspor dan tidak didaftarkan.
6. Endpoint NLU hybrid dan Action Gateway memerlukan
   X-Service-Secret (alias X-OpenClaw-Secret).
7. Route operasional C (delivery, production) memblokir CREATE
   dan UPDATE langsung; hanya workflow yang diizinkan.
8. Route derivasi (invoice, payment, commission, receivable)
   memakai service yang menghitung dari ledger B, bukan CRUD
   langsung.

================================================================
SELESAI
================================================================
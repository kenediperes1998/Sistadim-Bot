================================================================
TUJUAN
================================================================

Direktori `src/security` menyediakan komponen keamanan tingkat
transport (HTTP middleware) dan kompatibilitas JWT untuk aplikasi
SISTADIM.

Modul di dalamnya:

  1. `middleware.py` — Middleware global FastAPI yang memvalidasi
     session/JWT, menegakkan otorisasi berbasis permission, dan
     mengamankan header X-User-ID dari spoofing.
  2. `jwt.py` — Compatibility shim untuk implementasi JWT
     tunggal yang berada di `src.auth.jwt`.
  3. `__init__.py` — Penanda paket.

Direktori ini BUKAN sumber otoritas autentikasi/otorisasi; semua
keputusan tetap berasal dari `src.auth.runtime` (AuthService +
Authorization). Modul di sini hanya lapisan HTTP security.

================================================================
STRUKTUR DIREKTORI
================================================================

src/security/
├── __init__.py
├── jwt.py
└── middleware.py

================================================================
DETAIL FILE
================================================================

----------------------------------------------------------------
FILE: src/security/__init__.py
----------------------------------------------------------------
FUNGSI:
  - Penanda paket `src.security`.
  - Tidak mengekspor simbol; setiap modul diimpor langsung.

----------------------------------------------------------------
FILE: src/security/jwt.py
----------------------------------------------------------------
FUNGSI:
  - Compatibility shim untuk JWT.
  - Implementasi tunggal JWT berada di `src.auth.jwt`.
  - Modul ini hanya re-ekspor agar import lama tidak putus.

EKSPOR:
  - JWTCodec
  - JWTError
  - JWTExpiredError
  - JWTInvalidSignatureError
  - JWTMalformedError

CATATAN:
  - Tidak ada logika baru di sini; seluruh implementasi ada di
    `src/auth/jwt.py`.
  - Gunakan `from src.auth.jwt import ...` untuk kode baru.

----------------------------------------------------------------
FILE: src/security/middleware.py
----------------------------------------------------------------
FUNGSI:
  - Middleware global FastAPI untuk seluruh endpoint ERP HTTP.
  - Menjadi pintu authentication & authorization utama untuk
    semua request non-publik.
  - Menegakkan prinsip: X-User-ID TIDAK dipercaya sebagai
    credential; identitas aktor selalu dari session server yang
    tervalidasi.

KONSTANTA:
  - _PUBLIC_EXACT
      Set path yang TIDAK memerlukan session:
        "/", "/health", "/openapi.json", "/docs", "/redoc",
        "/dashboard", "/dashboard/", "/dashboard/index.html",
        "/dashboard/styles.css", "/dashboard/tailwind.css",
        "/dashboard/data.js", "/dashboard/app.js"

  - _PUBLIC_PREFIXES
        ("/docs/", "/redoc/")

  - _PUBLIC_AUTH
        ("/auth/login", "/auth/signup",
         "/auth/registration-options")

  - _PUBLIC_WEBHOOKS
        ("/whatsapp/webhook",)

FUNGSI:
  - _permission_for(path, method) -> str | None
      Memetakan endpoint → permission code canonical.
      Pemetaan per module:
        users      → users.read / create / update / disable
                     (POST .../approve → users.update)
        categories → categories.read / create / update / delete
        units      → units.read / create / update / delete
        penjualan  → penjualan.read / create / update
        invoice    → invoice.read / approve (POST) /
                     update (PUT) / void (DELETE)
        payment    → pembayaran.read / create / update / cancel
        commission → komisi.read / create / update / cancel
        delivery   → pengiriman.read / create / update / cancel,
                     pengiriman.verify (POST cctv-verification)
        production → produksi.read / create / update / delete
        reject     → riject.read / create / update / cancel
        audit      → audit_log.read (GET) /
                     audit_log.create (POST)
      Return None jika endpoint tidak dipetakan.

  - _is_public(path) -> bool
      True jika path termasuk publik (exact, prefix, auth,
      webhook) atau berakhir dengan "/health".

  - _request_scope(request) -> dict | None
      Mengambil triple scope dari query param:
        scope_type, scope_key, scope_value.
      Jika salah satu diisi tapi tidak lengkap → raise
      ValueError.

KELAS:
  - AuthenticationSecurityMiddleware(BaseHTTPMiddleware)
      Mengimplementasikan `dispatch(request, call_next)`:
        1. Jika path publik → lanjut tanpa cek.
        2. Ekstrak token dari header Authorization (Bearer)
           atau X-Session-ID.
        3. Validasi via `auth_service.validate_token` /
           `validate_session`.
        4. Jika session None → HTTP 401 dengan body:
             {"ok": false, "error": "Session/JWT wajib dan
              harus valid."}
        5. Jika header X-User-ID dikirim DAN != session.user_id
           → HTTP 403 dengan body:
             {"ok": false, "error": "X-User-ID tidak sesuai
              dengan identitas session."}
        6. Override header X-User-ID dengan session.user_id
           (agar route legacy tetap aman).
        7. Simpan `request.state.session` dan
           `request.state.user_id`.
        8. Panggil `_permission_for(path, method)`.
        9. Jika ada permission → evaluasi via
           `authorization.check(user_id, permission, scope)`.
           - ValueError (scope tidak lengkap) → HTTP 400.
           - PermissionError → HTTP 403.
       10. Lanjut ke handler.

INSTANCE GLOBAL:
  - Mengimpor `auth_service` dan `authorization` dari
    `src.auth.runtime` (singleton runtime).

ATURAN KEAMANAN:
  1. X-User-ID tidak pernah dipercaya sebagai credential.
  2. X-User-ID yang tidak konsisten dengan session ditolak 403.
  3. X-User-ID selalu di-override dengan session.user_id sebelum
     handler dipanggil (kompatibilitas route legacy).
  4. Authorization dijalankan di middleware SEBELUM handler,
     sehingga tidak ada handler yang dapat dieksekusi tanpa
     permission yang tepat.
  5. Scope dinamis (query param) harus lengkap; jika tidak,
     ditolak sebagai 400.
  6. Path publik didefinisikan secara eksplisit; semua path lain
     wajib session valid.

ALUR MIDDLEWARE
---------------

  Client HTTP
      │
      ▼
  AuthenticationSecurityMiddleware.dispatch
      │
      ├─ Path publik? ── ya ──► call_next
      │
      ├─ Token Bearer / X-Session-ID
      │       │
      │       ├─ Valid → session, user_id
      │       └─ Invalid → 401
      │
      ├─ X-User-ID konsisten?
      │       └─ Tidak → 403
      │
      ├─ Override X-User-ID = session.user_id
      │
      ├─ Permission mapping (path, method)
      │       │
      │       ├─ Ada → authorization.check
      │       │       ├─ OK → call_next
      │       │       ├─ Scope error → 400
      │       │       └─ PermissionError → 403
      │       │
      │       └─ Tidak ada → call_next
      │
      ▼
  Route handler

CONTOH PERMISSION MAPPING
-------------------------

  Request: GET /users/
  Method:  GET
  Module:  users
  Permission: users.read

  Request: POST /users/USR0001/approve
  Method:  POST
  Path ends with "/approve"
  Permission: users.update

  Request: POST /invoice/process
  Method:  POST
  Module:  invoice
  Permission: invoice.approve

  Request: POST /delivery/ABC/cctv-verification
  Method:  POST
  Path has "cctv-verification"
  Permission: pengiriman.verify

  Request: POST /audit/events
  Method:  POST
  Module:  audit
  Permission: audit_log.create

CATATAN PENTING
---------------

1. Middleware ini adalah satu-satunya tempat yang menegakkan
   session/JWT di level HTTP. Route tidak perlu lagi
   memvalidasi session secara manual kecuali untuk kasus khusus.
2. Route tetap dapat menambahkan dependency
   `require_permission(code)` untuk dokumentasi dan penegakan
   berlapis; keduanya konsisten.
3. Identitas aktor (user_id) selalu berasal dari session server,
   bukan dari header X-User-ID.
4. Field publik didefinisikan eksplisit; default adalah
   "butuh autentikasi".
5. Permission mapping di middleware ini bersifat ringan dan
   tidak menangani scope dinamis yang kompleks; scope
   spesifik per route ditangani oleh `require_permission(...)`
   dengan `scope_resolver`, atau oleh
   `api.dependencies.scope.assert_b_sheet`/`assert_c_sheet`.
6. Middleware ini tidak mengubah response body; hanya
   menghasilkan HTTP 400/401/403 dengan body JSON
   `{"ok": false, "error": "..."}` pada penolakan.

================================================================
HUBUNGAN DENGAN MODUL LAIN
================================================================

  src/security/middleware.py
      │
      ├── src.auth.runtime
      │     ├── auth_service       (validasi session/JWT)
      │     └── authorization      (cek permission + scope)
      │
      ├── src.auth.jwt             (via src/security/jwt.py)
      │
      └── src.config.settings      (tidak langsung, via runtime)

  src/security/jwt.py
      └── src.auth.jwt             (implementasi canonical)

================================================================
CATATAN UMUM
================================================================

1. Direktori ini adalah lapisan HTTP security, bukan sumber
   otoritas autentikasi/otorisasi.
2. Semua keputusan ALLOW/DENY berasal dari
   `src.auth.authorization.Authorization` dan
   `src.auth.auth_service.AuthService`.
3. X-User-ID tidak pernah dipercaya sebagai credential.
4. Path publik didefinisikan eksplisit dan minimal.
5. Permission mapping di middleware bersifat canonical; ubah
   di sini jika endpoint baru memerlukan permission baru.
6. `src/security/jwt.py` hanya untuk kompatibilitas; gunakan
   `src/auth/jwt.py` untuk kode baru.

================================================================
SELESAI
================================================================
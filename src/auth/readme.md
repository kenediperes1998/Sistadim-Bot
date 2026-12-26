================================================================
TUJUAN
================================================================

Direktori `src/auth` menyediakan seluruh komponen autentikasi,
otorisasi, session, dan RBAC untuk aplikasi SISTADIM.

Modul ini menjadi satu-satunya sumber kebenaran (single source of
truth) untuk:
  - Hashing & verifikasi password.
  - Autentikasi user (username/password dan WhatsApp).
  - Manajemen session (JWT HS256 + session server-side).
  - Otorisasi berbasis role, permission, dan scope.
  - Cache identity, permission, dan role.
  - Pembacaan parameter keamanan dari worksheet `dB_setting`.
  - Dependency FastAPI untuk validasi session dan permission.

Rantai otorisasi canonical:
  User → dB_user_role → dB_role → dB_role_permission → dB_permission
                              ↓
                       dB_user_scope (opsional)

================================================================
STRUKTUR DIREKTORI
================================================================

src/auth/
├── __init__.py
├── access.py
├── authentication.py
├── authorization.py
├── auth_service.py
├── dependencies.py
├── identity_cache.py
├── jwt.py
├── password.py
├── rbac.py
├── runtime.py
├── scope.py
├── session.py
└── settings_loader.py

================================================================
DETAIL FILE
================================================================

----------------------------------------------------------------
FILE: src/auth/__init__.py
----------------------------------------------------------------
FUNGSI:
  - Mengekspor simbol publik paket `src.auth`.

EKSPOR:
  - PasswordHasher
  - Authentication
  - Session, SessionManager
  - AuthService
  - Authorization
  - AuthorizationDependency
  - current_session, require_permission
  - JWTCodec, JWTError, JWTExpiredError

CATATAN:
  - Import melalui `src.auth` akan memuat seluruh modul inti auth,
    kecuali yang bersifat lazy (mis. runtime singleton).

----------------------------------------------------------------
FILE: src/auth/password.py
----------------------------------------------------------------
FUNGSI:
  - Utility hashing dan verifikasi password menggunakan
    PBKDF2-HMAC-SHA256.

KELAS:
  - PasswordHasher
      Konstanta:
        - ALGORITHM = "pbkdf2_sha256"
        - ITERATIONS = 310_000
        - SALT_LENGTH = 32
        - DEFAULT_MIN_LENGTH = 6

      Method:
        - hash_password(password) -> str
            Format:
              pbkdf2_sha256$<iterations>$<salt_hex>$<dk_hex>
        - verify_password(password, encoded) -> bool
            Menggunakan hmac.compare_digest (anti timing attack).
        - needs_rehash(encoded) -> bool
            True jika hash kosong, algoritma berbeda, atau iterasi
            berbeda dari standar.
        - validate_strength(password, min_length=None) -> None
            Validasi: string, tidak kosong, min 6 karakter setelah
            normalisasi NFKC, tidak diawali/diakhiri spasi.

CATATAN:
  - Kompatibel dengan kolom `dB_users.password_hash` (Spreadsheet A).
  - Rehash transparan dipanggil oleh `Authentication.authenticate`.

----------------------------------------------------------------
FILE: src/auth/authentication.py
----------------------------------------------------------------
FUNGSI:
  - Autentikator user terhadap worksheet `dB_users` (Spreadsheet A).

KELAS:
  - Authentication
      Constructor:
        Authentication(user_repository=None, settings=None)

      Method:
        - authenticate(username, password) -> dict | None
            Alur:
              1. Validasi input string.
              2. Lookup dB_users WHERE username.
              3. Jika tidak ada → dummy verify (anti timing attack).
              4. Cek status AKTIF/ACTIVE.
              5. Cek locked_until > now.
              6. Verify password via PasswordHasher.
              7. Jika gagal → _register_failed_attempt.
              8. Jika berhasil → reset failed_login_count,
                 reset locked_until, update last_login_at,
                 rehash jika perlu.

        - authenticate_by_whatsapp(nomor_whatsapp) -> dict | None
            Auto-login via nomor WhatsApp terverifikasi:
              1. Normalisasi nomor.
              2. Lookup dB_users WHERE nomor_whatsapp.
              3. Wajib 1 baris (ambiguitas = gagal).
              4. Cek status AKTIF dan tidak locked.
              5. Update last_login_at (password_hash tidak disentuh).

        - authenticate_or_raise(username, password) -> dict
            Raise PermissionError jika gagal.

        - authenticate_by_whatsapp_or_raise(nomor_whatsapp) -> dict
            Raise PermissionError jika gagal.

        - get_user(user_id) -> dict | None

      Fungsi internal:
        - _register_failed_attempt(user)
            failed_login_count += 1
            Jika >= MAX_LOGIN_FAILED → set locked_until.

KONSTANTA:
  - _ACTIVE_STATUSES = {AKTIF, ACTIVE}
  - _BLOCKED_STATUSES = {NONAKTIF, INACTIVE, LOCKED, SUSPENDED, BANNED}
  - _DUMMY_PASSWORD_HASH

CATATAN:
  - Nomor WhatsApp = identitas terverifikasi (bukan password).
  - Update status login gagal harus tersimpan, kalau tidak → RuntimeError.

----------------------------------------------------------------
FILE: src/auth/session.py
----------------------------------------------------------------
FUNGSI:
  - Manajemen session runtime dengan JWT HS256 dan session server-side.

KELAS:
  - Session (dataclass, frozen)
      Atribut: session_id, user_id, username, role_id,
               created_at, expires_at, sender, token.
      Properti: is_expired.

  - SessionManager
      Konstanta: _MAX_REVOKED = 10_000.

      Constructor:
        SessionManager(ttl_seconds=None, jwt_codec=None, settings=None)

      Method:
        - create(user, sender=None) -> Session
            - session_id = secrets.token_urlsafe(32).
            - token = JWTCodec.encode({jti, sub, usr}).
            - Jika sender sudah punya session → revoke session lama.
        - get(session_id) -> Session | None
            Validasi: tidak revoked, tidak expired, jwt.decode
            berhasil, claims.jti == session_id, claims.sub == user_id.
        - get_by_token(token) -> Session | None
            Decode token, cari session, cek token cocok byte-per-byte.
        - get_by_sender(sender) -> Session | None
        - bind_sender(sender, session_id) -> bool
        - revoke(session_id) -> bool
        - revoke_by_user(user_id) -> int
        - active_count() -> int

CATATAN:
  - Satu sender hanya boleh punya SATU session aktif.
  - Revoked set dibatasi untuk mencegah memory leak.
  - Thread-safe via RLock.

----------------------------------------------------------------
FILE: src/auth/jwt.py
----------------------------------------------------------------
FUNGSI:
  - Implementasi JWT HS256 internal untuk server-side session.

KELAS:
  - JWTCodec
      Konstanta:
        - ALGORITHM = "HS256"
      Constructor:
        JWTCodec(secret=None, algorithm=None, expires_in=None)
          - Secret wajib >= 32 karakter.
          - Algoritma wajib HS256.
      Method:
        - encode(payload) -> str
            Payload wajib memiliki `sub` dan `jti`.
            Otomatis menambahkan `iat` dan `exp`.
        - decode(token, verify_exp=True) -> dict
            Validasi signature, algoritma, `sub`, `jti`, `exp`.

  - JWTError(Exception)
  - JWTExpiredError(JWTError)
  - JWTInvalidSignatureError(JWTError)
  - JWTMalformedError(JWTError)

CATATAN:
  - Konfigurasi secret & expiry diambil dari `src.config.settings`.

----------------------------------------------------------------
FILE: src/auth/authorization.py
----------------------------------------------------------------
FUNGSI:
  - Evaluator otorisasi berbasis Spreadsheet A.
  - Rantai: user → user_role → role → role_permission → permission.
  - Mendukung scope opsional dari dB_user_scope.

KELAS:
  - Authorization
      Constructor:
        Authorization()

      Method:
        - can(user_id, permission_code, scope=None) -> bool
        - check(user_id, permission_code, scope=None) -> None
            Raise PermissionError jika tidak diizinkan.
        - permissions_for(user_id) -> list[dict]
        - permission_codes(user_id) -> list[str]
        - roles_for(user_id) -> list[dict]
        - roles(user_id) -> list[dict]
        - invalidate(user_id=None)
            Buang cache read-only (semua atau per-user).

      Fungsi internal:
        - _find_cached(table, repo, filters, user_key=None)
            Read-through cache TTL (default 120s), max 4096 entry.
        - _has_permission(user_id, permission_code)
            Return (granted, scope_required).
        - _scope_match(user_id, scope_type, scope_key, scope_value)

FUNGSI MODUL:
  - active(value) -> bool
  - in_window(start, end) -> bool

KONSTANTA:
  - _ACTIVE_FLAGS = {AKTIF, ACTIVE, 1, TRUE, YA, YES, Y}
  - _READ_CACHE_TTL_SECONDS (default 120)
  - _READ_CACHE_MAX = 4096

CATATAN:
  - Role dengan full_access = TRUE → short-circuit GRANTED.
  - Scope_required = TRUE → wajib ada baris dB_user_scope yang cocok.
  - Cache di-invalidate oleh service user/role/permission.

----------------------------------------------------------------
FILE: src/auth/scope.py
----------------------------------------------------------------
FUNGSI:
  - Evaluator scope authorization user terhadap dB_user_scope.

KELAS:
  - ScopeAuthorization
      Constructor:
        ScopeAuthorization(user_scope_repository=None)

      Method:
        - get_user_scopes(user_id) -> list[dict]
        - has_scope(user_id, scope_key, scope_value) -> bool
        - get_scope_values(user_id, scope_key) -> list[str]
        - check_scope(user_id, scope_key, scope_value) -> None
            Raise PermissionError jika tidak dimiliki.

      Fungsi internal:
        - _validate_user(user_id)
        - _is_active(status) -> bool

CATATAN:
  - Hanya scope dengan status AKTIF yang dianggap berlaku.

----------------------------------------------------------------
FILE: src/auth/access.py
----------------------------------------------------------------
FUNGSI:
  - Facade canonical untuk authorization User → Role → Permission →
    Scope.

KELAS:
  - AccessManager
      Constructor:
        AccessManager(authorization=None, scope_authorization=None)
          - Lazy import `authorization` dari runtime jika None.

      Method:
        - can(user_id, permission_code, scope=None) -> bool
        - require(user_id, permission_code, scope=None) -> None
        - can_with_scope(user_id, permission_code,
                         scope_type, scope_key, scope_value) -> bool
        - require_with_scope(user_id, permission_code,
                             scope_type, scope_key, scope_value) -> None

CATATAN:
  - Keputusan ALLOW/DENY tetap berasal dari `Authorization` canonical.
  - `scope_authorization` disediakan untuk kompatibilitas.

----------------------------------------------------------------
FILE: src/auth/rbac.py
----------------------------------------------------------------
FUNGSI:
  - Facade RBAC untuk kompatibilitas.
  - Keputusan tetap berasal dari `Authorization` canonical.

KELAS:
  - PermissionCheck (dataclass, frozen)
      Atribut: allowed, reason.

  - RBAC
      Constructor:
        RBAC(authorization=None)
          - Lazy import `authorization` dari runtime jika None.

      Method:
        - allowed(user_id, permission_code, scope=None) -> bool
        - require(user_id, permission_code, scope=None) -> None
        - check(user_id, permission_code, scope=None) -> PermissionCheck
        - is_active_user(user) -> bool
        - invalidate(user_id=None)

VARIABEL MODUL:
  - rbac = RBAC()

KONSTANTA:
  - _ACTIVE_FLAGS = {AKTIF, ACTIVE, 1, TRUE, YA, YES, Y}

CATATAN:
  - Digunakan oleh handler WhatsApp untuk cek status user aktif.

----------------------------------------------------------------
FILE: src/auth/auth_service.py
----------------------------------------------------------------
FUNGSI:
  - Satu entry point untuk authentication + session lifecycle.

KELAS:
  - AuthService
      Constructor:
        AuthService(authentication=None, sessions=None, settings=None)

      Method:
        - login(username, password, sender=None) -> dict
            {user, session}
        - login_by_whatsapp(nomor_whatsapp, sender=None) -> dict
            {user, session}
        - logout(session_id) -> bool
        - logout_all(user_id) -> int
        - validate_session(session_id) -> Session | None
        - validate_token(token) -> Session | None
        - get_session_by_sender(sender) -> Session | None
        - get_user(user_id) -> dict | None

CATATAN:
  - `login_by_whatsapp` akan reuse session yang sudah ada untuk
    sender yang sama.

----------------------------------------------------------------
FILE: src/auth/dependencies.py
----------------------------------------------------------------
FUNGSI:
  - Dependency FastAPI untuk validasi session dan permission.

FUNGSI:
  - _bearer_token(authorization_header) -> str | None
  - current_session(authorization_header, x_session_id) -> Session
      Prioritas: Bearer JWT > X-Session-ID.
      Raise HTTPException 401 jika tidak valid.
  - require_permission(permission_code, scope=None,
                       scope_resolver=None) -> Callable
      Factory dependency:
        1. Validasi session via `current_session`.
        2. Evaluasi scope target.
        3. `Authorization.check` → 403 jika ditolak.

KELAS:
  - AuthorizationDependency
      Constructor:
        AuthorizationDependency(authorization=None)
      Method:
        - require(user_id, permission_code, scope=None) -> None
        - allowed(user_id, permission_code, scope=None) -> bool

VARIABEL MODUL:
  - _sessions: AuthService (dari runtime)
  - _authz: Authorization (dari runtime)

CATATAN:
  - `require_permission` adalah dependency canonical untuk semua
    route FastAPI yang butuh otorisasi.

----------------------------------------------------------------
FILE: src/auth/identity_cache.py
----------------------------------------------------------------
FUNGSI:
  - Cache untuk identity/role/permission.
  - Mengurangi traffic READ ke Sheets API / database.

KELAS:
  - IdentityCache
      Constructor:
        IdentityCache(ttl_seconds=_DEFAULT_TTL)
      Method:
        - enabled() -> bool
        - get(namespace, *parts) -> Any | None
        - set(namespace, *parts, value) -> None
        - get_or_set(namespace, *parts, factory) -> Any
        - invalidate(namespace, *parts) -> None
        - invalidate_namespace(namespace) -> int
        - clear() -> None
        - stats() -> dict

  - RedisIdentityCache
      Constructor:
        RedisIdentityCache(ttl_seconds=300)
          - Membungkus IdentityCache (L1) + Redis (L2).

      Method sinkron (worker thread):
        - get(namespace, *parts) -> Any | None
        - set(namespace, *parts, value) -> None
        - get_or_set(namespace, *parts, factory) -> Any
        - invalidate(namespace, *parts) -> None
        - invalidate_namespace(namespace) -> int
        - clear() -> None
        - stats() -> dict

      Method async (loop FastAPI):
        - get_async(namespace, *parts) -> Any | None
        - set_async(namespace, *parts, value) -> None
        - invalidate_async(namespace, *parts) -> None

KONSTANTA:
  - _DEFAULT_TTL (default 300s, env: IDENTITY_CACHE_TTL_SECONDS)
  - NS_IDENTITY, NS_PERMISSION, NS_ROLE, NS_USER_BY_PHONE

CATATAN:
  - Key canonical: "<redis_prefix>:auth:<namespace>:<parts>".
  - Versi async wajib dipakai dari dalam event loop FastAPI.

----------------------------------------------------------------
FILE: src/auth/settings_loader.py
----------------------------------------------------------------
FUNGSI:
  - Membaca parameter keamanan dari worksheet `dB_setting`
    (Spreadsheet A).

KELAS:
  - SecuritySettings
      Konstanta:
        - _CACHE_TTL_SECONDS = 60
        - _DEFAULTS = {MAX_LOGIN_FAILED: 5,
                       SESSION_TIMEOUT_MIN: 60,
                       LOCK_DURATION_MIN: 15}

      Constructor:
        SecuritySettings(repository=None)

      Method:
        - max_login_failed() -> int
        - session_timeout_minutes() -> int
        - session_timeout_seconds() -> int
        - lock_duration_minutes() -> int
        - invalidate() -> None

      Fungsi internal:
        - _int(key, minimum=0) -> int
        - _get(key) -> Any
        - _load_snapshot() -> dict

VARIABEL MODUL:
  - security_settings = SecuritySettings()

KONSTANTA:
  - _ACTIVE_FLAGS = {Y, YA, YES, 1, TRUE, AKTIF}

CATATAN:
  - Hanya baris dengan `is_active` = Y/YA/YES/1/TRUE/AKTIF yang
    diperhitungkan.
  - Fallback ke default jika nilai tidak valid atau tidak ditemukan.
  - Cache 60 detik untuk menghindari hit berulang.

----------------------------------------------------------------
FILE: src/auth/runtime.py
----------------------------------------------------------------
FUNGSI:
  - Singleton runtime untuk seluruh komponen autentikasi/otorisasi.
  - Menyediakan helper cache identity (sync & async).

INSTANCE SINGLETON:
  - authentication = Authentication()
  - session_manager = SessionManager(ttl_seconds=jwt_expire_minutes*60)
  - auth_service = AuthService(authentication, sessions=session_manager)
  - authorization = Authorization()
  - access_manager = AccessManager(authorization=authorization)
  - identity_cache = RedisIdentityCache()

FUNGSI HELPER (sync):
  - cached_identity(user_id)
  - set_identity(user_id, identity)
  - invalidate_identity(user_id)
  - invalidate_identity_by_phone(phone)

FUNGSI HELPER (async):
  - cached_identity_async(user_id)
  - set_identity_async(user_id, identity)
  - invalidate_identity_async(user_id)

CATATAN:
  - Versi sync HANYA boleh dipanggil dari worker thread (bukan
    event loop FastAPI).
  - Versi async aman dipanggil dari event loop FastAPI.
  - `invalidate_identity` juga memanggil `Authorization.invalidate`.

================================================================
ALUR AUTENTIKASI & OTORISASI
================================================================

AUTENTIKASI (LOGIN)
-------------------
1. Client mengirim username + password via POST /auth/login.
2. `AuthService.login` memanggil `Authentication.authenticate_or_raise`.
3. `Authentication.authenticate` memverifikasi password via
   PasswordHasher dan mengembalikan user dict.
4. `AuthService.login` membuat session via SessionManager.create.
5. Session mengembalikan session_id + token (JWT HS256).

AUTENTIKASI (WHATSAPP)
----------------------
1. Webhook WhatsApp memanggil `resolve_identity_phone`.
2. `AuthService.login_by_whatsapp` memanggil
   `Authentication.authenticate_by_whatsapp_or_raise`.
3. Nomor WhatsApp dianggap identitas terverifikasi.
4. Session dibuat / direuse untuk sender yang sama.

OTORISASI (REQUEST FASTAPI)
---------------------------
1. Middleware `AuthenticationSecurityMiddleware` mengekstrak
   Bearer JWT atau X-Session-ID.
2. Middleware memvalidasi session via `AuthService.validate_token` /
   `validate_session`.
3. Middleware menyimpan session dan user_id di request.state.
4. Route FastAPI dapat memakai dependency `require_permission(code)`
   untuk memvalidasi permission + scope.
5. `Authorization.check` mengevaluasi rantai RBAC dan scope.

================================================================
CATATAN UMUM
================================================================

1. `Authorization` adalah satu-satunya otoritas evaluasi RBAC.
2. `AccessManager` dan `RBAC` adalah facade kompatibilitas.
3. `Session` mengikat user + sender; satu sender satu session aktif.
4. `JWTCodec` wajib HS256 dan secret >= 32 karakter.
5. `PasswordHasher` menggunakan PBKDF2-HMAC-SHA256, 310.000 iterasi.
6. `IdentityCache` mencegah READ berulang ke gateway/RBAC.
7. `RedisIdentityCache` menyediakan versi async untuk event loop.
8. `SecuritySettings` membaca parameter keamanan dari dB_setting.
9. `runtime.py` adalah satu-satunya tempat instance singleton
   dibuat; modul lain harus mengimpor dari sini.
10. Jangan memanggil helper cache versi sync dari dalam event loop
    FastAPI; gunakan varian async.

================================================================
SELESAI
================================================================
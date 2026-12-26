================================================================
TUJUAN
================================================================

Direktori `src/permissions` menyediakan komponen evaluasi hak akses
(access control) berbasis relasi user-role-permission, serta service
CRUD sederhana untuk role dan permission.

Modul di dalamnya:

  1. access_control.py    — evaluator authorization berbasis relasi
                            user → user_role → role → role_permission
                            → permission.
  2. permission_service.py — service CRUD untuk permission.
  3. role_service.py      — service CRUD untuk role.

Direktori ini BUKAN sumber otoritas canonical. Sumber otoritas
otorisasi di runtime adalah `src.auth.authorization.Authorization`
dan `src.auth.access.AccessManager`. Modul di `src.permissions`
digunakan sebagai:

  - Referensi alternatif evaluasi RBAC (mis. untuk tool/CLI).
  - Service CRUD yang dipanggil langsung lewat repository.

================================================================
STRUKTUR DIREKTORI
================================================================

src/permissions/
├── __init__.py
├── access_control.py
├── permission_service.py
└── role_service.py

================================================================
DETAIL FILE
================================================================

----------------------------------------------------------------
FILE: src/permissions/__init__.py
----------------------------------------------------------------
FUNGSI:
  - Penanda paket `src.permissions`.
  - Mengekspor `AccessControl` sebagai API publik utama.

EKSPOR:
  - AccessControl

CATATAN:
  - `permission_service` dan `role_service` diimpor langsung dari
    modulnya masing-masing.

----------------------------------------------------------------
FILE: src/permissions/access_control.py
----------------------------------------------------------------
FUNGSI:
  - Evaluator authorization berbasis relasi user-role-permission.
  - Hanya mengevaluasi hak akses; tidak menyimpan apa pun.
  - Repository tetap bertanggung jawab atas operasi penyimpanan.

KELAS:
  - AccessControl
      Konstanta:
        - _ACTIVE = "AKTIF"
        - _ENABLED = {AKTIF, ACTIVE, 1, TRUE, YA, YES, Y}

      Constructor:
        AccessControl(
          user_role_repository=None,
          role_permission_repository=None,
          permission_repository=None,
          role_repository=None,
        )
          - Semua repository bersifat lazy; dibuat saat pertama
            diakses jika tidak diberikan.

      Properti (lazy):
        - user_role_repository
        - role_permission_repository
        - permission_repository
        - role_repository

      Method publik:
        - has_permission(user_id, permission_code) -> bool
            Alur:
              1. Validasi input (user_id, permission_code).
              2. Lookup permission via permission_repository.get_by_code.
              3. Cek status permission AKTIF.
              4. Ambil permission_id.
              5. Iterasi user_roles:
                 - Wajib status AKTIF.
                 - Ambil role_id.
                 - Lookup role via role_repository.get_by_id.
                 - Jika role.full_access = AKTIF/TRUE/1/YA → GRANTED.
                 - Iterasi role_permissions, cek permission_id match.
              6. Return True/False.

        - require_permission(user_id, permission_code) -> None
            Raise PermissionError jika tidak punya.

        - get_user_permissions(user_id) -> list[dict]
            Kumpulkan semua permission aktif yang dimiliki user
            (via role_permission atau full_access).

        - get_user_permission_codes(user_id) -> list[str]
            Sama seperti di atas, tetapi mengembalikan kode saja.

        - get_user_roles(user_id) -> list[dict]
            Ambil semua user_role aktif (unique role_id).

      Fungsi internal:
        - _validate_input(value, field_name) (staticmethod)
        - _is_active(status) (classmethod)
        - _is_enabled(value) (classmethod)

CATATAN:
  - Rantai evaluasi sama dengan `src.auth.authorization.Authorization`,
    tetapi modul ini tidak memiliki cache dan tidak menggunakan
    scope (dB_user_scope).
  - Untuk otorisasi runtime canonical, gunakan
    `src.auth.access.AccessManager` / `src.auth.authorization.Authorization`.

----------------------------------------------------------------
FILE: src/permissions/permission_service.py
----------------------------------------------------------------
FUNGSI:
  - Service CRUD sederhana untuk permission (dB_permission).

KELAS:
  - PermissionService
      Constructor:
        PermissionService(repository=None)
          - Repository default: PermissionRepository.

      Method:
        - list() -> list[dict]
            Mengambil seluruh permission.
        - get(permission_id) -> dict | None
            Ambil permission berdasarkan ID.
        - by_code(code) -> dict | None
            Ambil permission berdasarkan permission_code.
        - create(data) -> dict
            Buat permission baru.
        - update(permission_id, data) -> dict
            Perbarui permission.
        - delete(permission_id) -> None
            Hapus permission.

CATATAN:
  - Service ini tidak melakukan validasi bisnis tambahan;
    validasi dilakukan di repository / pemanggil.
  - Tidak meng-invalidate cache RBAC secara eksplisit; jika
    dipanggil dari jalur yang mengubah RBAC, pastikan pemanggil
    memanggil `authorization.invalidate()` atau memakai
    `src.services.permission_service` yang sudah menangani
    invalidasi cache.

----------------------------------------------------------------
FILE: src/permissions/role_service.py
----------------------------------------------------------------
FUNGSI:
  - Service CRUD sederhana untuk role (dB_role).

KELAS:
  - RoleService
      Constructor:
        RoleService(repository=None)
          - Repository default: RoleRepository.

      Method:
        - list() -> list[dict]
            Mengambil seluruh role.
        - get(role_id) -> dict | None
            Ambil role berdasarkan ID.
        - create(data) -> dict
            Buat role baru.
        - update(role_id, data) -> dict
            Perbarui role.
        - delete(role_id) -> None
            Hapus role.

CATATAN:
  - Sama seperti PermissionService: tidak menangani invalidasi
    cache RBAC.
  - Untuk invalidasi cache, gunakan
    `src.services.role_service.RoleService` yang sudah
    menangani invalidasi.

================================================================
HUBUNGAN DENGAN MODUL LAIN
================================================================

  src/permissions                    src/auth
  ─────────────────                  ─────────
  AccessControl          ≈           Authorization
  PermissionService      ↔           PermissionRepository
  RoleService            ↔           RoleRepository
  -                      ↔           AccessManager (canonical)

  src/services
  ────────────
  src.services.permission_service.PermissionService
      (versi canonical dengan invalidasi cache RBAC)
  src.services.role_service.RoleService
      (versi canonical dengan invalidasi cache RBAC)

CATATAN:
  - Modul di `src.permissions` bersifat legacy/fungsional.
  - Jalur canonical untuk otorisasi adalah
    `src.auth.authorization.Authorization` (dipanggil melalui
    `AccessManager`).
  - Jalur canonical untuk CRUD permission/role adalah
    `src.services.permission_service` dan
    `src.services.role_service` yang sudah menangani cache RBAC.

================================================================
CATATAN UMUM
================================================================

1. `src/permissions` menyediakan evaluator RBAC alternatif dan
   service CRUD sederhana.
2. Modul ini TIDAK mengimplementasikan scope (dB_user_scope);
   scope hanya ada di `Authorization` canonical.
3. Modul ini TIDAK memiliki cache internal; cache RBAC canonical
   ada di `Authorization`.
4. Modul ini TIDAK meng-invalidate cache RBAC; pastikan pemanggil
   yang mengubah role/permission memanggil
   `authorization.invalidate()` atau memakai service canonical.
5. Untuk evaluasi otorisasi runtime (FastAPI/WhatsApp), gunakan
   `AccessManager` yang membungkus `Authorization`.
6. Untuk CRUD permission/role dari API, gunakan
   `src.services.*_service` canonical.

================================================================
SELESAI
================================================================
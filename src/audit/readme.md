================================================================
TUJUAN
================================================================

Direktori `src/audit` menyediakan komponen untuk pencatatan audit trail
(audit log) pada aplikasi SISTADIM.

Audit log mencatat event penting terkait autentikasi, otorisasi, dan
perubahan entity (mutasi data) ke worksheet `audit` (dB_audit_log pada
Spreadsheet A). Modul ini bersifat fail-closed: jika pencatatan audit
gagal, maka operasi bisnis dianggap gagal (lihat juga
`src/services/mutation_audit.py`).

Komponen di direktori ini bersifat generik dan dapat digunakan oleh
berbagai service (user, role, permission, dll.) untuk mencatat jejak
aktivitas.

================================================================
STRUKTUR DIREKTORI
================================================================

src/audit/
├── __init__.py
├── audit_event.py
├── audit_logger.py
└── audit_service.py

================================================================
DETAIL FILE
================================================================

----------------------------------------------------------------
FILE: src/audit/__init__.py
----------------------------------------------------------------
FUNGSI:
  - Penanda paket `src.audit`.
  - Tidak berisi logika bisnis.

----------------------------------------------------------------
FILE: src/audit/audit_event.py
----------------------------------------------------------------
FUNGSI:
  - Mendefinisikan struktur data `AuditEvent` sebagai representasi
    satu entri audit log.
  - Menyediakan konversi ke dictionary.

KELAS:
  - AuditEvent (dataclass)
      Atribut:
        - event_type: str
        - actor_id: str = ""
        - action: str = ""
        - resource: str = ""
        - status: str = "SUCCESS"
        - metadata: dict[str, Any] | None = None
        - timestamp: str = ""

      Method:
        - __post_init__(): mengisi timestamp otomatis dengan waktu UTC
          jika belum diisi.
        - to_dict(): mengembalikan representasi dict dari event.

CATATAN:
  - `AuditEvent` adalah model ringan yang dapat digunakan oleh
    `AuditLogger` atau komponen lain yang membutuhkan struktur event
    audit yang konsisten.
  - Tidak ada dependensi ke database atau repository.

----------------------------------------------------------------
FILE: src/audit/audit_logger.py
----------------------------------------------------------------
FUNGSI:
  - Menyediakan `AuditLogger` sederhana untuk mengirim event audit
    ke sink yang dapat dikonfigurasi (mis. fungsi, list, atau
    handler lain).

KELAS:
  - AuditLogger
      Constructor:
        AuditLogger(sink=None)
          - `sink`: callable opsional yang menerima dictionary event.
      Method:
        - log(event: AuditEvent) -> dict
            * Mengubah event menjadi dict.
            * Jika `sink` disediakan, memanggil `sink(data)`.
            * Mengembalikan data dict.

CATATAN:
  - `AuditLogger` tidak menulis ke database; ia hanya meneruskan
    event ke sink yang diberikan.
  - Untuk pencatatan ke worksheet `audit`, gunakan `AuditService`
    di file `audit_service.py`.

----------------------------------------------------------------
FILE: src/audit/audit_service.py
----------------------------------------------------------------
FUNGSI:
  - Service utama untuk mencatat audit trail ke worksheet `audit`
    (dB_audit_log) melalui repository.

KELAS:
  - AuditService
      Constructor:
        AuditService()
          - Mengambil repository melalui `repo("audit")` dari
            `src.repositories.factory`.

      Method:
        - record(*, request_id, user_id, entity_type, entity_id,
                 action, before_data=None, after_data=None,
                 reason=None) -> Any
            * Menyusun payload audit dengan:
                - audit_id: "AUD-" + timestamp UTC format
                  %Y%m%d%H%M%S%f
                - timestamp: ISO UTC
                - request_id, user_id, entity_type, entity_id,
                  action, before_data, after_data, reason.
            * Memanggil `self.repository.create(payload)`.
            * Mengembalikan hasil pembuatan record.

        - record_login_success(*, user_id, request_id=None)
            * Wrapper untuk event LOGIN_SUCCESS.
        - record_login_failure(*, username, request_id=None, reason="")
            * Wrapper untuk event LOGIN_FAILURE.
        - record_logout(*, user_id, request_id=None)
            * Wrapper untuk event LOGOUT.
        - record_permission_denied(*, user_id, permission_code,
                                   request_id=None)
            * Wrapper untuk event PERMISSION_DENIED.

CATATAN:
  - `AuditService` menggunakan repository dari factory, sehingga
    sumber data (worksheet `audit`) dapat diganti tanpa mengubah
    service.
  - Payload audit disimpan dalam bentuk dictionary dan dikirim ke
    repository untuk dibuatkan baris baru.
  - Modul ini tidak menangani validasi bisnis; validasi dilakukan
    oleh pemanggil (mis. `mutation_audit.py`).

================================================================
CATATAN UMUM
================================================================

1. Direktori `src/audit` menyediakan tiga komponen utama:
   - `AuditEvent` sebagai model data.
   - `AuditLogger` sebagai pengirim event ke sink.
   - `AuditService` sebagai service pencatatan ke worksheet `audit`.

2. `AuditService` adalah yang paling sering digunakan oleh service
   lain untuk mencatat audit trail ke database.

3. `AuditLogger` dan `AuditEvent` bersifat opsional; dapat digunakan
   untuk skenario yang membutuhkan pemrosesan event audit secara
   fleksibel sebelum disimpan.

4. Pencatatan audit bersifat fail-closed pada level operasi bisnis:
   jika `AuditService.record` gagal, maka operasi dianggap gagal
   (lihat `run_mutation_with_audit` di `src/services/mutation_audit.py`).

5. Tidak ada ketergantungan langsung ke Google Sheets; repository
   `audit` akan diarahkan ke database melalui gateway yang berlaku.

================================================================
SELESAI
================================================================
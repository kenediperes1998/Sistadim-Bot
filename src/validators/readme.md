================================================================
TUJUAN
================================================================

Direktori `src/validators` menyediakan validator reusable untuk
memeriksa struktur dan isi payload data sebelum diproses oleh
service/repository.

Validator di sini fokus pada:
  - Validasi keberadaan field wajib.
  - Validasi format/tipe data (tanggal, angka, ID).
  - Validasi nilai yang diizinkan (mis. status, kolom).
  - Mencegah data invalid masuk ke database.

Semua validator akan melempar `DatabaseValidationError` jika
data tidak valid. Validator tidak melakukan akses database,
tidak melakukan mutasi, dan tidak menyimpan state.

================================================================
STRUKTUR DIREKTORI
================================================================

src/validators/
├── __init__.py
├── common.py
├── customer_validator.py
├── invoice_validator.py
├── komisi_validator.py
├── pembayaran_validator.py
├── pendapatan_validator.py
├── pengiriman_validator.py
├── penjualan_validator.py
├── produk_validator.py
├── produksi_validator.py
└── user_validator.py

================================================================
DETAIL FILE
================================================================

----------------------------------------------------------------
FILE: src/validators/__init__.py
----------------------------------------------------------------
FUNGSI:
  - Penanda paket `src.validators`.
  - Tidak mengekspor simbol; setiap validator diimpor langsung
    dari modulnya masing-masing.

----------------------------------------------------------------
FILE: src/validators/common.py
----------------------------------------------------------------
FUNGSI:
  - Helper validasi umum yang dipakai oleh validator lain.

FUNGSI:
  - require_dict(data, name="Data") -> dict
      Memastikan `data` adalah dict dan tidak kosong.
      Raise DatabaseValidationError jika bukan dict atau kosong.

  - require_text(value, field) -> str
      Memastikan `value` adalah teks yang tidak kosong setelah
      di-strip.
      Raise DatabaseValidationError jika kosong.

  - validate_date(value, field="tanggal") -> str
      Memastikan `value` berformat DD-MM-YYYY.
      Raise DatabaseValidationError jika format salah.

CATATAN:
  - Modul ini menjadi fondasi untuk validator domain.

----------------------------------------------------------------
FILE: src/validators/customer_validator.py
----------------------------------------------------------------
FUNGSI:
  - Validator untuk data customer.

KELAS:
  - CustomerValidator
      Method (staticmethod):
        - validate(data, require_id=True, require_code=True) -> None
            Memeriksa:
              * data harus dict dan tidak kosong.
              * Jika require_id=True → customer_id wajib.
              * Jika require_code=True → kode_pelanggan wajib.

CATATAN:
  - Raise DatabaseValidationError pada kegagalan.

----------------------------------------------------------------
FILE: src/validators/invoice_validator.py
----------------------------------------------------------------
FUNGSI:
  - Validator untuk data invoice.

KELAS:
  - InvoiceValidator
      Method (staticmethod):
        - validate(data, require_id=True) -> None
            Memeriksa:
              * data harus dict dan tidak kosong.
              * Jika require_id=True → invoice_id wajib.

----------------------------------------------------------------
FILE: src/validators/komisi_validator.py
----------------------------------------------------------------
FUNGSI:
  - Validator untuk data komisi.

KELAS:
  - CommissionValidator
      Method (staticmethod):
        - validate(data, require_id=True) -> None
            Memeriksa:
              * data harus dict dan tidak kosong.
              * Jika require_id=True → commission_id wajib.

----------------------------------------------------------------
FILE: src/validators/pembayaran_validator.py
----------------------------------------------------------------
FUNGSI:
  - Validator untuk data pembayaran.

KELAS:
  - PaymentValidator
      Method (staticmethod):
        - validate(data, require_id=True) -> None
            Memeriksa:
              * data harus dict dan tidak kosong.
              * Jika require_id=True → id_pembayaran wajib.
              * agen wajib diisi.
              * tanggal wajib diisi.
              * jumlah_pembayaran harus angka >= 0.

----------------------------------------------------------------
FILE: src/validators/pendapatan_validator.py
----------------------------------------------------------------
FUNGSI:
  - Validator untuk data piutang/pendapatan.

KELAS:
  - ReceivableValidator
      Method (staticmethod):
        - validate(data) -> None
            Memeriksa:
              * data harus dict dan tidak kosong.

CATATAN:
  - Validator ini sangat minimal; validasi lebih lanjut
    dilakukan di service/report.

----------------------------------------------------------------
FILE: src/validators/pengiriman_validator.py
----------------------------------------------------------------
FUNGSI:
  - Validator untuk data pengiriman/delivery.

KELAS:
  - DeliveryValidator
      Method (staticmethod):
        - validate(data, require_id=True) -> None
            Memeriksa:
              * require_dict(data, "Data pengiriman").
              * Jika require_id=True → delivery_id wajib.
              * tanggal_pengiriman harus valid (DD-MM-YYYY).
              * nama_produk wajib diisi.
              * Jika ada berat_total → harus angka >= 0.

CATATAN:
  - Menggunakan helper dari `common.py`.

----------------------------------------------------------------
FILE: src/validators/penjualan_validator.py
----------------------------------------------------------------
FUNGSI:
  - Validator untuk payload penjualan berdasarkan schema live
    `transaksi.penjualan`.

KELAS:
  - PenjualanValidator
      Konstanta:
        - ID_COLUMN = "_row_id"
        - KEY_COLUMNS = ("tanggal", "agen", "sub_agen")
        - ALLOWED_COLUMNS = set kolom yang diizinkan:
            tanggal, agen, sub_agen, kristal, serut, harga,
            jumlah, catatan, create_by, create_at, update_by,
            update_at, _row_id, _sync_updated_at, _sync_hash,
            _sync_origin.

      Method (classmethod):
        - validate(data, require_id=False) -> None
            Memeriksa:
              * require_dict(data, "Data penjualan").
              * Tidak ada kolom di luar ALLOWED_COLUMNS.
              * Jika require_id=True → _row_id wajib.
              * agen wajib diisi.
              * tanggal wajib diisi.

CATATAN:
  - Validator ini paling ketat karena penjualan adalah tabel
    fisik PostgreSQL.

----------------------------------------------------------------
FILE: src/validators/produk_validator.py
----------------------------------------------------------------
FUNGSI:
  - Validator untuk data produk.

KELAS:
  - ProductValidator
      Method (staticmethod):
        - validate(data, require_id=True) -> None
            Memeriksa:
              * data harus dict dan tidak kosong.
              * Jika require_id=True → product_id wajib.

CATATAN:
  - Nama file `produk_validator.py`, tetapi kelas bernama
    `ProductValidator` (istilah English).

----------------------------------------------------------------
FILE: src/validators/produksi_validator.py
----------------------------------------------------------------
FUNGSI:
  - Validator untuk data produksi.

KELAS:
  - ProductionValidator
      Method (staticmethod):
        - validate(data, require_id=True) -> None
            Memeriksa:
              * require_dict(data, "Data produksi").
              * Jika require_id=True → production_id wajib.
              * tanggal_produksi harus valid (YYYY-MM-DD atau
                DD-MM-YYYY).
              * product_id, nama_product, type_product, shift
                wajib diisi.
              * berat_satuan_kg harus angka > 0.
              * mesin_01, mesin_02, mesin_03, total_produksi,
                stock_awal, stock_akhir harus angka >= 0.
              * total_produksi harus sama dengan
                mesin_01 + mesin_02 + mesin_03.

      Method internal:
        - _validate_date(value) -> None
        - calculate_total(data) -> float (staticmethod)

----------------------------------------------------------------
FILE: src/validators/user_validator.py
----------------------------------------------------------------
FUNGSI:
  - Validator untuk data user.

KELAS:
  - UserValidator
      Method (staticmethod):
        - validate(data, require_id=True) -> None
            Memeriksa:
              * require_dict(data, "Data user").
              * Jika require_id=True → user_id wajib.
              * username, nama, jabatan, nomor_whatsapp, role_id
                wajib diisi.
              * Jika ada status → tidak boleh kosong.
              * Jika ada password → tidak boleh kosong.
              * Jika ada password_hash → tidak boleh kosong.

CATATAN:
  - Menggunakan helper dari `common.py`.

================================================================
CATATAN UMUM
================================================================

1. Semua validator melempar `DatabaseValidationError` jika
   data tidak valid.
2. Validator tidak mengakses database, tidak menyimpan state,
   dan tidak melakukan mutasi.
3. Validator dapat dipanggil dari service sebelum memanggil
   repository.
4. `common.py` menyediakan helper dasar untuk validasi dict,
   teks, dan tanggal.
5. `penjualan_validator.py` memiliki validasi kolom paling ketat
   karena penjualan adalah tabel fisik PostgreSQL.
6. Untuk entity derivasi (invoice, komisi, pembayaran,
   pendapatan), validator hanya memeriksa keberadaan ID dan
   struktur dasar; validasi bisnis lebih lanjut ada di service.

================================================================
SELESAI
================================================================
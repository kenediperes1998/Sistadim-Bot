================================================================
TUJUAN
================================================================

Direktori `src/models` menyediakan model domain (domain models) dan
skema data (data schemas) untuk aplikasi SISTADIM.

Modul di dalamnya terbagi menjadi dua kategori:

1. Model domain (dataclass) — representasi tipis dari entitas ERP
   seperti User, Role, Permission, Customer, Product, Invoice,
   Payment, Production, Delivery, Reject, Commission, Unit,
   Category, ChatLog, AuditLog, Request, Output, dll.

2. Skema Pydantic — payload request/response yang dipakai oleh
   layer HTTP/service, misalnya ProductPayload, InvoicePayload,
   CCTVValidationRequest, PaymentPayload, RequestPayload.

Model domain umumnya bersifat opsional atau placeholder; sebagian
besar service dan repository langsung bekerja dengan `dict`.
Skema Pydantic dipakai untuk validasi payload request.

================================================================
STRUKTUR DIREKTORI
================================================================

src/models/
├── __init__.py
├── audit_log.py
├── category.py
├── chat_log.py
├── customer.py
├── invoice.py
├── komisi.py
├── output.py
├── payment.py
├── pembayaran.py
├── pengiriman.py
├── penjualan.py
├── permission.py
├── produk.py
├── produksi.py
├── reject.py
├── request.py
├── role.py
├── role_permission.py
├── sales.py
├── schemas.py
├── unit.py
├── user.py
├── user_role.py
└── user_scope.py

Catatan: beberapa file merupakan alias/duplikasi istilah
Inggris ↔ Indonesia (mis. payment ↔ pembayaran,
product ↔ produk, production ↔ produksi).

================================================================
DETAIL FILE
================================================================

----------------------------------------------------------------
FILE: src/models/__init__.py
----------------------------------------------------------------
FUNGSI:
  - Penanda paket `src.models`.
  - Tidak berisi ekspor simbol; setiap model diimpor langsung
    dari modulnya.

----------------------------------------------------------------
FILE: src/models/user.py
----------------------------------------------------------------
FUNGSI:
  - Model domain untuk user (dB_users).

KELAS:
  - User (dataclass)
      Atribut:
        - user_id: str
        - username: str
        - nama: str
        - jabatan: str
        - nomor_whatsapp: str
        - role_id: str
        - status: str = "AKTIF"
        - password_hash: str = ""

CATATAN:
  - Bersifat placeholder; service bekerja dengan dict dari
    repository.

----------------------------------------------------------------
FILE: src/models/role.py
----------------------------------------------------------------
FUNGSI:
  - Model domain untuk role (dB_role).

KELAS:
  - Role (dataclass)
      Atribut:
        - role_id: str
        - role_code: str
        - role_name: str
        - description: str
        - status: str
        - created_at: str
        - updated_at: str

----------------------------------------------------------------
FILE: src/models/permission.py
----------------------------------------------------------------
FUNGSI:
  - Model domain untuk permission (dB_permission).

KELAS:
  - Permission (dataclass)
      Atribut:
        - permission_id: str
        - module: str
        - action: str
        - permission_code: str
        - description: str
        - status: str

----------------------------------------------------------------
FILE: src/models/role_permission.py
----------------------------------------------------------------
FUNGSI:
  - Model domain untuk relasi role-permission (dB_role_permission).

KELAS:
  - RolePermission (dataclass)
      Atribut:
        - role_id: str
        - permission_id: str
        - status: str = ""

----------------------------------------------------------------
FILE: src/models/user_role.py
----------------------------------------------------------------
FUNGSI:
  - Model domain untuk relasi user-role (dB_user_role).

KELAS:
  - UserRole (dataclass)
      Atribut:
        - user_id: str
        - role_id: str
        - status: str = ""

----------------------------------------------------------------
FILE: src/models/user_scope.py
----------------------------------------------------------------
FUNGSI:
  - Model domain untuk scope user (dB_user_scope).

KELAS:
  - UserScope (dataclass)
      Atribut:
        - user_id: str
        - scope_key: str
        - scope_value: str
        - status: str = ""

----------------------------------------------------------------
FILE: src/models/customer.py
----------------------------------------------------------------
FUNGSI:
  - Model domain untuk customer (dB_customer logis; daftar agen
    Spreadsheet B).

KELAS:
  - Customer (dataclass)
      Atribut:
        - customer_id: str
        - kode_pelanggan: str
        - nama_customer: str
        - jenis_customer: str
        - alamat: str
        - kota: str
        - kontak_person: str
        - nomor_whatsapp: str
        - email: str
        - latitude: str
        - longitude: str
        - limit_kredit: str
        - termin_hari: str
        - status: str
        - catatan: str
        - created_by: str
        - updated_by: str
        - created_at: str
        - updated_at: str

CATATAN:
  - Pada arsitektur final, customer = nama sheet agen
    Spreadsheet B; model ini hanya representasi.

----------------------------------------------------------------
FILE: src/models/product.py
----------------------------------------------------------------
FUNGSI:
  - Model domain untuk product (dB_produk logis).

KELAS:
  - Product (dataclass)
      Atribut:
        - product_id: str
        - nama_product: str
        - satuan: str
        - harga_default: str
        - status: str
        - keterangan: str
        - created_at: str
        - updated_at: str
        - type_product: str
        - berat_satuan_kg: str

ALIAS:
  - Produk = Product (Point A.8)

----------------------------------------------------------------
FILE: src/models/produk.py
----------------------------------------------------------------
FUNGSI:
  - Alias file untuk `product.py`.
  - Menyediakan nama `Produk` sebagai alias `Product`.

KELAS:
  - Product (re-ekspor dari product.py)
  - Produk = Product

----------------------------------------------------------------
FILE: src/models/penjualan.py
----------------------------------------------------------------
FUNGSI:
  - Model domain untuk penjualan.

KELAS:
  - Penjualan (dataclass)
      Atribut:
        - transaction_id: str
        - customer_id: str = ""
        - product_id: str = ""
        - tanggal: str = ""
        - jumlah: str = ""
        - harga: str = ""
        - total: str = ""

----------------------------------------------------------------
FILE: src/models/invoice.py
----------------------------------------------------------------
FUNGSI:
  - Model domain untuk invoice.

KELAS:
  - Invoice (dataclass)
      Atribut:
        - invoice_id: str
        - tanggal_invoice: str = ""
        - tanggal_jatuh_tempo: str = ""
        - customer_id: str = ""
        - status: str = ""
        - subtotal: str = ""

CATATAN:
  - Invoice pada arsitektur final adalah derivasi ledger B.

----------------------------------------------------------------
FILE: src/models/payment.py
----------------------------------------------------------------
FUNGSI:
  - Model domain untuk payment.

KELAS:
  - Payment (dataclass)
      Atribut:
        - id_pembayaran: int
        - id_penerimaan: int
        - tanggal: str
        - agen: str
        - jenis_pembayaran: str
        - jumlah_pembayaran: float = 0
        - status_pembayaran: str = ""
        - status_invoice: str = ""
        - piutang_per_invoice: float = 0
        - piutang_berjalan: float = 0
        - catatan: str = ""

----------------------------------------------------------------
FILE: src/models/pembayaran.py
----------------------------------------------------------------
FUNGSI:
  - Alias file untuk `payment.py`.
  - Menyediakan model `Payment` dengan istilah Indonesia.

KELAS:
  - Payment (dataclass)
      Atribut sama dengan `payment.py`.

CATATAN:
  - Digunakan sebagai alias istilah Indonesia.

----------------------------------------------------------------
FILE: src/models/delivery.py
----------------------------------------------------------------
FUNGSI:
  - Model domain untuk delivery.

KELAS:
  - Delivery (dataclass)
      Atribut:
        - delivery_id: str
        - tanggal_pengiriman: str
        - customer_id: str = ""
        - nama_produk: str = ""
        - type_product: str = ""
        - berat_satuan: str = ""
        - berat_total: str = ""
        - keterangan: str = ""

----------------------------------------------------------------
FILE: src/models/pengiriman.py
----------------------------------------------------------------
FUNGSI:
  - Alias file untuk `delivery.py` dengan istilah Indonesia.

KELAS:
  - Delivery (dataclass)
      Atribut sama dengan `delivery.py`.

----------------------------------------------------------------
FILE: src/models/production.py
----------------------------------------------------------------
FUNGSI:
  - Model domain untuk production.

KELAS:
  - Production (dataclass)
      Atribut:
        - production_id: str
        - product_id: str
        - tanggal_produksi: str
        - nama_product: str
        - type_product: str
        - berat_satuan_kg: float
        - shift: str
        - mesin_01: float = 0
        - mesin_02: float = 0
        - mesin_03: float = 0
        - total_produksi: float = 0
        - stock_awal: float = 0
        - stock_akhir: float = 0
        - keterangan: str = ""
        - catatan: str = ""
        - created_by: str = ""
        - created_at: str = ""

ALIAS:
  - Produksi = Production (Point A.7)

----------------------------------------------------------------
FILE: src/models/produksi.py
----------------------------------------------------------------
FUNGSI:
  - Alias file untuk `production.py`.
  - Menyediakan nama `Produksi` sebagai alias `Production`.

KELAS:
  - Production (re-ekspor)
  - Produksi = Production

----------------------------------------------------------------
FILE: src/models/reject.py
----------------------------------------------------------------
FUNGSI:
  - Model domain untuk reject/riject.

KELAS:
  - Reject (dataclass)
      Atribut:
        - reject_id: str
        - production_id: str = ""
        - product_id: str = ""
        - jumlah: str = ""
        - keterangan: str = ""

----------------------------------------------------------------
FILE: src/models/commission.py
----------------------------------------------------------------
FUNGSI:
  - Model domain untuk commission/komisi.

KELAS:
  - Commission (dataclass)
      Atribut:
        - commission_id: str
        - transaction_id: str = ""
        - jumlah: str = ""
        - status: str = ""

----------------------------------------------------------------
FILE: src/models/komisi.py
----------------------------------------------------------------
FUNGSI:
  - Alias file untuk `commission.py` dengan istilah Indonesia.

KELAS:
  - Commission (dataclass)
      Atribut sama dengan `commission.py`.

----------------------------------------------------------------
FILE: src/models/category.py
----------------------------------------------------------------
FUNGSI:
  - Model domain untuk category.

KELAS:
  - Category (dataclass)
      Atribut:
        - category_id: str
        - nama_category: str = ""
        - status: str = ""

----------------------------------------------------------------
FILE: src/models/unit.py
----------------------------------------------------------------
FUNGSI:
  - Model domain untuk unit.

KELAS:
  - Unit (dataclass)
      Atribut:
        - unit_id: str
        - nama_satuan: str = ""
        - status: str = ""

----------------------------------------------------------------
FILE: src/models/chat_log.py
----------------------------------------------------------------
FUNGSI:
  - Model domain untuk chat log.

KELAS:
  - ChatLog (dataclass)
      Atribut:
        - chat_log_id: str
        - user_id: str = ""
        - message: str = ""
        - response: str = ""
        - timestamp: str = ""

CATATAN:
  - Skema fisik dB_chat_log lebih luas (direction, message_id,
    message_type, message_text, request_id, status, created_at).

----------------------------------------------------------------
FILE: src/models/audit_log.py
----------------------------------------------------------------
FUNGSI:
  - Model domain untuk audit log (dB_audit_log).

KELAS:
  - AuditLog (dataclass)
      Atribut:
        - audit_id: str
        - timestamp: str
        - request_id: str
        - user_id: str
        - entity_type: str
        - entity_id: str
        - action: str
        - before_data: str
        - after_data: str
        - reason: str
        - ip_address: str
        - user_agent: str

----------------------------------------------------------------
FILE: src/models/request.py
----------------------------------------------------------------
FUNGSI:
  - Model domain untuk request (dB_request).

KELAS:
  - Request (dataclass)
      Atribut:
        - request_id: str
        - timestamp: str
        - user_id: str
        - nomor_whatsapp: str
        - request_type: str
        - module: str
        - action: str
        - payload: str
        - status: str
        - response_id: str
        - error_message: str
        - created_at: str
        - updated_at: str

  - AuditLog (dataclass)
      Duplikat dari `audit_log.py` (legacy).

CATATAN:
  - AuditLog di file ini tidak dipakai; gunakan yang ada di
    `audit_log.py`.

----------------------------------------------------------------
FILE: src/models/output.py
----------------------------------------------------------------
FUNGSI:
  - Model domain untuk output dari proses chat/request.

KELAS:
  - OutputResponse (dataclass, frozen)
      Atribut:
        - report_type: str
        - content: str
        - data: Any = None

CATATAN:
  - Digunakan oleh ResponseBuilder dan format_whatsapp.

----------------------------------------------------------------
FILE: src/models/schemas.py
----------------------------------------------------------------
FUNGSI:
  - Kumpulan skema Pydantic untuk validasi payload request.
  - Digunakan oleh layer HTTP/service.

KELAS:
  - DataPayload
      Payload generik: {data: dict}.

  - ProductPayload
      Payload produk:
        product_id, nama_product, satuan, harga_default,
        status, keterangan?, type_product?, berat_satuan_kg?

  - InvoicePayload
      Payload invoice:
        invoice_id, nomor_invoice, tanggal_invoice,
        customer_id, product_id, total_invoice,
        status_invoice, jumlah_kantong?, no_po?,
        nama_customer?, nama_product?, type_product?,
        berat_satuan_kg?, subtotal?, pajak?, alamat?,
        tanggal_jatuh_tempo?, created_by?, updated_by?

  - CCTVValidationRequest
      Payload validasi CCTV:
        delivery_id, tanggal, shift, no_mobil, rit,
        product_id, jumlah_cctv, jumlah_pengiriman.

  - PaymentPayload
      Payload pembayaran:
        payment_id, tanggal_pembayaran, jumlah,
        status=DRAFT, invoice_id?, metode_pembayaran?,
        user_id?, verifikator?

  - RequestPayload
      Payload request:
        request_id, user_id?, nomor_whatsapp?,
        request_type, module, action, payload=dict.

KONFIGURASI UMUM:
  - Semua skema memakai `ConfigDict(extra="allow")` kecuali
    yang secara eksplisit menolak field tambahan.
  - Semua field opsional diberi default `None`.

CATATAN:
  - Skema ini bersifat opsional; banyak service bekerja dengan
    dict langsung via `Body(...)` di FastAPI.

================================================================
CATATAN UMUM
================================================================

1. Model domain (dataclass) bersifat representasi tipis dan
   umumnya tidak dipakai langsung oleh service/repository.
2. Skema Pydantic dipakai untuk validasi payload request bila
   diperlukan.
3. Beberapa model memiliki alias istilah Inggris ↔ Indonesia
   untuk kompatibilitas (Point A.4–A.8):
      payment ↔ pembayaran
      product ↔ produk
      production ↔ produksi
      delivery ↔ pengiriman
      commission ↔ komisi
4. Model tidak memiliki logika bisnis, tidak mengakses database,
   dan tidak melakukan I/O.
5. Untuk entitas derivasi (invoice, payment, commission, dll.),
   model hanya representasi; data sesungguhnya berasal dari
   ledger B atau report.

================================================================
SELESAI
================================================================
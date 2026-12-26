# Dashboard SISTADIM

Dashboard pemantauan data menggunakan endpoint FastAPI existing. Jalankan dari root proyek:

```sh
.venv/bin/python -m uvicorn src.main:app --host 127.0.0.1 --port 8000
```

Buka `http://127.0.0.1:8000/dashboard/`, lalu masuk dengan akun MPA. Jangan buka `index.html` melalui `file://`. Dashboard memakai origin server yang sama sehingga tidak membutuhkan konfigurasi CORS atau credential tambahan.

## Fitur

- Login dan logout backend. Token disimpan di sessionStorage per tab agar reload mempertahankan login. Saat halaman dibuka ulang, sesi divalidasi melalui /auth/me sebelum dashboard ditampilkan. Logout atau respons 401 menghapus token; gangguan koneksi menyediakan tombol coba kembali tanpa menghapus sesi. Password tidak disimpan, dan data tabel dimuat ulang secara manual.
- Sembilan modul baca, filter agen/hari/shift, pencarian hasil, dan pagination 25 baris.
- Navigasi per modul tercermin pada URL (`#/penjualan`, `#/produksi`, dst.) sehingga tombol back/forward browser berfungsi dan modul bisa dibagikan sebagai tautan langsung. Hash yang tidak dikenal diabaikan; link "lewati ke konten" (`#content`) tidak mengganggu rute.
- Ekspor CSV hasil yang sedang terfilter (mengikuti pencarian aktif) dengan BOM UTF-8 agar terbaca Excel. Nilai diformat sesuai tampilan tabel.
- Content-Security-Policy ketat (source hanya same-origin; tanpa CDN/inline), fetch memakai `referrerPolicy: no-referrer`.
- Overview menunjukkan hasil yang telah dimuat pada sesi ini, bukan total bisnis global.
- Status loading, hasil kosong, akses ditolak, sesi kedaluwarsa, dan gangguan server.
- Navigasi ponsel, label input, status aksesibel, dan rendering data melalui `textContent`.
- Tidak memakai CDN, chart library, atau data contoh. Modul operasional hanya membaca; signup membuat akun melalui service registrasi existing.

## Kontrak data dan batasan

| Modul | Endpoint | Filter / hasil |
| --- | --- | --- |
| Penjualan | `/penjualan/` | `worksheet_name`; kolom ledger B |
| Produksi | `/production/` | `date=DD`, `shift=S1/S2/S3`; `products` |
| Pengiriman | `/delivery/` | `date=DD`, `shift=S1/S2/S3`; `rows` mobil/sopir |
| Invoice | `/invoice/` | `sheet_name`; batch invoice |
| Pembayaran | `/payment/` | `sheet_name`; nilai `payment` |
| Komisi | `/commission/` | `sheet_name`; tarif, nominal, pencairan, saldo |
| Piutang | `/receivable/{sheet}` | Ringkasan agen |
| Pengguna | `/users/` | Field identitas yang diizinkan tampil |
| Reject | `/reject/` | Daftar nama sheet, bukan transaksi reject |

Nama agen diketik sesuai ledger karena belum ada endpoint katalog agen khusus dashboard. Hari dan shift merujuk periode sheet aktif; backend belum menyediakan pemilihan bulan/tahun. Permission/scope tetap diputuskan backend. Pengguna yang membutuhkan scope tetapi endpoint belum mampu menentukan targetnya akan menerima penolakan akses; dashboard tidak mengarang atau menyisipkan scope untuk melewatinya.

Form tambah/edit pengguna pada draft awal belum diaktifkan: kontrak penetapan role serta workflow perubahan akun perlu pekerjaan terpisah. Statistik penjualan bulanan, pengiriman pending, dan grafik tidak ditampilkan tanpa sumber data yang cocok. Saldo berjalan tidak dijumlahkan antarbaris.

## Verifikasi

```sh
.venv/bin/python -m pip install -r requirements-dev.txt
.venv/bin/python -m pytest -q tests/test_dashboard_routes.py
node --test tests/test_dashboard_data.cjs
```

Tes route mengganti autentikasi/data dengan stub dan melarang pemanggilan gateway produksi. Uji browser dengan fixture terpisah memerlukan Chrome dan `playwright-core` pada lingkungan pengujian (bukan dependency proyek):

```sh
npm install --no-save playwright-core   # jalankan dari direktori pengujian
DASHBOARD_BASE_URL=http://127.0.0.1:8765 CHROME_PATH=/usr/bin/google-chrome node tests/dashboard_browser.cjs
```

Skenario browser menguji login/signup, 9 modul, pencarian, pagination, rendering aman, navigasi mobile, pemulihan sesi pada reload, coba kembali saat gangguan, sesi kedaluwarsa, logout, permalink hash, dan unduhan CSV. Tidak ada credential nyata yang disimpan dalam test.

## Signup

Gunakan **Daftar akun** pada layar login. Form mengirim nama, username, nomor WhatsApp, jabatan, password, dan konfirmasinya ke `POST /auth/signup`. Pilihan jabatan berasal dari `GET /auth/registration-options` melalui `UserService.registration_roles()`. Role istimewa tetap ditolak oleh service walaupun request dibuat di luar UI.

Status akun mengikuti `SELF_REGISTER_REQUIRES_APPROVAL` existing; dashboard tidak mengubah konfigurasi ini dan tidak otomatis login setelah signup. Respons hanya mengandung status dan pesan, tanpa hash/password/token. Error validasi tidak mengembalikan isi formulir. Jika koneksi putus saat mendaftar, status penulisan mungkin belum diketahui; jangan mengasumsikan signup aman diulang.

Batas produksi yang diwarisi: registrasi existing belum memverifikasi kepemilikan nomor WhatsApp melalui OTP; alokasi ID dan penulisan user/role belum merupakan transaksi atomik lintas worker. Rate limiting publik/shared anti-abuse belum ditambahkan. Verifikasi integrasi deployment dan kebijakan registrasi diperlukan sebelum membuka signup ke internet.

Tambahan tes signup:

```sh
.venv/bin/python -m pytest -q tests/test_dashboard_signup.py tests/test_dashboard_routes.py
```

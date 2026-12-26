# Feature Specification: intent_invoice_due_filter

**Feature Branch**: `intent-invoice-due-filter`
**Created**: 2026-09-23
**Status**: Draft
**Input**: Bagian 10 PROMPT AI — alur terintegrasi Spec Kit + LAPORAN_AUDIT_INTENT_INVOICE_2026-09-22

## Latar Belakang Masalah

Audit (LAPORAN_AUDIT_INTENT_INVOICE_2026-09-22) menemukan 11 gap (G1–G11)
pada pengenalan intent `INVOICE_DUE`: slot customer/agen, tanggal, dan
periode hilang sehingga frasa "invoice jatuh tempo customer kamal" kembali
mengembalikan seluruh daftar agen tanpa filter (risiko kebocoran lintas
agen). Sejak audit, kode sudah menerima patch parsial (ditandai komentar
"FASE 4/5/6" di `src/whatsapp/natural_language/intent_parser.py` dan
`src/reports/invoice_report.py`, serta penerusan `filters` di
`src/whatsapp/command_handler.py:1593-1596`).

Verifikasi empiris (read-only, sesi ini):
- AC1–AC4 slot sudah diekstrak dan diteruskan ke executor (lihat bagian
  User Story).
- G5 lookahead `_find_filters` sudah diperbaiki
  (intent_parser.py:313 `...|$`).
- G3 masih terbuka: `parameter_type == "due_day"` ditolak
  `invoice_report.py:168-169` — semantik "tanggal N" belum didefinisikan.
- Belum ada regression test yang mengunci perilaku slot & varian kontrol.

## User Story (prioritas P1)

Sebagai user chat, saya ingin menulis "invoice jatuh tempo customer kamal"
dan mendapatkan daftar invoice jatuh tempo HANYA untuk agen KAMAL, dengan
konteks filter yang jelas, tanpa mengubah schema Spreadsheet A/B/C.

### User Story 1 — Filter customer/agen (Priority: P1)

**Why**: Ini alasan utama audit (G1/G4/G6) dan risiko keamanan lintas-agen.
**Independent Test**: Parse "laporan invoice jatuh tempo customer kamal" →
`INVOICE_DUE` + `parameter=("kamal","name")` + `filters.nama_customer`; panggil
`InvoiceReport.generate` dengan stub service dan pastikan hanya record KAMAL
yang dirender, header menampilkan konteks.

**Acceptance Scenarios**:

1. **Given** ledger berisi batch KAMAL dan CITRA, **When** user mengirim
   "laporan invoice jatuh tempo customer kamal", **Then** hasil hanya menampilkan
   batch milik KAMAL dan memuat baris "👤 Customer/Agen: kamal".
2. **Given** input "tagihan kamal jatuh tempo", **When** diparse, **Then**
   `parameter_type == "name"` dan `filters["nama_customer"] == "kamal"`
   (tanpa kata kunci customer/agen).
3. **Given** customer tidak dikenal (mis. "satuduatiga"), **When** dieksekusi,
   **Then** gagal fail-closed dengan pesan "Customer/Agen … tidak ditemukan",
   BUKAN mengembalikan seluruh daftar.

### User Story 2 — Filter tanggal/periode (Priority: P1)

**Why**: G2/G3/G7 — slot tanggal/literal dan periode tidak pernah berdampak.

**Acceptance Scenarios**:

1. **Given** input "invoice jatuh tempo 25 september 2026", **When** diparse,
   **Then** `parameter == "25-09-2026"`, `parameter_type == "date"`, dan hasil
   filter `due_note == 2026-09-25`.
2. **Given** input "laporan invoice jatuh tempo kemarin", **When** dieksekusi,
   **Then** filter target kemarin diterapkan dan baris "📅 Periode: Kemarin".
3. **Given** input "invoice jatuh tempo 25-09-2026", **When** diparse, **Then**
   `parameter_type == "date"` (bukan hilang).
4. **Given** filter tanggal menghasilkan 0 record, **Then** SUCCESS dengan
   pesan kosong, bukan kegagalan teknis.

### User Story 3 — Preserve varian kontrol (Priority: P1)

**Why**: Konsistensi; JANGAN mengubah perilaku yang sudah bekerja.

**Acceptance Scenarios**:

1. **Given** "invoice jatuh tempo" polos, **When** melewati jalur live
   (`_command_name` → dispatch), **Then** tetap `due_today()` semua agen.
2. **Given** "laporan invoice customer kamal", **When** diparse, **Then**
   `REPORT` + `("kamal","name")` dan perilaku filter nama seperti sebelumnya.
3. **Given** "laporan invoice kemarin", **When** diparse, **Then** `REPORT` +
   `("kemarin","yesterday")`.
4. **Given** "invoice report customer kamal", **When** diparse, **Then** filter
   nama tetap berfungsi.

## Edge Cases

- Nama di akhir kalimat tanpa kata kunci: "tagihan kamal jatuh tempo" →
  tertangkap (terverifikasi empiris).
- Nama bulan dalam teks + tanpa tahun: "tanggal 25" → saat ini menghasilkan
  `due_day`; fallback date bulan-teks hanya bila tahun hadir.
- Nama yang mirip (substring): keputusan exact vs partial masih terbuka
  (Q3). Default saat ini: validasi exact terhadap `list_sheets`, filter
  substring terhadap agent/sheet/sub_agent.
- Filter nama + tanggal bersamaan: "… customer kamal tanggal 25 september
  2026" → kedua filter diterapkan.
- Bold/format: heading "LAPORAN INVOICE" pada jalur `generate()` berbeda
  dari heading `due_today()` "INVOICE JATUH TEMPO" — bukan perubahan data.
- Guard rekursi `pc.raw_text = pc.command` di command_handler.py:1591 wajib
  dipertahankan.

## Functional Requirements

- **FR-001**: Branch `INVOICE_DUE` di `IntentParser.parse` wajib mengekstrak
  slot customer/agen, tanggal numerik, tanggal bulan-teks, dan periode
  kemarin, lalu mengembalikannya pada `ParsedIntent`.
- **FR-002**: `_execute_rule_intent` untuk `INVOICE_DUE` wajib meneruskan
  parameter + filter ke `InvoiceReport.generate` (sudah ada, jangan diubah
  tanpa kebutuhan).
- **FR-003**: `InvoiceReport.generate` wajib menerapkan filter customer,
  tanggal, dan periode dengan fail-closed untuk customer tidak dikenal.
- **FR-004**: `_render` wajib menampilkan konteks filter (customer/tanggal/
  periode) saat filter aktif (sudah ada).
- **FR-005**: `parameter_type == "due_day"` wajib dipetakan ke hari ke-N
  bulan berjalan (`date(today().year, today().month, N)`); N invalid pada
  bulan berjalan → FAILED dengan pesan jelas (keputusan Q2 /clarify).
- **FR-006**: Regression test wajib untuk AC1–AC8 dan varian kontrol.

## Success Criteria

- **SC-001**: 100% acceptance criteria verifiable secara otomatis via pytest.
- **SC-002**: Tanpa perubahan schema Spreadsheet A/B/C (audit diff kosong
  terhadap kolom/shear).
- **SC-003**: Test suite yang ada tidak regresi (lint + pytest).
- **SC-004**: Varian "invoice jatuh tempo" polos tetap `due_today()`.

## Assumptions

- Tanggal acuan filter adalah `due_note` (kolom H) — sesuai
  invoice_report.py:20-24 dan 172 (open Q1).
- Tidak ada perubahan pada Apps Script (`apps_script/Code.gs`).
- Tidak ada akses Google Sheets langsung; semua baca via
  `InvoiceService`/adapter (Apps Script).
- Test environment menyediakan dependency dev (`httpx` dsb.) — saat ini
  pytest gagal pada import; perlu instalasi requirements-dev.

## Keputusan Klarifikasi (/clarify, 2026-09-23)

1. Tanggal acuan: `due_note` (kolom H) — tetap.
2. `due_day` ("tanggal 25") = hari ke-25 **bulan berjalan**.
3. Match nama customer/agen: **exact** case-insensitive terhadap
   `agent`/`sheet`; bukan substring; bukan kolom B.
4. Alias resmi intent: **tagihan + tempo + tenggang**.

## Pertanyaan Terbuka Tersisa ("Perlu verifikasi.")

1. Support "CIPONDOH GROUP": dengan exact match, menyebut "cipondoh" saja
   kini fail-closed "tidak ditemukan" (sheet-nya "CIPONDOH GROUP").
   Dianggap dapat diterima sesuai keputusan Q3 (key = nama sheet).
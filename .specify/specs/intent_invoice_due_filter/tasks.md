# Tasks: intent_invoice_due_filter

**Prereq**: spec.md, plan.md, research.md, data-model.md, contracts/
**Format**: `[ID] [P?] Status` — [Story] Deskripsi (file)

## T001 — [US1-3] Test regression AC1–AC8 + varian kontrol
- File: `tests/test_intent_invoice_due_filter.py`
- Acceptance: test memvalidasi (a) slot parser untuk AC1–AC4/AC6 + tenggang,
  (b) executor `generate` dengan stub service untuk AC1/AC2/AC7/AC8 + exact
  match + due_day, (c) varian kontrol AC5/AC6 tetap. Test FAIL dulu untuk
  bagian due_day/exact/tenggang sebelum implementasi.
- Dependensi: -
- Status: TODO

## T002 — Tambah alias "tenggang" pada parser
- File: `src/whatsapp/natural_language/intent_parser.py`
- Acceptance: `_ENTITIES["invoice"]` memuat "tenggang"; matcher INVOICE_DUE
  (61-64) dan matcher due_day (285) memuat `tenggang`; "laporan invoice
  tenggang customer kamal" → INVOICE_DUE `("kamal","name")`.
- Dependensi: T001 (test dulu)
- Status: TODO

## T003 — due_day = hari ke-N bulan berjalan (G3)
- File: `src/reports/invoice_report.py`
- Acceptance: `generate("25","due_day")` → target `date(today.year,
  today.month, 25)`; day invalid (> jumlah hari bulan) → FAILED jelas;
  "invoice jatuh tempo tanggal 25" (September, 30 hari) bekerja; 31 pada
  Februari → FAILED.
- Dependensi: T001
- Status: TODO

## T004 — Exact match nama customer pada executor (Q3/G6)
- File: `src/reports/invoice_report.py`
- Acceptance: filter record memakai equality casefold terhadap `agent` /
  `sheet` (bukan substring); "cita" tidak menampilkan "CITRA ABADI"; nama
  tak dikenal → FAILED "tidak ditemukan" (sudah ada, dipertahankan).
- Dependensi: T001
- Status: TODO

## T005 — Install dependency dev + compile + full pytest
- File: env (`requirements-dev.txt`, `.venv`)
- Acceptance: `httpx` tersedia sehingga `pytest tests -q` berjalan; semua
  test (lama + baru) lulus; compile bersih.
- Dependensi: T001–T004
- Status: TODO

## T006 — Verifikasi varian kontrol empiris (read-only)
- File: laporan (tidak ada file kode)
- Acceptance: 14 variasi dari LAPORAN audit bagian 4 dijalankan terhadap
  parser/handler; varian polos tetap `due_today()`, varian AC6 tetap nama.
- Dependensi: T005
- Status: TODO

## T007 — Final review Bagian 14 + laporan Bagian 13
- File: laporan (`ChatBot-MPA` final report)
- Acceptance: diff/klaim tervalidasi; tidak ada secret; tidak ada file
  unrelated; guard rekursi utuh.
- Dependensi: T006
- Status: TODO

### Dependencies
- T001 → T002/T003/T004 (test-first)
- T002/T003/T004 → T005 → T006 → T007
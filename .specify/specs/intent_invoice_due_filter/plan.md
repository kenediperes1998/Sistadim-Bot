# Implementation Plan: intent_invoice_due_filter

**Branch**: `intent-invoice-due-filter` | **Tanggal**: 2026-09-23 | **Spec**: `.specify/specs/intent_invoice_due_filter/spec.md`

## Ringkasan

Fitur mengunci dan melengkapi filter customer/tanggal/periode pada intent
`INVOICE_DUE`. Sebagian besar sudah bekerja (FASE 4/5/6). Pekerjaan tersisa
berdasarkan /clarify: (1) implementasi semantik `due_day` = hari ke-N bulan
berjalan, (2) exact match nama customer pada executor, (3) alias resmi
"tenggang", (4) regression test untuk AC1–AC8 + varian kontrol.

## Technical Context

- **Language**: Python 3.10+ (aktif: 3.14 lokal)
- **Dependencies**: FastAPI, Pydantic, requests (tidak menambah package baru)
- **Storage**: Google Sheets via Apps Script (tidak ada perubahan; direct
  write/read Sheets dilarang)
- **Testing**: pytest. Saat ini suite terblok import `httpx` — wajib install
  requirement dev agar verifikasi berjalan.
- **Target platform**: Linux server / FastAPI
- **Constraints**: schema A/B/C immutable; response contract konsisten;
  fail-closed; ALTI guard rekursi command_handler.py:1591 utuh.

## Constitution Check

- Pass: tidak menyentuh schema; tanpa mutasi (read-only report); tanpa LLM
  untuk intent; fail-closed dipertahankan; min change surface; variabel
  kontrol AC5/AC6 tidak regresi.

## File yang Disentuh

| File | Perubahan | Klasifikasi |
|------|-----------|-------------|
| `src/reports/invoice_report.py` | due_day → hari ke-N bulan berjalan + fail-closed hari invalid; filter nama exact equality | IMPLEMENT NOW |
| `src/whatsapp/natural_language/intent_parser.py` | alias "tenggang" (entity + matcher jatuh tempo + matcher due_day) | IMPLEMENT NOW |
| `tests/test_intent_invoice_due_filter.py` | regression test AC1–AC8 + due_day + exact + tenggang + varian kontrol | IMPLEMENT NOW (test-first) |
| `requirements-dev.txt` / env | instalasi `httpx` (pytest import) | ENV/SETUP |

## Urutan Perubahan

1. Test (gagal dulu): tulis regression test untuk perilaku yang diinginkan.
2. `intent_parser.py`: alias "tenggang".
3. `invoice_report.py`: due_day + exact match.
4. Instalasi dependency dev; jalankan lint/compile/pytest.
5. Verifikasi varian kontrol via pengujian empiris.

## Dependensi

- `invoice_report.py` bergantung pada `InvoiceService.list_sheets()` dan
  `list_invoices_with_meta()` (sudah ada; tidak berubah).
- `intent_parser.py` berdiri sendiri (stateless).

## Risiko & Mitigasi

| Risiko | Mitigasi |
|--------|----------|
| Exact match mengubah hasil nama parsial | Sesuai keputusan Q3; fail-closed; regression test AC7 + document |
| "CIPONDOH GROUP" dengan sub-agen | Kunci tetap nama sheet; `resolve_agent` (ledger.py:229-231) docs key; catat di remaining risks |
| due_day lintas bulan | Bulan ditentukan `date.today()`; hari invalid → FAILED jelas |
| Recursive INVOICE_DUE | Guard `pc.raw_text = pc.command` (1591) tidak disentuh; test varian polos |
| Parser lain (dB pattern, AI) | Tidak disentuh; hanya whitelist AI yang berbeda (G9 not-in-scope) |

## Test yang Ditulis

- `tests/test_intent_invoice_due_filter.py` (unit): slot parser + executor
  stub service untuk AC1–AC8, due_day, exact match, tenggang, fail-closed.
- Verifikasi suite penuh `pytest -q`.
- Compile yang bersih.
- Tidak ada lint config (ruff/flake8/black tidak ditemukan di repo) →
  dilaporkan eksplisit.

## Non-goal / Out of Scope
- G9 (whitelist response_validator + chatbot path) — konsistensi lapis tes,
  kebutuhan bisnis tidak jelas.
- G10 (IntentPatternResolver word-subset) — lapis cadangan dB.
- G11 (VALID_COMMANDS) — path tes tidak live.
- Perubahan apa pun pada Apps Script / schema.
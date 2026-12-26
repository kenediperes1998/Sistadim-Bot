# Research: intent_invoice_due_filter

**Status**: Selesai | **Keputusan Q1–Q4 dari /clarify tercatat di bawah.**

## Pertanyaan dalam Audit yang Relevan

| Q | Pertanyaan | Keputusan | Bukti |
|---|------------|-----------|-------|
| Q1 | Field tanggal acuan: due_note (H) vs tanggal invoice | **due_note (kolom H), tetap** | `src/reports/invoice_report.py:172` membandingkan `_parse_due(r.get("due_note"))`; docstring 20-24; `post_invoice` menulis jatuh tempo ke `JATUH TEMPO`/`CATATAN JATUH TEMPO` (`src/services/invoice_service.py:156-159`) |
| Q2 | Semantik due_day ("tanggal 25" tanpa bulan/tahun) | **Hari ke-N bulan berjalan** | Saat ini `invoice_report.py:168-169` FAILED fail-closed; akan dipetakan ke `date(today.year, today.month, N)` |
| Q3 | Exact vs partial match customer | **Exact (case-insensitive)** | Kunci agen = nama sheet (`BSheetDiscovery.resolve_agent` → `validate_agent` dengan `value not in available`, ledger.py:229-231); kolom B tidak pernah menjadi kunci agen (ledger.py:231) |
| Q4 | Alias resmi intent | **tagihan + tempo + tenggang** | Tambahkan "tenggang" ke alias invoice & matcher jatuh tempo; "tagihan" sudah ada (intent_parser.py:22); "tempo" di matcher (61) |

## State Saat Ini (dari verifikasi empiris sesi ini — read-only)

Parser `IntentParser.parse` sudah mengekstrak slot pada branch INVOICE_DUE
(intent_parser.py:61-107): nama tanpa kata kunci (92-105), tanggal bulan-teks
(68-86), tanggal numerik `DD-MM-YYYY` via `_find_parameter` (275-282),
periode kemarin (263-264). `_find_filters` lookahead sudah diperbaiki
(intent_parser.py:313 berakhiran `|$`).

`_execute_rule_intent` meneruskan parameter + filters
(command_handler.py:1593-1596); guard rekursi `pc.raw_text = pc.command`
tetap (1591).

`InvoiceReport.generate` sudah menerapkan: fail-closed customer tidak
dikenal (invoice_report.py:216-218), filter nama (220-226), target tanggal
(228-229), filter_context (231-238).

## Gap Tersisa (terhadap AC)

| AC | Status | Gap |
|----|--------|-----|
| AC1–AC4, AC6, AC7, AC8 | SUDAH (empiris) | tidak ada implementasi baru, hanya test |
| AC5 | SUDAH | jalur dispatch "invoice jatuh tempo" → `due_today()` (command_handler.py:405-407) |
| due_day (Q2) | GAP | `invoice_report.py:168-169` → implementasikan hari ke-N bulan berjalan |
| Exact match (Q3) | GAP | filter record masih substring (invoice_report.py:223-226) → ubah ke equality casefold pada agent/sheet |
| Alias tenggang (Q4) | GAP | tambah "tenggang" pada alias invoice (intent_parser.py:22) dan matcher jatuh tempo (61-68, 285) |
| Test | GAP | belum ada regression test for slot + varian kontrol |

## Pilihan Teknis

### Mikro-pilihan due_day
- A. `date(today().year, today().month, N)` + fail-closed bila N > jumlah
  hari bulan berjalan → **DIPILIH** (keputusan Q2).
- B. Keep FAILED → ditolak (keputusan Q2).

### Mikro-pilihan exact match
- A. Validasi exact terhadap `list_sheets` (sudah ada, 209-218) + filter
  record dengan equality casefold pada `agent`/`sheet` → **DIPILIH**.
- B. Substring tetap → ditolak (keputusan Q3; risiko overmatch lintas-agen).
- Catatan: `sub_agent` (kolom B) TIDAK menjadi kunci filter; konsisten
  dengan `resolve_agent` (ledger.py:229-231). Efek bagi "CIPONDOH GROUP"
  tetap bekerja bila user menyebut nama sheet lengkap; mencetak "cipondoh"
  → fail-closed "tidak ditemukan". Perlu verifikasi bila ini tidak diinginkan.

### Mikro-pilihan alias "tenggang"
- A. Tambah ke `_ENTITIES["invoice"]` + matcher INVOICE_DUE + matcher
  due_day → **DIPILIH** (keputusan Q4).
- B. Tanpa tenggang → ditolak.

## Risiko & Mitigasi
- **R1 Rekursi**: perubahan matcher dapat mengubah frasa yang sebelumnya
  masuk REPORT → pastikan guard raw_text (command_handler.py:1591) utuh;
  regression test varian AC6.
- **R2 Overmatch berkurang**: exact match mengubah hasil untuk nama parsial
  ("citra" → "citra abadi"): sekarang fail-closed. Ini sesuai keputusan Q3.
- **R3 due_day lintas bulan**: hari ke-N dihitung bulan berjalan
  (`date.today()`); user mungkin memaksudkan bulan lain → tidak ada info,
  fail-closed untuk N tidak valid. "Perlu verifikasi" bila perlu support
  bulan eksplisit.
- **R4 Perubahan heading**: jalur NL tanpa slot tetap `LAPORAN INVOICE`,
  polos `INVOICE JATUH TEMPO` — hanya teks, bukan data.

## Non-goal
- Tidak mengubah `apps_script/Code.gs`.
- Tidak mengubah schema Spreadsheet A/B/C.
- Tidak menambah akses Google Sheets langsung.
- Tidak memakai LLM untuk intent transaksi.
- Tidak menyentuh `response_validator.py` whitelist / `chatbot/*` path tes
  (G9 — di luar scope; catat di remaining risks).
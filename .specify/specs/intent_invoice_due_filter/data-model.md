# Data Model: intent_invoice_due_filter

Tidak ada penambahan/perubahan schema Spreadsheet A/B/C. Dokumen ini hanya
mendokumentasikan entitas & relasi yang dipakai fitur (read-only).

## Entitas

### ParsedIntent (runtime, bukan persisted)
- `action`: str (`INVOICE_DUE` / `REPORT`)
- `entity`: str = "invoice"
- `parameter`: str | None — nilai slot ("kamal", "25-09-2026", "kemarin",
  "25")
- `parameter_type`: str | None — `name` / `date` / `due_day` / `yesterday` /
  `today` / None
- `filters`: dict — `{"due": True}`, `{"nama_customer": "kamal"}`
- Sumber: `src/whatsapp/natural_language/intent_parser.py:8-16`

### Batch Invoice (dari Spreadsheet B via Apps Script)
Diadaptasi `BInvoiceLedgerAdapter`:
- `agent`: nama agen (kolom A)
- `sheet`: nama sheet = kunci agen (ledger.py:211-215, 282-283)
- `sub_agent`: isi kolom B (ledger.py:200-201) — BUKAN kunci filter
- `invoice_marker`: "TERBITKAN INVOICE" / "LUNAS"
- `outstanding`: piutang berjalan
- `due_note`: kolom H "CATATAN JATUH TEMPO" (ISO/serial/format tanggal)
- Relasi: `sheet` ≡ `agent` name pada `list_sheets()`
- Due = `marker == "TERBITKAN INVOICE"` atau `outstanding > 0`
  (`src/reports/invoice_report.py:85-89`)

## Relasi & Aturan
- Nama customer/agen → kunci: **exact equality case-insensitive** terhadap
  `agent`/`sheet` (keputusan Q3); tidak termasuk `sub_agent`.
- Tanggal → membandingkan `due_note` (kolom H) yang diparse `_parse_due`
  (keputusan Q1).
- `due_day` → `date(today.year, today.month, N)`; fail-closed bila N invalid
  pada bulan berjalan (keputusan Q2).
- Tidak ada master "customer" terpisah (`WORKSHEETS["customer"] = None`,
  constants.py:66) — agen = nama sheet.

## Konvensi
- Normalisasi teks: lowercase (`intent_parser.py:32-34`); casefold saat
  pencocokan nama (`invoice_report.py:197,200`).
- Tanggal render: `%d-%m-%Y`.
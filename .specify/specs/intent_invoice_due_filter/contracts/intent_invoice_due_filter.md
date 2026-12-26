# Contract: Intent INVOICE_DUE → InvoiceReport.generate

## Nama
`IntentParser.parse` (INVOICE_DUE) → `_execute_rule_intent` →
`InvoiceReport.generate`

## Input (natural language, lowercase-normalized)
Frasa dengan matcher `(jatuh tempo|tempo|tenggang)` + (invoice|faktur|
tagihan|tenggang|laporan|report|data|daftar|list) − guard input-penjualan.

## ParsedIntent (keluaran parser)
```
action = "INVOICE_DUE", entity = "invoice"
parameter       | parameter_type   | filters
----------------|------------------|------------------------
"kamal"         | "name"           | due=True, nama_customer="kamal"
"25-09-2026"    | "date"           | due=True
"25"            | "due_day"        | due=True
"kemarin"       | "yesterday"      | due=True
"hari ini"      | "today"          | due=True
None            | None             | due=True
```

## InvoiceReport.generate(parameter, parameter_type, filters=None)
Semantik filter (lih. keputusan Q1–Q3):
- `name` / `filters["nama_customer"]`: validasi exact terhadap
  `service.list_sheets()`; tidak match → FAILED "Customer/Agen <x> tidak
  ditemukan." Tidak ada fallback ke seluruh daftar.
- `due_day`: `N` → `date(today().year, today().month, N)`; N invalid (mis.
  31 di bulan 30 hari) → FAILED pesan jelas.
- `yesterday` / `today` / `date`: target tanggal terhadap `due_note`.
- Tanpa slot: `due_today()` (via dispatch jalur polos) atau generate tanpa
  filter → seluruh daftar due.

## Output
- SUCCESS: `{"status":"SUCCESS","message":<teks}, data tidak wajib`
- FAILED (fail-closed): `{"status":"FAILED","message":"❌ ..."}`
- Response UI: heading `🧾 LAPORAN INVOICE`, konteks `👤 Customer/Agen`,
  `📅 Tanggal`, `📅 Periode`, blok `📋 INVOICE BATCH #i`.
- Konsisten dengan kontrak global `{ok, message/error, data}` di
  level route (whatsapp_live.py / openclaw.py).

## Error
| Kondisi | Status | Pesan |
|---------|--------|-------|
| Customer tidak ditemukan (exact) | FAILED | `❌ Customer/Agen <x> tidak ditemukan.` |
| due_day hari invalid bulan berjalan | FAILED | pesan jelas dengan nama bulan |
| Tidak ada data untuk filter | SUCCESS | `📭 Tidak ada data invoice ...` |
| Input tak dikenali | ERROR (handler) | `Perintah tidak dikenali` |

## Contoh
Input: "laporan invoice jatuh tempo customer kamal"
→ parse: INVOICE_DUE `("kamal","name")` `{nama_customer:"kamal",due:True}`
→ generate: validasi exact "KAMAL" ∈ list_sheets ✓ → records KAMAL only →
render dengan baris `👤 Customer/Agen: kamal`.

Input: "invoice jatuh tempo tanggal 25 september" (bulan jalan, tanpa tahun)
→ "tanggal 25" + no year → depends: dengan decade `due_day="25"` →
generate resolusi `date(today.year, today.month, 25)`.
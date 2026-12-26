# Konstitusi Proyek ChatBot-MPA ERP (SISTADIM)

Konstitusi ini adalah aturan tertinggi proyek. Konstitusi supersedes semua
praktik lain; amendemen memerlukan dokumentasi, persetujuan, dan migration plan.

## Prinsip Inti

### I. Schema Spreadsheet A/B/C adalah IMMUTABLE
Tidak boleh menambah, menghapus, atau me-rename sheet/kolom pada
Spreadsheet A (Security & ERP Control), B (Commercial), C (Operational).
Semua akses data menggunakan adapter yang memetakan struktur yang ada.

### II. WRITE wajib melalui Apps Script
FastAPI dilarang menulis langsung ke Google Sheets. Apps Script adalah
bridge resmi untuk semua mutasi. Pertahankan LockService, transaction
journal, dan TX_WRITE / TX_ROLLBACK / TX_RECOVERY. Physical delete
transaksi dilarang; koreksi memakai REVERSAL / ADJUSTMENT / VOID / CANCEL.

### III. READ via Apps Script; direct Sheets API = MIGRATION PLAN
Baseline READ melalui Apps Script. Direct Sheets API untuk READ hanya
dizinkan sebagai migration plan dan hanya jika seluruh prerequisite
terpenuhi (credential & cloud config, scope & quota, security approval,
regression test contract, rollback jelas).

### IV. Intent transaksi (mutation) memakai parser strict rule-based Regex
Deterministik dan fail-closed. DILARANG memakai LLM untuk menentukan
intent mutation. Output LLM selalu UNTRUSTED ACTION PROPOSAL sampai lolos
schema, auth, authorization, scope, business validation, confirmation,
idempotency.

### V. OpenClaw = Primary NLU untuk READ, DILARANG mutation langsung
OpenClaw boleh memahami NL, mendeteksi intent READ, ekstraksi entity,
conversation context, clarification, dan proposal aksi terstruktur.
OpenClaw DILARANG mengakses Apps Script / Google Sheets langsung,
menentukan permission/RBAC, dan memercayai user_id/role/scope dari payload.

### VI. Response contract konsisten
Sukses: `{"ok": true, "message": "...", "data": {...}}`
Gagal: `{"ok": false, "error": "..."}`
Semua API, chat handler, dan report harus mematuhi kontrak ini.

### VII. Audit wajib pada setiap mutasi
CREATE, UPDATE, APPROVE, POST, PAY, CANCEL, VOID, REVERSAL harus tercatat
di audit_log (siapa, kapan, action, request, before, after, reason).
Mutasi tidak boleh dianggap berhasil jika audit yang diwajibkan gagal.

### VIII. Idempotency transaksi wajib
Persistent atomic idempotency untuk operasi berisiko terduplikasi.
Request yang sama tidak boleh membuat transaksi ganda.

### IX. Fail-closed
Jika data tidak cukup / tidak jelas, tolak dengan pesan yang jelas.
Bila user menyebut filter dan tidak ada hasil yang valid, JANGAN diam-diam
fallback ke seluruh daftar.

### X. Tidak boleh ada authentication/role/permission bypass
Access decision selalu berasal dari canonical Authorization/RBAC engine.
Scope selalu diperiksa terhadap objek/tenant. Tidak ada JWT fallback
secret dan tidak ada hardcode secret.

### XI. Cache bukan source of truth
Cache data bisnis wajib TTL, bounded size, ownership, dan invalidation
strategy. Setelah write sukses, invalidate cache yang terpengaruh.

### XII. Write timeout tanpa outcome = UNKNOWN_WRITE_OUTCOME
Jangan eksekusi ulang mutasi non-idempotent secara membabi buta.

### XIII. Consistency First
Jangan menciptakan alur paralel yang tidak konsisten, jangan
memperdagangkan satu bug dengan bug lain, jangan menukar performa dengan
korupsi data, dan jangan mengklaim sukses tanpa verifikasi.

### XIV. Measurement sebelum optimasi
Jangan mengejar optimasi sebelum mengukur bottleneck. Benchmarks yang
tidak diukur TIDAK boleh dilaporkan sebagai angka nyata.

### XV. Minimum change surface
Perbaiki root cause dengan perubahan terkecil yang aman, backward-
compatible, dan dapat diuji. Preserve working behavior dari varian yang
sudah berjalan.

## Batasan Tambahan

- Intent parser wajib strict rule-based Regex untuk intent transaksi.
- Webhook WhatsApp diverifikasi; auto-login memakai identity backend,
  bukan nomor sebagai password.
- Invoice Gate wajib enforcement, bukan sekadar validator.
- Transaction POSTED tidak boleh dihapus langsung.
- Log dilarang memuat password, JWT, token, secret, API key.

## Alur Kerja & Quality Gate

- Spec-driven: spec → plan → tasks → implement; JANGAN lompat step.
- Uji: lint, type-check, unit, integration, build; JANGAN klaim PASS
  tanpa menjalankan command.
- Satu task = satu commit jika memungkinkan; diff diperiksa sebelum
  serah terima.
- Bahasa dokumen: Indonesia lugas; klaim selalu disertai bukti file:line;
  ketidakpastian ditulis persis "Perlu verifikasi."

**Versi**: 1.0 | **Ditetapkan**: 2026-09-23 | **Amendemen terakhir**: -
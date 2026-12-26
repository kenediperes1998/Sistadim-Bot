================================================================
TUJUAN
================================================================

Direktori `src/whatsapp` menyediakan seluruh komponen integrasi
WhatsApp dengan SISTADIM, mencakup:

  - Klien OpenWA (REST).
  - Parser command WhatsApp.
  - Onboarding (login/register).
  - Handler perintah (report + CRUD).
  - Manajemen CRUD via chat.
  - Natural language intent parser (deterministik).
  - Formatter output.
  - Sender (chunking + dedup).
  - Webhook parser & verifier.
  - Request log & fallback queue.
  - Facade UI WhatsApp.

Direktori ini adalah penghubung antara WhatsApp gateway (OpenWA)
dengan logika ERP di `src/services`, `src/reports`, dan
`src/chatbot`.

================================================================
STRUKTUR DIREKTORI
================================================================

src/whatsapp/
├── __init__.py
├── client.py
├── command_handler.py
├── command_parser.py
├── crud.py
├── formatter.py
├── message_normalizer.py
├── onboarding.py
├── request_log.py
├── sender.py
├── ui.py
├── webhook.py
├── commands/
│   ├── __init__.py
│   ├── command_router.py
│   ├── delivery_command.py
│   ├── penjualan_command.py
│   ├── production_command.py
│   ├── receivable_command.py
│   └── report_command.py
├── formatters/
│   ├── __init__.py
│   ├── delivery_formatter.py
│   ├── error_formatter.py
│   ├── penjualan_formatter.py
│   ├── production_formatter.py
│   └── receivable_formatter.py
└── natural_language/
    ├── __init__.py
    ├── command_mapper.py
    └── intent_parser.py

================================================================
DETAIL FILE
================================================================

----------------------------------------------------------------
FILE: src/whatsapp/__init__.py
----------------------------------------------------------------
FUNGSI:
  - Penanda paket `src.whatsapp`.
  - Tidak berisi logika bisnis.

----------------------------------------------------------------
FILE: src/whatsapp/client.py
----------------------------------------------------------------
FUNGSI:
  - Adapter REST OpenWA (WhatsApp gateway) untuk kirim pesan
    dan resolve @lid.

KELAS:
  - WhatsAppAPIError(RuntimeError)

  - WhatsAppClient
      Constructor:
        WhatsAppClient(api_key=None, session_id=None,
                       base_url=None, timeout=None)
          - Semua default dari env: OPENWA_API_KEY,
            OPENWA_SESSION_ID, OPENWA_BASE_URL, OPENWA_TIMEOUT.

      Method:
        - normalize_chat_id(recipient) -> str (staticmethod)
            Normalisasi nomor Indonesia ke "<digit>@c.us".
            Preserve @g.us / @c.us / @lid.
        - send_message(recipient, message) -> dict
            POST /api/sessions/<session_id>/messages/send-text.
        - resolve_contact_phone(contact_id) -> str
            Resolve @lid → nomor telepon.
        - get_session() -> dict
        - start_session() -> dict
        - stop_session() -> dict
        - get_qr() -> dict

      Fungsi internal:
        - _require_config()
        - _request(method, path, payload=None) -> dict

CATATAN:
  - API key hanya untuk OpenWA, tidak untuk Google Sheets.
  - Raise WhatsAppAPIError pada HTTP/URLError/Timeout.

----------------------------------------------------------------
FILE: src/whatsapp/webhook.py
----------------------------------------------------------------
FUNGSI:
  - Verifier dan parser webhook OpenWA.

DATACLASS:
  - WhatsAppEvent (frozen)
      Fields: sender, text, phone_number, provider_sender,
              message_id, timestamp, message_type, session_id,
              idempotency_key, is_group, from_me, raw.

KELAS:
  - WhatsAppWebhook
      Konstanta:
        - MESSAGE_EVENT = "message.received"

      Constructor:
        WhatsAppWebhook(secret=None)
          - Secret default dari OPENWA_WEBHOOK_SECRET.

      Method:
        - verify_signature(raw_body, webhook_secret=None,
                           hmac_signature=None) -> bool
            Prioritas: X-Webhook-Secret (shared secret) >
            X-OpenWA-Signature (HMAC-SHA256).
            Bila tidak ada secret: tolak di production, izinkan
            di development.
        - parse(payload) -> WhatsAppEvent | None
            Mendukung OpenWA v5 ({event, sessionId, data}) dan
            legacy ({event, sessionId, payload.message}).
            Skip fromMe, non-text, tanpa sender.
        - receive(payload) -> str

      Fungsi internal:
        - _normalize_sender(sender) -> str
        - _first_nonempty(*values) -> str
        - _message_type(message) -> str

CATATAN:
  - In group messages, identity_sender = author.

----------------------------------------------------------------
FILE: src/whatsapp/sender.py
----------------------------------------------------------------
FUNGSI:
  - Sender WhatsApp dengan chunking & anti-duplikasi.

KONSTANTA:
  - MAX_MESSAGE_CHARS = 4000
  - DEDUP_WINDOW_SECONDS = 2.0
  - _DEDUP_CACHE_MAX = 4096

FUNGSI:
  - chunk_message(text, limit=MAX_MESSAGE_CHARS) -> list[str]
      Pecah pesan panjang di batas baris/spasi.

KELAS:
  - WhatsAppSender
      Constructor:
        WhatsAppSender(client=None)

      Method:
        - send(recipient_or_response, message=None)
            Jika message None → ekstrak dari OutputResponse.
            Dedup: (recipient, sha256(content)) dalam 2 detik.
            Kirim per chunk via client.send_message.

      Fungsi internal:
        - _digest(recipient, content) -> (recipient, hash)
        - _mark_sent(key)
        - _is_duplicate(key) -> bool

CATATAN:
  - OpenWA v5 membatasi teks per message 4096 karakter.

----------------------------------------------------------------
FILE: src/whatsapp/request_log.py
----------------------------------------------------------------
FUNGSI:
  - Log request & fallback queue untuk Chat & Request
    Processing.

KONSTANTA:
  - PERMANENT_ERROR_CODES
  - _FALLBACK_DIR/_PATH/_DEAD_PATH
  - _FALLBACK_RETRY_INTERVAL, _FALLBACK_MAX_ATTEMPTS,
    _FALLBACK_BACKOFF_*
  - _VALID_REQUEST_STATUS
  - _TERMINAL_REQUEST_STATUS
  - REQUEST_STATUS_FLOW:
      RECEIVED   → {PROCESSING, SUCCESS, FAILED, REJECTED}
      PROCESSING → {SUCCESS, FAILED, REJECTED}
      SUCCESS    → {}
      FAILED     → {}
      REJECTED   → {}

FUNGSI:
  - validate_transition(current, target) -> str
  - normalize_status(status) -> str
  - log_chat_received(...)
  - log_request_received(...)
  - log_request_processing(...)
  - log_request_final(...)
  - log_trace(...)
  - find_successful_request(request_id) -> dict | None
  - find_request(request_id) -> dict | None

ENQUEUE (dengan fallback queue):
  - enqueue_request_received(...)
  - enqueue_request_processing(...)
  - enqueue_request_final(...)

FUNGSI INTERNAL:
  - _fallback_write(kind, payload, error)
  - _ensure_background_flusher()
  - _fallback_flush_loop()
  - _flush_fallback_once()
  - _append_dead(entries)
  - _backoff_seconds(attempts) -> float
  - _permanent_code(exc) -> str | None
  - _request(operation, worksheet, **kwargs)
  - _extract_request_id(kwargs) -> str | None
  - _read_current_status(request_id) -> str | None
  - update_request_status(...)
  - _with_response_text(row, request_id) -> dict

CATATAN:
  - Fallback file JSONL jika gateway down.
  - Background flusher menyinkronkan fallback ke gateway.
  - Error permanen dikirim ke dead-letter.
  - Logging tidak didelegasikan ke daemon threads (kecuali
    flusher).

----------------------------------------------------------------
FILE: src/whatsapp/command_parser.py
----------------------------------------------------------------
FUNGSI:
  - Parser command WhatsApp kanonik.
  - Satu-satunya sumber perilaku parser.

DATACLASS:
  - WhatsAppCommand
      Fields: command, parameter, parameter_type, entity,
              record_id, data.

KONSTANTA:
  - VALID_COMMANDS
      {laporan pengiriman, laporan produksi, laporan penjualan,
       laporan piutang, laporan pembayaran, list belum
       pembayaran, invoice jatuh tempo}
  - PARAMETER_COMMANDS

FUNGSI:
  - _normalize_message(message) -> str
  - _parse_parameter(value) -> (value, parameter_type)
  - parse_command(message) -> WhatsAppCommand
      Raise ValueError untuk command tidak dikenali.
  - is_report_command(command) -> bool
  - is_crud_command(command) -> bool

CATATAN:
  - [FIX D-01] Fungsi is_report_command / is_crud_command
    dipindahkan ke file ini agar modul canonical tunggal.

----------------------------------------------------------------
FILE: src/whatsapp/message_normalizer.py
----------------------------------------------------------------
FUNGSI:
  - Normalisasi IncomingMessage sebelum diproses.

KELAS:
  - MessageNormalizer
      Method:
        - normalize(message) -> IncomingMessage
            Membersihkan sender dan text.

      Fungsi internal:
        - _normalize_sender(sender) -> str
            Hapus karakter pemisah (spasi, -, (, )).
        - _normalize_text(text) -> str
            Trim + rapikan spasi.

----------------------------------------------------------------
FILE: src/whatsapp/ui.py
----------------------------------------------------------------
FUNGSI:
  - Facade UI WhatsApp (kompatibilitas).
  - Seluruh literal teks/emoji sekarang tinggal di `src.ui`.

KELAS:
  - WhatsAppUI
      Method (staticmethod):
        - welcome() -> str
        - main_menu() -> str
        - operational_menu() -> str
        - data_menu(title, items) -> str
        - crud_menu() -> str

CATATAN:
  - Semua method delegasi ke `src.ui.templates`.
  - Output identik dengan versi sebelumnya.

----------------------------------------------------------------
FILE: src/whatsapp/formatter.py
----------------------------------------------------------------
FUNGSI:
  - Formatter output WhatsApp.

FUNGSI:
  - format_whatsapp(response: OutputResponse) -> str
      Return `response.content`.

KELAS:
  - WhatsAppFormatter
      Method:
        - format(report_type, result) -> str
            Panggil `format_output` dari `src.formatters`.

----------------------------------------------------------------
FILE: src/whatsapp/onboarding.py
----------------------------------------------------------------
FUNGSI:
  - Onboarding WhatsApp: login atau registrasi sampai
    AUTHENTICATED.

KELAS:
  - OnboardingHandler
      Konstanta:
        - REGISTRATION_KEYWORDS
        - LOGOUT_KEYWORDS
        - CANCEL_KEYWORDS

      Constructor:
        OnboardingHandler(auth_service=None, authentication=None,
                          session_manager=None, user_service=None,
                          registration_role_id=None,
                          access_manager=None)

      Method publik:
        - start(sender) -> str
        - start_registration(sender) -> str
        - handle(sender, text) -> dict | None
            State machine:
              WAITING_ACCOUNT → YA/TIDAK
              WAITING_USERNAME → username
              WAITING_PASSWORD → password
              WAITING_REGISTER_NAMA → nama
              WAITING_REGISTER_USERNAME → username
              WAITING_REGISTER_PASSWORD → password
              WAITING_REGISTER_JABATAN → nomor role
              WAITING_REGISTER_CONFIRM → SIMPAN / BATAL
              AUTHENTICATED → selesai
        - auto_login_registered_user(sender, user=None, *,
                                     nomor_whatsapp=None) -> dict
            Auto-login via nomor WhatsApp (trust factor).
        - mark_authenticated(sender, session=None)
        - is_authenticated(sender) -> bool
        - reset(sender) -> None
        - get_state(sender) -> ConversationState

      Fungsi internal:
        - _get_login_prompt()
        - _get_password_prompt()
        - _get_confirm_prompt()
        - _get_available_roles() -> list[dict]
        - _role_names() -> list[str]
        - _response(sender, status, message) -> dict
        - _authenticated_response(...)
        - _authenticate(username, password)
        - _create_session(user, sender)
        - _logout(sender)

CATATAN:
  - Registration role list konsisten dengan
    _SELF_REGISTER_BLOCKED_ROLE_IDS.
  - ROLE006 (Ketua Produksi) → auto-route ke Input Produksi
    setelah login.

----------------------------------------------------------------
FILE: src/whatsapp/command_handler.py
----------------------------------------------------------------
FUNGSI:
  - Command handler V03 dengan menu angka & input step-by-step.
  - Menggabungkan report, CRUD, NLU, dan fallback.

KELAS:
  - WhatsAppCommandHandler
      Constructor:
        WhatsAppCommandHandler(repository, user_service=None,
                               access_manager=None,
                               session_manager=None)

      Properti lazy:
        - delivery_report, production_report, penerimaan_report,
          invoice_report, piutang_report, receivable_report,
          penjualan_report, pembayaran_report, riject_report,
          cctv_report

      Method publik:
        - check_identity(sender)
        - handle_event(event)
        - handle(command) -> dict | str
        - _handle_input_produksi(sender, text)
        - _handle_input_penjualan(sender, text)
        - _handle_input_pengiriman(sender, text)
        - _handle_input_pembayaran(sender, text)
        - _handle_validasi_cctv(sender, text)

      Method NLU:
        - _get_nlu_pipeline() -> NLUPipeline
        - _execute_nlu_result(command, sender, raw, result)

      Fungsi internal:
        - _command_name(command) (staticmethod)
        - _greeting_response(sender, raw, clear_context=False)
        - _get_user_id(sender)
        - _handle_logout(sender)
        - _show_menu(), _show_operasional_menu(),
          _data_menu, _show_laporan_menu,
          _show_kelola_menu, _show_hapus_menu
        - _authorize_report(user_id, permission_code)
        - _handle_data_submenu(sender, raw, context)
        - _start_generic_crud_flow(sender, user_id, op, entity)
        - _handle_generic_crud_context(sender, raw, context)
        - _format_crud_data(data), _format_daftar(entity, data)
        - _show_help()
        - _handle_whoami(user_id, sender)
        - _resolve_rule_intent(raw_text)
        - _execute_rule_intent(command, sender, raw, parsed)
        - _get_intent_pattern_resolver()
        - _get_intent_parser()
        - _get_command_interpreter()
        - _get_memory_manager()
        - _remember_unrecognized(sender, raw)

CATATAN:
  - [FIX C-01] Import report diperbaiki:
      PengirimanReport → DeliveryReport
      ProduksiReport   → ProductionReport
      PendapatanReport → PenerimaanReport
  - NLU pipeline L1-L4 (L4 = Gemini) dipanggil sebagai last
    resort.
  - Step-by-step input produksi (10 langkah), penjualan (7),
    pengiriman (6), pembayaran (3).

----------------------------------------------------------------
FILE: src/whatsapp/crud.py
----------------------------------------------------------------
FUNGSI:
  - CRUD command handler WhatsApp.
  - Mendukung alias English ↔ Indonesia (Point A.4–A.8).

DATACLASS:
  - CrudCommand
      Fields: operation, entity, record_id, data, confirmed,
              filters.

KELAS:
  - WhatsAppCrud
      Konstanta:
        - MENU_ENTITIES
        - CRUD_ENTITIES
        - A_ENTITY_CONFIG
        - MUTABLE_ENTITIES
        - DERIVED_ENTITIES
        - PERMISSION_MODULE_MAP
        - DELETE_PERMISSION_ACTION

      Constructor:
        WhatsAppCrud(user_service=None, access_manager=None,
                     services=None)

      Method (classmethod):
        - menu() -> str
        - entity_menu() -> str
        - resolve_entity(value) -> str | None
        - resolve_action(value) -> str | None

      Method publik:
        - execute(command, *, user_id) -> dict
            Alur:
              1. Resolve action & entity.
              2. HELP/MENU → return.
              3. Validasi action/entity.
              4. _scope_from_command.
              5. _authorize.
              6. Cek DERIVED_ENTITIES untuk CREATE/UPDATE/DELETE
                 (raise ValueError).
              7. Cek DELETE confirmation.
              8. Baca `before` untuk UPDATE/DELETE.
              9. Panggil service.create / read / update / delete.
             10. Audit (jika mutasi).
             11. Return dict dengan flow list.

      Method internal:
        - _service(entity)
        - _audit(...)
        - _scope_from_command(command)
        - _authorize(user_id, entity, action, *, scope)
        - parse(text) (staticmethod)
        - _safe(value) (staticmethod)

KELAS HELPER:
  - _UserServiceAdapter
  - _RepositoryAdapter
  - _DerivedAdapter

CATATAN:
  - Product adalah derived entity; READ aktif, WRITE ditolak.
  - `_audit` menggunakan AuditRepository untuk mencatat
    operasi mutasi.

----------------------------------------------------------------
FILE: src/whatsapp/natural_language/__init__.py
----------------------------------------------------------------
FUNGSI:
  - Penanda paket.
  - Mengekspor IntentParser, ParsedIntent, CommandMapper,
    MappedCommand, NaturalLanguageResolver.

----------------------------------------------------------------
FILE: src/whatsapp/natural_language/intent_parser.py
----------------------------------------------------------------
FUNGSI:
  - Parser intent deterministik bahasa Indonesia.

DATACLASS:
  - ParsedIntent (frozen)
      Fields: action, entity, parameter, parameter_type,
              record_id, data, filters.

KELAS:
  - IntentParser
      Konstanta:
        - _ENTITIES: mapping entity → alias.
        - _GREETINGS (regex)
        - _NAME_STOPWORDS
        - _INPUT_PATTERNS
        - _INPUT_ENTITY_MAP

      Method:
        - parse(text) -> ParsedIntent | None
            Alur deteksi intent:
              1. GREETING / LOGOUT / HELP / MENU.
              2. CRUD user khusus (dB_users).
              3. WHOAMI.
              4. INVOICE_DUE (jatuh tempo).
              5. REPORT (laporan).
              6. REPORT dengan entity saja.
              7. INPUT (input data).
              8. CRUD generik.
              9. Query report.

      Fungsi internal:
        - _normalize(text)
        - _clean_name(value)
        - _extract_json_block(value) (staticmethod)
        - _parse_crud(value)
        - _extract_record_id(value, entity)
        - _extract_fields(value, entity)
        - _find_parameter(value)
        - _find_filters(value, entity)
        - _extract_piutang_filters(value)
        - _find_entity(value)

CATATAN:
  - Mendukung CRUD via WhatsApp dengan payload JSON
    terstruktur.
  - Stopwords mencegah "agen ya" menjadi nama customer.

----------------------------------------------------------------
FILE: src/whatsapp/natural_language/command_mapper.py
----------------------------------------------------------------
FUNGSI:
  - Map neutral intents ke command handler aktif.

DATACLASS:
  - MappedCommand (frozen)
      Fields: command, parameter, parameter_type.

KELAS:
  - CommandMapper
      Method:
        - map(intent) -> MappedCommand | None
            Mapping:
              LOGOUT     → "logout"
              HELP       → "help"
              MENU       → "menu"
              REPORT_MENU → "laporan"
              UNPAID_LIST → "list belum pembayaran"
              INVOICE_DUE → "invoice jatuh tempo"
              INPUT      → "input <entity>"
              REPORT     → "laporan <entity>"
              UPDATE     → "kelola data"
              DELETE     → "hapus data"

  - NaturalLanguageResolver
      Constructor:
        NaturalLanguageResolver()
      Method:
        - resolve(text) -> (command, parameter, parameter_type)
          | None

----------------------------------------------------------------
FILE: src/whatsapp/commands/__init__.py
----------------------------------------------------------------
FUNGSI:
  - Penanda paket `src.whatsapp.commands`.

----------------------------------------------------------------
FILE: src/whatsapp/commands/command_router.py
----------------------------------------------------------------
FUNGSI:
  - Router command WhatsApp.
  - Menentukan handler berdasarkan command yang sudah
    dinormalisasi.

KELAS:
  - CommandRouter
      Constructor:
        CommandRouter(handlers=None)
      Method:
        - register(command, handler) -> self
        - resolve(command) -> Callable
        - dispatch(command) -> Any

CATATAN:
  - Tidak menjalankan business logic.

----------------------------------------------------------------
FILE: src/whatsapp/commands/delivery_command.py
----------------------------------------------------------------
FUNGSI:
  - Command handler untuk laporan pengiriman.

KELAS:
  - DeliveryCommand
      Method:
        - execute(parameter=None, parameter_type=None) -> dict

----------------------------------------------------------------
FILE: src/whatsapp/commands/penjualan_command.py
----------------------------------------------------------------
FUNGSI:
  - Command handler untuk penjualan.

KELAS:
  - PenjualanCommand
      Method:
        - list() -> list[dict]

----------------------------------------------------------------
FILE: src/whatsapp/commands/production_command.py
----------------------------------------------------------------
FUNGSI:
  - Command handler untuk produksi.

KELAS:
  - ProductionCommand
      Method:
        - execute(parameter=None, parameter_type=None) -> dict

----------------------------------------------------------------
FILE: src/whatsapp/commands/receivable_command.py
----------------------------------------------------------------
FUNGSI:
  - Command handler untuk piutang/receivable.

KELAS:
  - ReceivableCommand
      Method:
        - execute(parameter=None, parameter_type=None) -> dict

----------------------------------------------------------------
FILE: src/whatsapp/commands/report_command.py
----------------------------------------------------------------
FUNGSI:
  - Command handler generik untuk report.

KELAS:
  - ReportCommand
      Method:
        - execute(report_type, parameter=None,
                  parameter_type=None) -> dict

----------------------------------------------------------------
FILE: src/whatsapp/formatters/__init__.py
----------------------------------------------------------------
FUNGSI:
  - Penanda paket `src.whatsapp.formatters`.

----------------------------------------------------------------
FILE: src/whatsapp/formatters/delivery_formatter.py
----------------------------------------------------------------
FUNGSI:
  - Formatter untuk report delivery.

FUNGSI:
  - format_delivery(result) -> str
      Panggil `format_output('delivery', result)`.

----------------------------------------------------------------
FILE: src/whatsapp/formatters/error_formatter.py
----------------------------------------------------------------
FUNGSI:
  - Formatter untuk pesan error.

FUNGSI:
  - format_error(message, code="ERROR") -> str
      Return "<code>: <message>".

----------------------------------------------------------------
FILE: src/whatsapp/formatters/penjualan_formatter.py
----------------------------------------------------------------
FUNGSI:
  - Formatter khusus laporan penjualan.

KONSTANTA:
  - PRODUCT_COLUMNS

FUNGSI:
  - format_penjualan(result) -> str
      Menyusun blok laporan penjualan per transaksi.
      Mendukung row dict langsung atau {data: [...]}.

CATATAN:
  - Menggunakan helper dari `src.ui` untuk emoji, separator,
    format_idr, format_date, dll.

----------------------------------------------------------------
FILE: src/whatsapp/formatters/production_formatter.py
----------------------------------------------------------------
FUNGSI:
  - Formatter untuk report production.

FUNGSI:
  - format_production(result) -> str
      Panggil `format_output('production', result)`.

----------------------------------------------------------------
FILE: src/whatsapp/formatters/receivable_formatter.py
----------------------------------------------------------------
FUNGSI:
  - Formatter untuk report receivable.

FUNGSI:
  - format_receivable(result) -> str
      Panggil `format_output('receivable', result)`.

================================================================
ALUR PESAN WHATSAPP
================================================================

PESAN MASUK
-----------
1. OpenWA mengirim webhook POST /whatsapp/webhook.
2. `api/routes/whatsapp_live.py` memvalidasi header
   (X-Webhook-Secret / X-OpenWA-Signature).
3. `WhatsAppWebhook.parse` menghasilkan WhatsAppEvent.
4. Dedup via `_is_duplicate_event`.
5. Job dimasukkan ke worker queue → HTTP 200 accepted.

PEMROSESAN DI WORKER
--------------------
1. Resolve identitas nomor:
     - Coba `resolve_identity_phone` (JID biasa).
     - Coba `client.resolve_contact_phone` (untuk @lid).
2. Cek request idempotency (find_request).
3. Log RECEIVED + PROCESSING via enqueue_request_*.
4. Cek auto-login jika belum authenticated.
5. Dispatch:
     - Greeting → greeting_response.
     - Onboarding state → OnboardingHandler.
     - Authenticated → WhatsAppCommandHandler.handle(command).

PEMROSESAN COMMAND
------------------
1. `handle(command)`:
     - Cek greeting / context menu / input step-by-step.
     - Resolve command_name via IntentParser deterministik.
     - Cek report commands → panggil report.
     - Cek CRUD commands → WhatsAppCrud.execute.
     - Fallback NLU pipeline L1-L4.
     - Unknown → _unknown_command.
2. Response text dikirim via `WhatsAppSender.send`.
3. Log final via enqueue_request_final.

RESPON KELUAR
-------------
1. `WhatsAppSender.send(recipient, message)`:
     - Chunking 4000 karakter.
     - Dedup 2 detik per (recipient, content hash).
2. `WhatsAppClient.send_message` → POST OpenWA REST.

================================================================
CATATAN UMUM
================================================================

1. Direktori `src/whatsapp` adalah penghubung WhatsApp ↔ ERP.
2. Literal emoji/separator TIDAK boleh ditulis di sini; gunakan
   `src.ui`.
3. Semua report memakai `src/reports/*`.
4. Semua CRUD memakai `WhatsAppCrud` yang men-delegasi ke
   service/repository.
5. NLU deterministik + fuzzy + Gemini (L1-L4) tersedia via
   `NLUPipeline`.
6. Anti-duplikasi webhook: message_id + short dedup window.
7. Fallback queue lokal (JSONL) untuk request log jika gateway
   down.
8. Semua flow fail-closed: audit gagal = operasi gagal.
9. Identitas aktor selalu dari session server, bukan dari
   WhatsApp sender mentah.
10. Facade `WhatsAppUI` mempertahankan API lama untuk
    kompatibilitas.

================================================================
SELESAI
================================================================
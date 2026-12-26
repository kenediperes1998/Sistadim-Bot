================================================================
TUJUAN
================================================================

Direktori `src/chatbot` menyediakan lapisan orkestrasi percakapan
(chatbot orchestration) untuk SISTADIM. Modul di dalamnya
menggabungkan autentikasi, session, routing intent, CRUD menu,
konteks percakapan, memori user, dan pembentukan respons.

Direktori ini berada di atas `src/whatsapp` dan `src/ai`, tetapi
di bawah entry point webhook. Fokus utamanya:

  - Mengatur alur pesan masuk dari user (WhatsApp) hingga
    respons keluar.
  - Menjaga konteks percakapan jangka pendek (per sender).
  - Menyediakan menu CRUD interaktif (CREATE/READ/UPDATE/DELETE).
  - Melakukan routing perintah berbasis intent deterministik.
  - Menyimpan dan memuat memori user (in-memory).
  - Membangun OutputResponse dari hasil bisnis.

Tidak ada eksekusi transaksi langsung di lapisan ini; semua
eksekusi didelegasikan ke `src/whatsapp` dan `src/services`.

================================================================
STRUKTUR DIREKTORI
================================================================

src/chatbot/
├── __init__.py
├── application.py
├── command_handler.py
├── command_parser.py
├── context_manager.py
├── conversation_context.py
├── conversation_state.py
├── crud_menu.py
├── crud_service.py
├── intent.py
├── intent_router.py
├── llm.py
├── memory.py
├── message_parser.py
└── response_builder.py

================================================================
DETAIL FILE
================================================================

----------------------------------------------------------------
FILE: src/chatbot/__init__.py
----------------------------------------------------------------
FUNGSI:
  - Penanda paket `src.chatbot`.
  - Tidak berisi logika bisnis.

----------------------------------------------------------------
FILE: src/chatbot/application.py
----------------------------------------------------------------
FUNGSI:
  - Orkestrator utama chatbot.
  - Menggabungkan autentikasi, session, onboarding, CRUD,
    laporan, AI intent, memori user, dan formatting WhatsApp.

KELAS:
  - ChatResult (dataclass)
      Atribut: response, text, command.

  - ChatBotApplication
      Konstanta:
        - REPORT_COMMANDS: daftar perintah laporan yang didukung.

      Constructor:
        ChatBotApplication(
          repository,
          intent_router=None,
          message_parser=None,
          command_handler=None,
          response_builder=None,
          auth_service=None,
          context_manager=None,
          session_manager=None,
          authentication=None,
          onboarding=None,
          user_service=None,
          access_manager=None,
          crud_service=None,
          crud_menu=None,
          memory_manager=None,
          intent_trainer=None,
          registration_role_id=None,
        )

      Properti:
        - memory_manager (lazy)
        - intent_trainer (lazy)

      Method publik:
        - handle_text(text, sender=None) -> ChatResult
            Proses teks dari user yang sudah authenticated melalui
            IntentRouter + CommandHandler.
        - handle_payload(payload) -> ChatResult
            Entry point utama dari webhook WhatsApp.
            Alur:
              1. Parse payload via MessageParser.
              2. Cek session aktif.
              3. Jika session ada → handle_authenticated_message.
              4. Jika state onboarding → OnboardingHandler.
              5. Jika user terdaftar tapi belum login → auto-login
                 via nomor WhatsApp.
        - get_session(sender) -> Session | None
        - is_authenticated(sender) -> bool
        - logout(sender) -> bool

      Method internal:
        - _handle_authenticated_message(sender, text, session)
        - _handle_report_command(...)
        - _logout_result(sender)
        - _update_memory_and_train(sender, user_input, result)

CATATAN:
  - Memori & trainer bersifat lazy agar startup tidak bergantung
    pada Google Sheets.
  - Auto-route ke Input Produksi jika role = ROLE006 (Ketua Produksi).

----------------------------------------------------------------
FILE: src/chatbot/command_handler.py
----------------------------------------------------------------
FUNGSI:
  - Wrapper command handler untuk kompatibilitas dengan application.py.
  - Meneruskan command ke `WhatsAppCommandHandler`.
  - Menambahkan dukungan menu CRUD.

KELAS:
  - CommandHandler
      Constructor:
        CommandHandler(repository, user_service=None,
                       access_manager=None)

      Method:
        - handle(command) -> dict | str
            Alur:
              1. Jika command None → show menu.
              2. Resolve command_name.
              3. Help / menu → tampilkan.
              4. CRUD commands → _handle_crud.
              5. Logout → return dict LOGOUT.
              6. Report commands → forward ke handler.
              7. Unknown → _unknown_command.

      Method delegasi (untuk kompatibilitas):
        - check_identity(sender)
        - handle_event(event)
        - authorize(command)
        - _show_menu(), _show_help(), _unknown_command(),
          _handle_crud(command)
        - _command_name(command) (staticmethod)

CATATAN:
  - Tidak melakukan validasi permission sendiri; delegasi ke
    WhatsAppCommandHandler & AccessManager.

----------------------------------------------------------------
FILE: src/chatbot/command_parser.py
----------------------------------------------------------------
FUNGSI:
  - Compatibility shim untuk `src.whatsapp.command_parser`.
  - Tidak lagi menduplikasi logika parser; hanya re-export.

EKSPOR:
  - WhatsAppCommand
  - VALID_COMMANDS
  - PARAMETER_COMMANDS
  - parse_command
  - is_report_command
  - is_crud_command

CATATAN:
  - Modul canonical parser ada di `src.whatsapp.command_parser`.
  - Modul ini tetap ada agar import lama tidak putus.

----------------------------------------------------------------
FILE: src/chatbot/context_manager.py
----------------------------------------------------------------
FUNGSI:
  - Short-term conversational memory per sender.
  - Bersifat context learning, bukan training model.
  - Menyimpan recent turns dan facts per WhatsApp sender
    selama proses backend hidup.

KELAS:
  - ConversationContextManager
      Constructor:
        ConversationContextManager(max_turns=12)

      Method:
        - get(sender) -> ConversationContext
        - record_user(sender, text) -> ConversationContext
        - record_assistant(sender, text, intent=None,
                            command=None) -> ConversationContext
        - clear(sender) -> None
        - snapshot(sender) -> dict

VARIABEL MODUL:
  - ContextManager = ConversationContextManager (alias)

CATATAN:
  - Thread-safe via RLock.
  - Tidak ada dataset Google Sheets baru.

----------------------------------------------------------------
FILE: src/chatbot/conversation_context.py
----------------------------------------------------------------
FUNGSI:
  - Struktur data untuk konteks percakapan.

DATACLASS:
  - ConversationTurn
      Atribut: role, text, timestamp, intent, command.

  - ConversationContext
      Atribut: sender, max_turns, turns, facts,
               last_intent, last_command.

      Method:
        - add_user(text)
        - add_assistant(text, intent=None, command=None)
        - remember(key, value)
        - forget(key)
        - as_messages() -> list[dict]
        - summary() -> dict

CATATAN:
  - Menyimpan maksimum `max_turns` giliran percakapan.

----------------------------------------------------------------
FILE: src/chatbot/conversation_state.py
----------------------------------------------------------------
FUNGSI:
  - Manajemen state percakapan per sender (enum + manager).

KELAS:
  - ConversationState (Enum)
      Nilai:
        NEW, WAITING_ACCOUNT, WAITING_USERNAME, WAITING_PASSWORD,
        WAITING_LOGIN_CONFIRM_PASSWORD,
        WAITING_REGISTER_NAMA, WAITING_REGISTER_USERNAME,
        WAITING_REGISTER_PASSWORD, WAITING_REGISTER_JABATAN,
        WAITING_REGISTER_WA, WAITING_REGISTER_CONFIRM,
        AUTHENTICATED, ACTIVE, ENDED.

  - ConversationStateManager
      Method:
        - get(sender) -> ConversationState
        - set(sender, state) -> ConversationState
        - clear(sender) -> None
        - all() -> dict[str, ConversationState]

CATATAN:
  - State disimpan in-memory.

----------------------------------------------------------------
FILE: src/chatbot/crud_menu.py
----------------------------------------------------------------
FUNGSI:
  - Menu CRUD interaktif dengan navigasi BACK/0 dan konfirmasi
    DELETE.

KELAS:
  - CrudMenuHandler
      Constructor:
        CrudMenuHandler(crud_service=None)

      Method publik:
        - reset(sender) -> None
        - menu(sender) -> str
        - handle(sender, text, user_id) -> dict

      Method internal:
        - _ctx(sender) -> dict
        - _back(text) -> bool (staticmethod)
        - _entities() -> str
        - _entity_from_input(text) -> str | None
        - _parse_data(text) -> dict (staticmethod)
        - _format_result(result) -> str (staticmethod)

ALUR STATE MACHINE:
  Stage menu      → pilih operasi (1=CREATE, 2=READ, 3=UPDATE,
                    4=DELETE, 5=LOGOUT).
  Stage entity    → pilih jenis data.
  Stage read_id   → masukkan ID atau ALL.
  Stage create_data → masukkan JSON atau key=value;key=value.
  Stage record_id → masukkan ID untuk UPDATE/DELETE.
  Stage update_data → masukkan perubahan.
  Stage delete_confirm → balas YA/TIDAK.

CATATAN:
  - Setiap stage mendukung BACK / 0 untuk kembali.
  - Error permission vs error umum dibedakan di status.

----------------------------------------------------------------
FILE: src/chatbot/crud_service.py
----------------------------------------------------------------
FUNGSI:
  - Facade kompatibilitas untuk CRUD.
  - Mengikuti router A/B/C yang sama dengan `WhatsAppCrud`.

KELAS:
  - CrudService
      Konstanta ENTITY_SPECS:
        Mapping nama entity (upper) → (entity_key, id_column).

      Constructor:
        CrudService(access_manager=None)

      Method:
        - entities() -> list[str]
        - read(user_id, entity, record_id=None)
        - create(user_id, entity, data)
        - update(user_id, entity, record_id, data)
        - delete(user_id, entity, record_id)

CATATAN:
  - Semua operasi didelegasikan ke `WhatsAppCrud.execute`.

----------------------------------------------------------------
FILE: src/chatbot/intent.py
----------------------------------------------------------------
FUNGSI:
  - Interpretasi intent sederhana untuk SISTADIM.
  - Tidak mengeksekusi logika bisnis, otorisasi, atau database.

DATACLASS:
  - Intent
      Atribut: name, parameters.

KELAS:
  - IntentInterpreter
      Method:
        - parse(message) -> Intent
            Alias kata → nama intent kanonik:
              CREATE / READ / UPDATE / DELETE / LOGOUT / UNKNOWN.

CATATAN:
  - Modul ini bersifat minimal; intent utama dihasilkan oleh
    IntentRouter dan IntentParser.

----------------------------------------------------------------
FILE: src/chatbot/intent_router.py
----------------------------------------------------------------
FUNGSI:
  - Router intent deterministik.
  - Tidak menggunakan LLM atau learned classifier.

KELAS:
  - IntentRouter
      Constructor:
        IntentRouter(intent_parser=None, context_manager=None,
                     trainer=None, pattern_resolver=None)

      Method:
        - route(text, sender=None) -> Command | None
            Alur:
              1. Normalisasi teks.
              2. Coba parse_command (command parser kanonik).
              3. Jika gagal → IntentPatternResolver.resolve.
              4. Jika masih gagal → raise ValueError
                 ("Perintah tidak dikenali...").

      Method internal:
        - _normalize(text) (staticmethod)
        - _try_parse_command(text) (staticmethod)
        - _resolved_command_name(result) (staticmethod)
        - _create_command_from_text(cmd_name, original_text)
          (staticmethod)

CATATAN:
  - Router tidak menebak intent; jika tidak dikenali → error.

----------------------------------------------------------------
FILE: src/chatbot/llm.py
----------------------------------------------------------------
FUNGSI:
  - Adapter LLM untuk SISTADIM (provider-neutral).

KELAS:
  - LLMClient
      Constructor:
        LLMClient(provider=None)

      Method:
        - interpret(message, context=None) -> str
            Jika provider punya `interpret`, panggil provider.
            Jika tidak, kembalikan pesan yang sudah di-strip.

CATATAN:
  - LLM hanya untuk pemahaman bahasa; tidak mengeksekusi
    perintah atau operasi database.

----------------------------------------------------------------
FILE: src/chatbot/memory.py
----------------------------------------------------------------
FUNGSI:
  - Short-lived conversational memory per sender.
  - Tidak menulis ke `dB_chat_log` (skema tidak cocok untuk
    memori; chat log adalah tabel komunikasi/audit).

KELAS:
  - MemoryManager
      Constructor:
        MemoryManager()

      Method:
        - get_user_memory(sender) -> dict
            Return dict default jika belum ada:
              first_seen, last_active, name, role, preferences,
              last_order, context, total_interactions.
        - update_memory(sender, updates)
            Menyatukan updates ke memory; preferences & context
            di-merge khusus.
        - clear_memory(sender) -> None

CATATAN:
  - Thread-safe via RLock.
  - Tidak ada persistensi; memori hilang saat proses restart.

----------------------------------------------------------------
FILE: src/chatbot/message_parser.py
----------------------------------------------------------------
FUNGSI:
  - Parser payload WhatsApp menjadi `IncomingMessage`.

DATACLASS:
  - IncomingMessage (frozen)
      Atribut: message_id, sender, text, timestamp,
               message_type, metadata.

KELAS:
  - MessageParser
      Method:
        - parse(payload) -> IncomingMessage
            Mendukung dua bentuk:
              * {message: "text", ...}
              * {message: {id, from, text, ...}, ...}
            Raise TypeError jika payload bukan dict atau bentuk
            message tidak valid.

CATATAN:
  - Modul ini digunakan oleh `ChatBotApplication.handle_payload`.

----------------------------------------------------------------
FILE: src/chatbot/response_builder.py
----------------------------------------------------------------
FUNGSI:
  - Membangun respons final aplikasi dari hasil bisnis.

KELAS:
  - ResponseBuilder
      Method:
        - build(report_type, result) -> OutputResponse
            Memanggil `format_output(report_type, result)`.
        - build_from_command_result(command, result) -> OutputResponse
            Menentukan report_type dari command, lalu memanggil
            `build`.

      Method internal:
        - _resolve_report_type(command) -> str (staticmethod)
            Mapping:
              "laporan pengiriman"      → "delivery"
              "laporan produksi"        → "production"
              "laporan piutang"         → "receivable"
              "list belum pembayaran"   → "unpaid"
              "invoice jatuh tempo"     → "due_today"

CATATAN:
  - OutputResponse berisi report_type, content, dan data mentah.
  - Formatting WhatsApp dilakukan oleh `format_whatsapp`.

================================================================
ALUR UTAMA
================================================================

PESAN MASUK (WhatsApp)
----------------------
1. Webhook memanggil `ChatBotApplication.handle_payload`.
2. `MessageParser.parse` → IncomingMessage.
3. `ConversationContextManager.record_user` menyimpan turn.
4. Cek session:
   - Ada → `_handle_authenticated_message`.
   - Tidak ada → OnboardingHandler.
5. `_handle_authenticated_message`:
   - Cek REPORT_COMMANDS → `_handle_report_command`.
   - Cek LOGOUT → `_logout_result`.
   - Cek MENU / CRUD → `CrudMenuHandler.handle`.
   - Else → `handle_text` via IntentRouter + CommandHandler.
6. Rekam respons assistant.
7. Update memori + trainer (opsional).

PEMROSESAN PERINTAH
-------------------
1. `IntentRouter.route` menentukan command:
   - parse_command kanonik, atau
   - IntentPatternResolver.
2. `CommandHandler.handle` (atau WhatsAppCommandHandler) memproses
   command dan mengembalikan response dict.
3. `ResponseBuilder.build_from_command_result` membuat
   OutputResponse.
4. `format_whatsapp` mengubah ke teks WhatsApp.

================================================================
CATATAN UMUM
================================================================

1. Lapisan chatbot hanya mengorkestrasi; eksekusi bisnis
   didelegasikan ke `src/whatsapp` dan `src/services`.
2. Semua state percakapan bersifat in-memory (tidak persisten
   lintas restart).
3. Router intent bersifat deterministik; tidak menebak intent.
4. CRUD menu bersifat interaktif dengan state machine.
5. Memori dan trainer bersifat lazy agar startup tidak gagal
   ketika gateway data belum siap.
6. Auto-login via WhatsApp hanya mempercayai nomor yang sudah
   diverifikasi (bukan objek user dari caller).

================================================================
SELESAI
================================================================
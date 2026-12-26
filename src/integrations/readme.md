================================================================
TUJUAN
================================================================

Direktori `src/integrations` menyediakan klien integrasi ke layanan
eksternal yang berinteraksi dengan SISTADIM.

Modul di dalamnya adalah klien HTTP sederhana (urllib) untuk:

  - OpenWA        : gateway WhatsApp yang dipakai untuk kirim/terima
                    pesan.
  - OpenClaw      : klien eksternal (mis. agent/LLM eksternal) yang
                    memanggil endpoint NLU hybrid `/nlu/hybrid` di
                    FastAPI SISTADIM.

Direktori ini TIDAK menyentuh database, Google Sheets, atau
Apps Script. FastAPI SISTADIM tetap menjadi satu-satunya
otoritas ERP.

================================================================
STRUKTUR DIREKTORI
================================================================

src/integrations/
├── __init__.py
├── openclaw_client.py
└── openwa_client.py

================================================================
DETAIL FILE
================================================================

----------------------------------------------------------------
FILE: src/integrations/__init__.py
----------------------------------------------------------------
FUNGSI:
  - Penanda paket `src.integrations`.
  - Tidak berisi logika bisnis.
  - Tidak mengekspor simbol apa pun; setiap klien diimpor
    langsung dari modulnya masing-masing.

----------------------------------------------------------------
FILE: src/integrations/openwa_client.py
----------------------------------------------------------------
FUNGSI:
  - Klien REST untuk OpenWA (WhatsApp gateway).
  - Digunakan untuk mengirim pesan teks, resolve nomor dari @lid,
    dan memeriksa status session/webhook.

KELAS:
  - OpenWAClient
      Constructor:
        OpenWAClient(base_url=None, api_key=None,
                     session_id=None, timeout=None)
          - base_url default: OPENWA_BASE_URL atau
            "http://localhost:2785".
          - api_key default: OPENWA_API_KEY.
          - session_id default: OPENWA_SESSION_ID.
          - timeout default: OPENWA_TIMEOUT (default 30 detik).
          - Raise GatewayError jika salah satu konfigurasi wajib
            kosong.

      Method:
        - send_text(chat_id, text) -> dict
            POST /api/sessions/<session_id>/messages/send-text
            Body: {chatId, text}
            Text dipotong maks 4096 karakter.

        - resolve_phone(contact_id) -> dict
            GET /api/sessions/<session_id>/contacts/<contact_id>/phone
            Menyelesaikan @lid ke nomor telepon asli.

        - session_status() -> dict
            GET /api/sessions/<session_id>

        - webhooks() -> dict
            GET /api/sessions/<session_id>/webhooks

      Method internal:
        - _request(method, path, payload=None) -> dict
            Membangun URL: "<base_url>/api/<path>".
            Header: "X-API-Key: <api_key>".
            Content-Type: application/json bila ada payload.
            Raise GatewayError untuk:
              - HTTPError → "OpenWA HTTP <code>: <detail>"
              - URLError  → "OpenWA tidak dapat diakses: <reason>"
              - OSError   → "OpenWA tidak dapat diakses: <exc>"
            Response kosong → {}.
            Response bukan JSON → {"raw": <text>}.

KONFIGURASI (env):
  - OPENWA_BASE_URL
  - OPENWA_API_KEY
  - OPENWA_SESSION_ID
  - OPENWA_TIMEOUT

CATATAN:
  - API key hanya untuk OpenWA, tidak pernah dipakai untuk
    Google Sheets.
  - Timeout diparsing ke float; jika tidak valid → GatewayError.
  - Klien ini sinkron (urllib); aman dipanggil dari worker thread.

----------------------------------------------------------------
FILE: src/integrations/openclaw_client.py
----------------------------------------------------------------
FUNGSI:
  - Klien eksternal → FastAPI NLU hybrid.
  - Sebelumnya menargetkan `/openclaw/nlu`; sejak refactor
    namespace tersebut dihapus dan endpoint canonical menjadi
    `/nlu/hybrid`.
  - Nama kelas TIDAK diubah agar impor lama tidak putus.

KELAS:
  - OpenClawBackendClient
      Constructor:
        OpenClawBackendClient(
          base_url=None,
          service_secret=None,
          openclaw_secret=None,
          auth_header=None,
          timeout=30,
        )
          - base_url default: CHATBOT_MPA_API_URL atau
            "http://127.0.0.1:8000".
          - service_secret:
              service_secret atau openclaw_secret atau
              SERVICE_SHARED_SECRET atau OPENCLAW_SHARED_SECRET.
          - auth_header default: OPENCLAW_FASTAPI_AUTH.
          - timeout default 30 detik, minimal 1 detik.

      Method:
        - classify(*, text, context=None, request_id=None) -> dict
            Mengirim POST ke "<base_url>/nlu/hybrid".
            Payload:
              {text, context?, request_id?}
            Header wajib:
              - X-Service-Secret: <service_secret>
              - Authorization: Bearer <auth_header>
                ATAU X-Session-ID: <auth_header>
                  (jika auth_header dimulai dengan
                   "bearer " atau "session ").
            Return envelope server:
              {"ok": bool, "message": str, "data": {...}}
            Raise OpenClawBackendError bila:
              - service_secret kosong.
              - auth_header kosong.
              - text kosong.
              - HTTP/URL/timeout/JSON error.

  - OpenClawBackendError(RuntimeError)
      Error saat FastAPI NLU adapter menolak / tidak tersedia.

KONFIGURASI (env):
  - CHATBOT_MPA_API_URL
  - SERVICE_SHARED_SECRET
  - OPENCLAW_SHARED_SECRET
  - OPENCLAW_FASTAPI_AUTH

CATATAN:
  - Klien ini TIDAK menyentuh PostgreSQL, Google Sheets, atau
    Apps Script. FastAPI tetap satu-satunya otoritas ERP.
  - Endpoint canonical adalah `/nlu/hybrid`; alias
    `X-OpenClaw-Secret` masih diterima server untuk kompatibilitas.
  - Response server HARUS dict; jika bukan → raise
    OpenClawBackendError.

================================================================
CATATAN UMUM
================================================================

1. Kedua klien bersifat HTTP sinkron menggunakan urllib; aman
   dipanggil dari worker thread, bukan dari event loop FastAPI
   secara langsung (bila perlu, jalankan via threadpool).
2. Klien tidak menyimpan state lintas request; semua konfigurasi
   dibaca dari environment variable saat instansiasi.
3. Direktori ini tidak mengakses database, gateway, atau
   repository ChatBot-MPA.
4. Endpoint integrasi yang dipanggil:
      - OpenWA    : REST API internal di OPENWA_BASE_URL.
      - OpenClaw  : endpoint NLU hybrid "/nlu/hybrid" di FastAPI.
5. Untuk autentikasi ke endpoint internal, klien OpenClaw
   menggunakan `X-Service-Secret` dan Bearer JWT / X-Session-ID.
6. Untuk autentikasi ke OpenWA, klien memakai `X-API-Key`.

================================================================
SELESAI
================================================================
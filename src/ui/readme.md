================================================================
TUJUAN
================================================================

Direktori `src/ui` adalah single source of truth untuk seluruh
format tampilan (UI) yang tampil ke user, khususnya WhatsApp.

Seluruh literal emoji, separator, label, dan template teks
dipusatkan di sini. Modul lain (report, formatter, command
handler) hanya memanggil helper dari `src/ui` untuk memastikan
output yang seragam, konsisten, dan mudah diuji.

Prinsip:
  - Setiap emoji didefinisikan satu kali di `emojis.py`.
  - Setiap aturan layout WhatsApp ada di `mobile.py`.
  - Setiap helper format teks ada di `response_format.py`.
  - Setiap template menu/greeting/registrasi ada di `templates.py`.
  - `__init__.py` menyatukan semuanya menjadi satu API publik.

================================================================
STRUKTUR DIREKTORI
================================================================

src/ui/
├── __init__.py
├── emojis.py
├── mobile.py
├── response_format.py
└── templates.py

================================================================
DETAIL FILE
================================================================

----------------------------------------------------------------
FILE: src/ui/emojis.py
----------------------------------------------------------------
FUNGSI:
  - Kamus emoji dan prefiks status tunggal untuk seluruh UI
    WhatsApp.
  - Aturan WhatsApp: maksimal satu emoji di awal baris (kecuali
    status ✅/❌/⚠️).

KONSTANTA EMOJI IKON:
  ROBOT="🤖", STAR="⭐", WAVE="👋", CHECK="✅", CROSS="❌",
  PEN="📝", DOOR="🚪", BULB="💡", INBOX="📥", CHART="📊",
  PENCIL="✏️", TRASH="🗑️", QUESTION="❓", CLIP="📋",
  TRUCK="🚚", CCTV="📹", RECEIPT="🧾", CARD="💳",
  MONEY="💰", FACTORY="🏭", CART="🛒", BOX="📦",
  LOCK="🔒", BELL="🔔", WARN="⚠️", EMPTY="📭", INFO="📌",
  BACK="◀️", USER="👤", ID="🆔", SHIELD="🛡️", PHONE="📱",
  CAL="📅", CLOCK="⏰", HOURGLASS="⏳", BACK_ALT="↩️",
  MAG="🔎", PLUS="➕", SPARKLE="🪪", ARROW="➡️",
  GEAR="🔧", PENDING_STEP="📝", CRYSTAL="🧊", TREND="📈",
  BANKNOTE="💵", PAGE="📄"

KONSTANTA PREFIKS STATUS:
  - OK = "✅ "
  - ERR = "❌ "
  - WARN_PRE = "⚠️ "

KONSTANTA PREFIKS PROMPT:
  - ACTION_PROMPT = "💡 *Balas:* "
  - MENU_PROMPT = "Ketik *MENU*"
  - MENU_PROMPT_KEMBALI = "Ketik *MENU* untuk kembali."
  - MENU_PROMPT_LOGIN = "Ketik *MENU* untuk login."

PESAN REUSE KANONIK:
  - GREETING_SAPAN
  - GREETING_ACTIVE
  - TIME_GREETING_PAGI/SIANG/SORE/MALAM
  - LOGOUT_MSG
  - CANCEL_MSG
  - SESSION_INVALID
  - IDENTITY_FAILED
  - EMPTY_PRODUCT_ACTIVE

CATATAN:
  - Modul lain TIDAK boleh menulis literal emoji langsung.
  - Setiap emoji yang muncul di UI WhatsApp harus berasal dari
    file ini.

----------------------------------------------------------------
FILE: src/ui/mobile.py
----------------------------------------------------------------
FUNGSI:
  - Aturan layout WhatsApp mobile: lebar baris, pemisah,
    markdown, dan helper validasi layout.

KONSTANTA:
  - SEPARATOR_LIGHT = "──────────"   (10 karakter)
  - SEPARATOR_HEAVY = "━━━━━━━━━━━"  (11 karakter)
  - MAX_WIDTH = 32
  - MAX_SEPARATOR_WIDTH = 12
  - BULLET = "•"
  - STATUS_EMOJIS = {"✅", "❌", "⚠️"}

FUNGSI:
  - line_width(line) -> int
      Lebar baris (jumlah karakter).
  - fits(line, max_width=MAX_WIDTH) -> bool
  - separator_ok(separator) -> bool
  - iter_lines(text) -> list[str]
  - has_double_blank(text) -> bool
      True bila ada dua baris kosong berurutan (dilarang).
  - has_heavy_markdown(text) -> bool
      True bila ada **...** atau heading "# " (tidak dirender
      WhatsApp).
  - leading_emoji_ok(line) -> bool
      Max satu emoji di awal baris.
  - overlay_ok(text) -> dict
      Validasi sekilas: {double_blank, heavy_markdown}.

CATATAN:
  - Semua konstanta pemisah & lebar maksimal hidup di modul ini.
  - Test dan report hanya bergantung pada satu sumber kebenaran
    tata letak.

----------------------------------------------------------------
FILE: src/ui/response_format.py
----------------------------------------------------------------
FUNGSI:
  - Helper builder format UI WhatsApp.
  - Menghasilkan teks saja; tidak ada logic bisnis.

KONSTANTA:
  - MAX_ITEMS = 10
      Batas tampil default per blok WhatsApp (katalog 12.7).
  - _SECRET_KEYS
      Set kunci sensitif yang tidak boleh tampil ke user
      (password, password_hash, token, secret, api_key, dst).
  - _LABELS
      Mapping nama kolom (snake/camel) → label ramah.

FUNGSI LABEL:
  - human_label(key) -> str
      Mengubah nama kolom menjadi label manusia.
      Contoh: "nama_customer" → "Nama Customer".

FUNGSI PARSING NOMINAL (FIX BUG-04):
  - _parse_nominal(value) -> int
      Parser nominal kanonik untuk format ID/EN/campuran.
      Contoh:
        "Rp8.000.000"    → 8000000
        "Rp8,000,000"    → 8000000
        "Rp8.000.000,50" → 8000001
        "8.000,50"       → 8001
        "8,50"           → 9
  - format_idr(value) -> str
      Formats nominal: "Rp8.000.000" (ribuan titik).
  - format_qty(value) -> str
      Formats non-nominal: 1296 → "1.296"; None → "-".

FUNGSI HEADER & PEMISAH:
  - header(title) -> "*title*"
  - section(title) -> "*title*"
  - divider() -> SEPARATOR_LIGHT
  - divider_heavy() -> SEPARATOR_LIGHT
      WhatsApp hanya memakai satu jenis pemisah.
  - report_header(emoji, title, context="") -> str
      Header laporan kanonik.
  - header_heavy(title) -> header + divider.

FUNGSI ITEM & LIST:
  - menu_item(number, label) -> "1 Label"
  - list_item(index, name) -> "1. Name"
  - bullet(text) -> "• text"
  - more_items(hidden, noun="lainnya") -> "… dan N lainnya."

FUNGSI STATUS:
  - error(text)  → "❌ text"
  - success(text) → "✅ text"
  - warn(text)   → "⚠️ text"
  - empty_state(text) → "📭 text"
  - prompt_step(spec, detail) → "✅ OK. Langkah <spec>: <detail>"
  - action_prompt(text="nomor pilihan") → "💡 *Balas:* <text>"

FUNGSI FIELD:
  - data_line(label, value, width=15, tight=False, indent=2)
      Format indent + label + ':' + value.
  - field_line(emoji, label, value, width=10)
      Format emoji + label + ':' + value.

FUNGSI RENDERER:
  - list_renderer(entity, data) -> str | None
      Daftar ringkas produk/customer (maks MAX_ITEMS).
  - detail_renderer(data) -> str | None
      Detail dict → baris "Label : Value".
      Field sensitif di-mask "********".
  - generic_list_renderer(data, limit=MAX_ITEMS) -> str
      Renderer generik untuk list.

FUNGSI TANGGAL:
  - parse_date(value, iso_search=False, serial=False) -> date | None
      Parsing tanggal (ISO, DD/MM/YYYY, serial Excel).
  - format_date(value, **kwargs) -> str
      Format "DD-MM-YYYY".
  - format_invoice_dates(values, **kwargs) -> list[str]

KONSTANTA REPORT:
  - REPORT_TITLES
      Map report_type → judul:
        delivery → "LAPORAN PENGIRIMAN"
        production → "LAPORAN PRODUKSI"
        receivable → "LAPORAN PIUTANG"
        unpaid → "DAFTAR BELUM PEMBAYARAN"
        due_today → "INVOICE JATUH TEMPO HARI INI"
  - REPORT_TITLE_EMOJI
      Map report_type → emoji.
  - report_emoji(report_type) -> str
  - report_title(report_type) -> str
  - report_block(emoji, title, body="") -> str

CATATAN:
  - Modul ini TIDAK menyentuh database atau state.
  - Semua report memanggil helper dari sini.

----------------------------------------------------------------
FILE: src/ui/templates.py
----------------------------------------------------------------
FUNGSI:
  - Registry template UI WhatsApp (single source of truth format).
  - Memetakan ID stabil ke setiap kelompok format dari katalog
    `github copliot update/response_formats_sistem.txt`.

KONSTANTA:
  - _TIME_WORD_RE
      Regex untuk mendeteksi kata pagi/siang/sore/malam.
  - UI_TEMPLATES
      Registry seluruh template (dict ID → metadata).
  - WAJIB_IDS = frozenset
      ID template yang wajib ada.
  - BARU_IDS = frozenset
      ID template dengan status "BARU".

FUNGSI BLOK STATIS:
  - welcome() -> str
      Template pembuka (1.1) dengan pertanyaan YA/TIDAK.
  - main_menu() -> str
      Menu utama (5 opsi + logout).
  - operational_menu() -> str
      Submenu input data operasional (8 opsi + kembali/logout).
  - data_menu(title, items) -> str
      Menu generik untuk laporan/kelola/hapus.
  - entity_menu(items) -> str
      Menu pemilihan jenis data CRUD.
  - crud_menu() -> str
      Menu Kelola Data Master (CREATE/READ/UPDATE/DELETE).

FUNGSI AUTH & GREETING:
  - login_success_block(title, nama, user_id, role) -> str
      Blok login berhasil (1.3).
  - greeting_block(nama=None, user_id=None, role=None) -> str
      Greeting saat session aktif (2).
  - is_time_greeting(text) -> bool
  - greeting_by_time(hour=None) -> str
      Greeting berbasis jam (pagi/siang/sore/malam).
  - report_menu_items() -> list[str]
      Item menu laporan (katalog 2.1).

FUNGSI REGISTRASI USER (1.6):
  - _reg_step(step, lines, feedback="", prompt="isi") -> str
      Builder prompt satu langkah registrasi.
  - registration_prompt_nama(feedback="") -> str
  - registration_prompt_username(feedback="") -> str
  - registration_prompt_password(feedback="") -> str
  - registration_prompt_role(roles, feedback="") -> str
  - registration_prompt_wa(nomor_wa, feedback="") -> str
  - registration_confirm(nama, username, role, nomor_wa) -> str
  - registration_success(user_id, nama, username, role,
                         nomor_wa) -> str
  - registration_cancelled() -> str
  - registration_error(text) -> str

KONSTANTA ERROR REGISTRASI:
  - REGISTRATION_ERRORS
      Dict pesan error validasi registrasi (nama, username,
      username_used, password, password_min, role, wa_used).

CATATAN:
  - Semua literal emoji/separator hanya muncul dari
    `src/ui/emojis.py` dan `src/ui/mobile.py`.
  - Template di file ini menjadi referensi kanonik untuk
    seluruh UI WhatsApp.

----------------------------------------------------------------
FILE: src/ui/__init__.py
----------------------------------------------------------------
FUNGSI:
  - Modul UI terpusat; menyatukan seluruh API publik UI.
  - Re-ekspor seluruh simbol dari:
      * src.ui.mobile
      * src.ui.emojis
      * src.ui.response_format
      * src.ui.templates

RE-EKSPOR DARI mobile:
  BULLET, MAX_WIDTH, MAX_SEPARATOR_WIDTH, SEPARATOR_LIGHT,
  SEPARATOR_HEAVY, line_width, fits, separator_ok, iter_lines,
  has_double_blank, has_heavy_markdown, leading_emoji_ok,
  overlay_ok.

RE-EKSPOR DARI emojis:
  ERR, OK, GREETING_ACTIVE, GREETING_SAPAN, IDENTITY_FAILED,
  LOGOUT_MSG, CANCEL_MSG, SESSION_INVALID, MENU_PROMPT,
  MENU_PROMPT_KEMBALI, MENU_PROMPT_LOGIN, ACTION_PROMPT, EMPTY,
  ROBOT, STAR, WAVE, CHECK, CROSS, PEN, DOOR, BULB, INBOX,
  CHART, PENCIL, TRASH, QUESTION, CLIP, TRUCK, CCTV, RECEIPT,
  CARD, MONEY, FACTORY, CART, BOX, LOCK, BELL, WARN, INFO,
  BACK, USER, ID, SHIELD, PHONE, CAL, CLOCK, HOURGLASS,
  BACK_ALT, MAG, PLUS, SPARKLE, ARROW, GEAR, CRYSTAL, TREND,
  BANKNOTE, PAGE, WARN_PRE, TIME_GREETING_*.

RE-EKSPOR DARI response_format:
  header, section, divider, divider_heavy, menu_item,
  list_item, bullet, error, success, warn, empty_state,
  prompt_step, action_prompt, menu_prompt_kembali,
  menu_prompt_login, header_heavy, list_renderer,
  format_idr, format_qty, human_label, data_line,
  detail_renderer, generic_list_renderer, report_header,
  field_line, format_date, format_invoice_dates, parse_date,
  more_items, report_block, report_emoji, report_title,
  MAX_ITEMS, REPORT_TITLES, REPORT_TITLE_EMOJI.

RE-EKSPOR DARI templates:
  welcome, main_menu, operational_menu, data_menu,
  crud_menu, entity_menu, login_success_block,
  report_menu_items, greeting_block, greeting_by_time,
  is_time_greeting, registration_prompt_nama,
  registration_prompt_username, registration_prompt_password,
  registration_prompt_role, registration_prompt_wa,
  registration_confirm, registration_success,
  registration_cancelled, registration_error,
  UI_TEMPLATES, WAJIB_IDS, BARU_IDS, REGISTRATION_ERRORS.

CATATAN:
  - Pengguna cukup `from src.ui import ...` untuk mengakses
    seluruh helper UI.
  - Konsumen utama: `src/reports/*`, `src/formatters/*`,
    `src/whatsapp/*`, `src/chatbot/*`.

================================================================
ALUR PEMAKAIAN
================================================================

REPORT
  src/reports/*.py
      │
      ├─ from src.ui import (emoji, separator, format_idr,
      │                       format_qty, field_line,
      │                       report_header, dst.)
      │
      └─ Menyusun teks laporan siap kirim.

FORMATTER
  src/formatters/output_formatter.py
      │
      └─ Memanggil format_table + build_report_template dari
         src.ui.

CHATBOT & WHATSAPP
  src/chatbot/*.py, src/whatsapp/*.py
      │
      ├─ from src.ui import (templates, WhatsAppUI,
      │                       greeting_block, dst.)
      │
      └─ Menyusun pesan menu/greeting/registrasi.

TEMPLATE REGISTRY
  UI_TEMPLATES memetakan ID stabil (mis. "UI.MENU.MAIN")
  ke metadata {group, kind, wajib, status, builder, note}.
  Digunakan untuk verifikasi konsistensi katalog UI.

================================================================
KONVENSI UMUM
================================================================

1. Semua literal emoji, separator, dan prefix status hanya
   boleh didefinisikan di `src/ui/emojis.py` dan
   `src/ui/mobile.py`.
2. Modul lain tidak boleh menulis emoji literal langsung.
3. Format WhatsApp:
     - Bold hanya untuk judul/menu dengan satu asterisk:
       *TITLE*.
     - Tidak boleh memakai double asterisk **...**.
     - Maksimal 1 emoji per baris (selain status ✅/❌/⚠️).
     - Pemisah tunggal: SEPARATOR_LIGHT (10 karakter).
     - Maksimal 10 item per blok (MAX_ITEMS).
4. Format tanggal: DD-MM-YYYY.
5. Format nominal: "Rp8.000.000" (tanpa spasi setelah Rp,
   tanpa desimal).
6. Format kuantitas: 1.296 (ribuan titik).
7. Field sensitif (password_hash, token, dll.) WAJIB di-mask
   sebelum ditampilkan.
8. Semua greeting diakhiri dengan ajakan "Ketik *MENU* ...".
9. Semua prompt aksi memakai ACTION_PROMPT:
   "💡 *Balas:* <prompt>".

================================================================
SELESAI
================================================================
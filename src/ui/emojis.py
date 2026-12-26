# /home/nitesane98/Documents/Sistadim-ERP/src/ui/emojis.py
"""Kamus emoji dan prefiks status tunggal untuk seluruh UI WhatsApp.

Setiap emoji/prefiks yang tampil ke user didefinisikan di sini satu kali.
Modul lain tidak lagi menempatkan literal emoji di dalam string message.
Rule WhatsApp: maksimal satu emoji di awal baris (kecuali status ✅/❌/⚠️).
"""

# ---- Emoji ikon ----
ROBOT = "🤖"
STAR = "⭐"
WAVE = "👋"
CHECK = "✅"
CROSS = "❌"
PEN = "📝"
DOOR = "🚪"
BULB = "💡"
INBOX = "📥"
CHART = "📊"
PENCIL = "✏️"
TRASH = "🗑️"
QUESTION = "❓"
CLIP = "📋"
TRUCK = "🚚"
CCTV = "📹"
RECEIPT = "🧾"
CARD = "💳"
MONEY = "💰"
FACTORY = "🏭"
CART = "🛒"
BOX = "📦"
LOCK = "🔒"
BELL = "🔔"
WARN = "⚠️"
EMPTY = "📭"
INFO = "📌"
BACK = "◀️"
USER = "👤"
ID = "🆔"
SHIELD = "🛡️"
PHONE = "📱"
CAL = "📅"
CLOCK = "⏰"
HOURGLASS = "⏳"
BACK_ALT = "↩️"
MAG = "🔎"
PLUS = "➕"
SPARKLE = "🪪"
ARROW = "➡️"
GEAR = "🔧"
PENDING_STEP = "📝"
CRYSTAL = "🧊"
TREND = "📈"
BANKNOTE = "💵"
PAGE = "📄"

# ---- Prefiks status (perlu spasi di belakang) ----
OK = "✅ "
ERR = "❌ "
WARN_PRE = "⚠️ "

# ---- Prefiks prompt aksi ----
ACTION_PROMPT = "💡 *Balas:* "
MENU_PROMPT = "Ketik *MENU*"
MENU_PROMPT_KEMBALI = "Ketik *MENU* untuk kembali."
MENU_PROMPT_LOGIN = "Ketik *MENU* untuk login."

# ---- Pesan reuse yang wajib single-source ----
GREETING_SAPAN = "👋 Halo! Selamat datang di SISTADIM."
GREETING_ACTIVE = f"{GREETING_SAPAN}\n\nKetik *MENU* untuk melihat menu utama."
TIME_GREETING_PAGI = "🌅 Selamat pagi! Selamat datang di SISTADIM."
TIME_GREETING_SIANG = "☀️ Selamat siang! Selamat datang di SISTADIM."
TIME_GREETING_SORE = "🌇 Selamat sore! Selamat datang di SISTADIM."
TIME_GREETING_MALAM = "🌙 Selamat malam! Selamat datang di SISTADIM."
LOGOUT_MSG = "✅ Logout berhasil. Ketik *menu* untuk kembali."
CANCEL_MSG = "↩️ Proses dibatalkan. Ketik *menu* untuk kembali."
SESSION_INVALID = "❌ Session tidak valid. Silakan login ulang."
IDENTITY_FAILED = "❌ Identitas WhatsApp belum dapat diverifikasi. Silakan coba lagi nanti."
EMPTY_PRODUCT_ACTIVE = "📭 Tidak ada Data produk untuk periode yang diminta."
ASSISTANT_FALLBACK = (
    "Saya siap membantu. Ketik *MENU* untuk melihat pilihan, "
    "atau tuliskan pertanyaan Anda secara bebas."
)
CLARIFICATION_CANCELLED = (
    "↩️ Klarifikasi dibatalkan. Ketik *MENU* untuk kembali."
)
AGENT_DETAIL_UNAVAILABLE = (
    "ℹ️ Detail per agen tidak tersedia di view ini.\n"
    "Gunakan `piutang <nama agen>` untuk detail agen tertentu."
)
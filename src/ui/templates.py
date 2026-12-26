# /home/nitesane98/Documents/Sistadim-ERP/src/ui/templates.py
"""Registry template UI WhatsApp (single source of truth format).

Registry memetakan ID stabil ke setiap kelompok format dari
`github copliot update/response_formats_sistem.txt`. Builder statis yang
dipakai modul lain didefinisikan di sini; semua literal emoji/separator
hanya muncul dari src/ui (emojis/mobile/response_format).

Entri dengan status "BARU" belum pernah ada di codebase/katalog; entri
"canonical" sudah ada dan hanya disatukan sumbernya.
"""

from __future__ import annotations

import re
from datetime import datetime

from src.ui.emojis import (
    ACTION_PROMPT,
    BACK_ALT,
    CANCEL_MSG,
    CLIP,
    GREETING_ACTIVE,
    GREETING_SAPAN,
    ID,
    LOGOUT_MSG,
    OK,
    PEN,
    PHONE,
    SESSION_INVALID,
    SHIELD,
    TIME_GREETING_MALAM,
    TIME_GREETING_PAGI,
    TIME_GREETING_SIANG,
    TIME_GREETING_SORE,
    USER,
)
from src.ui.response_format import action_prompt, divider, error, header

_TIME_WORD_RE = re.compile(r"\b(pagi|siang|sore|malam)\b", re.I)

GREETING_WORDS: frozenset[str] = frozenset({
    "hi", "hai", "halo", "hello", "hallo", "hei",
    "pagi", "siang", "sore", "malam",
    "selamat pagi", "selamat siang", "selamat sore", "selamat malam",
    "assalamualaikum", "assalamu alaikum", "salam",
    "permisi",
})


def welcome() -> str:
    """1.1 Pembuka / hallo."""
    return (
        "🤖 *CHATBOT-MPA*\n"
        "⭐ _Management Assistant_\n"
        f"{divider()}\n"
        "\n"
        "👋 *Selamat datang!*\n"
        "\n"
        "Apakah Anda sudah memiliki akun?\n"
        "\n"
        "✅ *YA* — saya sudah punya akun\n"
        "📝 *TIDAK* — saya belum punya akun\n"
        "\n"
        f"{divider()}\n"
        f"{ACTION_PROMPT} YA  atau  TIDAK"
    )


def main_menu() -> str:
    """Menu utama (blok yang sama dicantumkan di 1.3 setelah login)."""
    return (
        "🤖 *CHATBOT-MPA*\n"
        f"{divider()}\n"
        f"{header('MENU UTAMA')}\n"
        f"{divider()}\n"
        "\n"
        "1️⃣ 📥 Input Data Operasional\n"
        "2️⃣ 📊 Lihat Laporan\n"
        "3️⃣ ✏️ Kelola Data\n"
        "4️⃣ 🗑️ Hapus Data\n"
        "5️⃣ ❓ Bantuan\n"
        "\n"
        f"{divider()}\n"
        "🚪 Ketik *LOGOUT* untuk keluar\n"
        f"{action_prompt('nomor 1–5 atau nama menu')}"
    )


def operational_menu() -> str:
    return (
        "📥 *INPUT DATA OPERASIONAL*\n"
        f"{divider()}\n"
        "\n"
        "1️⃣ 🏭 Produksi\n"
        "2️⃣ 🛒 Penjualan\n"
        "3️⃣ 🚚 Pengiriman\n"
        "4️⃣ 📹 Validasi Admin CCTV\n"
        "5️⃣ ❌ Reject\n"
        "6️⃣ 🧾 Pembuatan Invoice\n"
        "7️⃣ 💳 Pembayaran\n"
        "8️⃣ 💰 Pencairan Komisi\n"
        "\n"
        f"{divider()}\n"
        "0️⃣ ◀️ Kembali ke Menu Utama\n"
        "🚪 Ketik *LOGOUT* untuk keluar\n"
        f"{action_prompt()}"
    )


def data_menu(title: str, items: list[str]) -> str:
    """2.1 Menu laporan/kelola/hapus (nama menu berganti via title)."""
    lines = [
        f"📊 *{title}*",
        divider(),
        "",
        "Pilih data yang ingin diakses:",
        "",
    ]
    lines.extend(items)
    lines.extend([
        "",
        divider(),
        "0️⃣ ◀️ Kembali ke Menu Utama",
        action_prompt(),
    ])
    return "\n".join(lines)


def entity_menu(items: list[tuple[str, str]]) -> str:
    """Menu pemilihan jenis data CRUD (power user)."""
    lines = [f"*📊 PILIH JENIS DATA*", divider()]
    for number, label in items:
        lines.append(f"{number}. {label}")
    lines += [divider(), "Ketik nomor atau nama data", "Contoh: 1 atau customer"]
    return "\n".join(lines)


def crud_menu() -> str:
    """Menu Kelola Data Master."""
    return (
        "📋 *KELOLA DATA MASTER*\n"
        f"{divider()}\n"
        "\n"
        "Pilih operasi yang dilakukan:\n"
        "\n"
        "1️⃣ ➕ CREATE — Tambah data baru\n"
        "2️⃣ 🔎 READ — Lihat / cari data\n"
        "3️⃣ ✏️ UPDATE — Ubah data\n"
        "4️⃣ 🗑️ DELETE — Hapus data\n"
        "\n"
        f"{divider()}\n"
        "0️⃣ ◀️ Kembali ke Menu Utama\n"
        f"{action_prompt('nomor 0–4')}"
    )


def login_success_block(title: str, nama: str, user_id: str, role: str) -> str:
    heading = str(title or "").strip()
    if heading.upper() in {"", "LOGIN BERHASIL", "LOGIN BERHASIL!"}:
        heading = "Login berhasil!"
    return (
        f"✅ *{heading}*\n"
        f"{divider()}\n"
        f"{USER} USER: {nama}\n"
        f"{ID} USER ID: {user_id}\n"
        f"{SHIELD} ROLE: {role}\n"
        f"{PHONE} IDENTITAS: Nomor WhatsApp terverifikasi\n"
        f"{divider()}\n"
        "\n"
    )


def greeting_block(nama=None, user_id=None, role=None) -> str:
    if nama is None or user_id is None or role is None:
        return GREETING_ACTIVE
    return (
        f"{GREETING_SAPAN}\n\n"
        f"{divider()}\n"
        f"{USER} USER: {nama}\n"
        f"{ID} USER ID: {user_id}\n"
        f"{SHIELD} ROLE: {role}\n"
        f"{PHONE} IDENTITAS: Nomor WhatsApp terverifikasi\n"
        f"{divider()}\n"
        "\n"
        "Ketik *MENU* untuk melihat menu utama."
    )


def is_time_greeting(text: str) -> bool:
    """True bila teks greeting menyebut waktu (pagi/siang/sore/malam)."""
    return bool(_TIME_WORD_RE.search(str(text or "")))


def greeting_by_time(hour: int | None = None) -> str:
    if hour is None:
        hour = datetime.now().hour
    if 5 <= hour < 11:
        text = TIME_GREETING_PAGI
    elif 11 <= hour < 15:
        text = TIME_GREETING_SIANG
    elif 15 <= hour < 18:
        text = TIME_GREETING_SORE
    else:
        text = TIME_GREETING_MALAM
    return f"{text}\n\nKetik *MENU* untuk melihat menu utama."


def report_menu_items() -> list[str]:
    """Item menu laporan (katalog 2.1)."""
    return [
        "1️⃣  Produksi", "2️⃣  Penjualan", "3️⃣  Pengiriman", "4️⃣  Invoice",
        "5️⃣  Riject", "6️⃣  Jatuh tempo", "7️⃣  Pembayaran", "8️⃣  Komisi",
        "9️⃣  Audit Log",
    ]

def _reg_step(step: int, lines: list[str], feedback: str = "", prompt: str = "isi") -> str:
    """Prompt satu langkah registrasi: header + langkah X/5 + isi + aksi."""
    text = [f"{PEN} *REGISTRASI USER*", divider(), ""]
    if feedback:
        text += [f"{OK}{feedback}", ""]
    text += [f"{PEN} Langkah {step}/5"]
    text += lines
    text += ["", divider(), action_prompt(prompt)]
    return "\n".join(text)


def registration_prompt_nama(feedback: str = "") -> str:
    """PROMPT langkah 1/5: Nama Lengkap."""
    return _reg_step(
        1,
        ["Masukkan *Nama Lengkap*.", "Contoh: Kenedi Peres"],
        feedback=feedback,
        prompt="nama lengkap",
    )


def registration_prompt_username(feedback: str = "") -> str:
    """PROMPT langkah 2/5: Username."""
    return _reg_step(
        2,
        ["Masukkan *Username*.", "Username harus unik", "dan tanpa spasi."],
        feedback=feedback,
        prompt="username",
    )


def registration_prompt_password(feedback: str = "") -> str:
    """PROMPT langkah 3/5: Password."""
    return _reg_step(
        3,
        ["Masukkan *Password*.", "Password akan disimpan", "sebagai hash."],
        feedback=feedback,
        prompt="password",
    )


def registration_prompt_role(roles: list[str], feedback: str = "") -> str:
    """PROMPT langkah 4/5: pilihan Jabatan/Role."""
    items = [f"{i}. {name}" for i, name in enumerate(roles, 1)]
    return _reg_step(
        4,
        ["Pilih *Jabatan/Role*:"] + items + ["Balas nomor pilihan."],
        feedback=feedback,
        prompt="1–10",
    )


def registration_prompt_wa(nomor_wa: str, feedback: str = "") -> str:
    """PROMPT langkah 5/5: Nomor WhatsApp (diambil otomatis)."""
    return _reg_step(
        5,
        ["Nomor WhatsApp Anda:", f"{PHONE} {nomor_wa}", "",
         "Nomor ini diambil otomatis",
         "dari nomor yang melakukan chat."],
        feedback=feedback,
        prompt="*SIMPAN*",
    )


def registration_confirm(nama: str, username: str, role: str, nomor_wa: str) -> str:
    """CONFIRM — ringkasan data sebelum SIMPAN/BATAL."""
    return "\n".join([
        f"{CLIP} *KONFIRMASI REGISTRASI*",
        divider(),
        f"{USER} Nama Lengkap : {nama}",
        f"{ID} Username     : {username}",
        f"{SHIELD} Role         : {role}",
        f"{PHONE} Nomor WA     : {nomor_wa}",
        divider(),
        "",
        "Balas *SIMPAN* untuk menyimpan.",
        "Balas *BATAL* untuk membatalkan.",
    ])


def registration_success(user_id: str, nama: str, username: str, role: str, nomor_wa: str) -> str:
    """SUCCESS — ringkasan akun terdaftar."""
    return "\n".join([
        f"{OK}*Registrasi berhasil.*",
        divider(),
        f"{ID} User ID      : {user_id}",
        f"{USER} Nama         : {nama}",
        f"{ID} Username     : {username}",
        f"{SHIELD} Role         : {role}",
        f"{PHONE} Nomor WA     : {nomor_wa}",
        divider(),
        "",
        "Silakan login atau ketik *MENU*.",
    ])


def registration_cancelled() -> str:
    """CANCELLED — registrasi dibatalkan."""
    return f"{BACK_ALT} Registrasi dibatalkan. Ketik *menu* untuk kembali."


def registration_error(text: str) -> str:
    """ERROR validasi registrasi (prefiks ❌)."""
    return error(text)


# Pesan error validasi registrasi (katalog 1.6) — teks tanpa prefiks.
REGISTRATION_ERRORS: dict[str, str] = {
    "nama": "Nama lengkap wajib diisi.",
    "username": "Username wajib diisi.",
    "username_used": "Username sudah digunakan. Masukkan username lain.",
    "password": "Password wajib diisi.",
    "password_min": "Password minimal {n} karakter.",
    "role": "Pilihan role tidak valid. Balas nomor 1–10.",
    "wa_used": "Nomor WhatsApp sudah terdaftar. Hubungi admin.",
}


# --------------------------------------------------------------------------
# REGISTRY
# --------------------------------------------------------------------------

def _e(code: str) -> str:
    """Shortcut builder ref singkatan agar baris registry tetap ringkas."""
    return code


UI_TEMPLATES: dict[str, dict] = {
    # ---- 1. Authentication & onboarding ----
    "UI.AUTH.GREETING": {
        "group": "1.1 Pembuka / hallo", "kind": "AUTH", "wajib": False,
        "status": "canonical", "builder": _e("welcome"),
        "note": "varian greeting aktif: command_handler (GREETING_ACTIVE)",
    },
    "UI.AUTH.GREETING_ACTIVE": {
        "group": "1.1 greeting saat session aktif", "kind": "AUTH",
        "wajib": False, "status": "canonical",
        "builder": _e("GREETING_ACTIVE"),
    },
    "UI.AUTH.LOGIN_FAILED": {
        "group": "1.2 Login gagal", "kind": "AUTH", "wajib": False,
        "status": "canonical", "builder": None,
        "note": "onboarding._handle_login_failure + prompt username",
    },
    "UI.AUTH.LOGIN_SUCCESS": {
        "group": "1.3 Login berhasil", "kind": "AUTH", "wajib": False,
        "status": "canonical", "builder": _e("login_success_block"),
    },
    "UI.AUTH.LOGOUT": {
        "group": "1.4 Logout", "kind": "AUTH", "wajib": False,
        "status": "canonical", "builder": _e("LOGOUT_MSG"),
    },
    "UI.AUTH.WHOAMI": {
        "group": "1.5 siapa saya / role / permission", "kind": "AUTH",
        "wajib": False, "status": "canonical", "builder": None,
        "note": "handler ada di command_handler._handle_whoami; katalog "
                "mencatat belum ada — catatan ketidaksesuaian (lihat laporan)",
    },
    "UI.AUTH.REGISTER_PROMPT": {
        "group": "1.6 Registrasi User (PROMPT)", "kind": "AUTH",
        "wajib": False, "status": "canonical",
        "builder": _e("registration_prompt_nama"),
        "note": "PROMPT langkah 1/5 s.d. 5/5; alur final codebase "
                "(onboarding.py) urutan step beda — Perlu verifikasi",
    },
    "UI.AUTH.REGISTER_CONFIRM": {
        "group": "1.6 Registrasi User (CONFIRM)", "kind": "AUTH",
        "wajib": False, "status": "canonical",
        "builder": _e("registration_confirm"),
    },
    "UI.AUTH.REGISTER_SUCCESS": {
        "group": "1.6 Registrasi User (SUCCESS)", "kind": "AUTH",
        "wajib": False, "status": "canonical",
        "builder": _e("registration_success"),
    },
    "UI.AUTH.REGISTER_CANCELLED": {
        "group": "1.6 Registrasi User (CANCELLED)", "kind": "AUTH",
        "wajib": False, "status": "canonical",
        "builder": _e("registration_cancelled"),
    },
    "UI.AUTH.REGISTER_ERROR": {
        "group": "1.6 Registrasi User (ERROR)", "kind": "AUTH",
        "wajib": False, "status": "canonical",
        "builder": _e("registration_error"),
        "note": "error validasi katalog 1.6",
    },
    # ---- 2. Chat, menu & fallback ----
    "UI.MENU.REPORT": {
        "group": "2.1 Menu laporan", "kind": "MENU", "wajib": False,
        "status": "canonical", "builder": _e("data_menu"),
    },
    "UI.FALLBACK.UNKNOWN": {
        "group": "2.2 Fallback / command tidak dikenal", "kind": "MENU",
        "wajib": False, "status": "canonical", "builder": None,
        "note": "pesan ValueError intent parser / session tidak valid",
    },
    "UI.MENU.MAIN": {
        "group": "Menu utama", "kind": "MENU", "wajib": False,
        "status": "canonical", "builder": _e("main_menu"),
    },
    "UI.MENU.OPERATIONAL": {
        "group": "Menu input operasional", "kind": "MENU", "wajib": False,
        "status": "canonical", "builder": _e("operational_menu"),
    },
    "UI.MENU.DATA": {
        "group": "Menu data (laporan/kelola/hapus)", "kind": "MENU",
        "wajib": False, "status": "canonical", "builder": _e("data_menu"),
    },
    "UI.MENU.CRUD": {
        "group": "Menu CRUD master", "kind": "MENU", "wajib": False,
        "status": "canonical", "builder": _e("crud_menu"),
    },
    # ---- 3. Laporan UI — 13 perintah wajib ----
    "UI.LIST.PRODUK": {
        "group": "3.1 daftar produk", "kind": "REPORT", "wajib": True,
        "status": "canonical", "builder": _e("list_renderer"),
    },
    "UI.LIST.CUSTOMER": {
        "group": "3.2 daftar customer", "kind": "REPORT", "wajib": True,
        "status": "canonical", "builder": _e("list_renderer"),
    },
    "UI.REPORT.PRODUKSI": {
        "group": "3.3 laporan produksi hari ini", "kind": "REPORT",
        "wajib": True, "status": "canonical",
        "builder": _e("header_heavy"),
    },
    "UI.REPORT.PRODUKSI_YESTERDAY": {
        "group": "3.4 laporan produksi kemarin", "kind": "REPORT",
        "wajib": True, "status": "canonical", "builder": _e("header_heavy"),
    },
    "UI.REPORT.PRODUKSI_PER_SHIFT": {
        "group": "3.5 laporan produksi hari ini per shift", "kind": "REPORT",
        "wajib": True, "status": "canonical", "builder": _e("header_heavy"),
    },
    "UI.REPORT.PRODUKSI_PER_PRODUK": {
        "group": "3.6 laporan produksi hari ini per produk", "kind": "REPORT",
        "wajib": True, "status": "canonical", "builder": _e("header_heavy"),
    },
    "UI.REPORT.PENGIRIMAN": {
        "group": "3.7 laporan pengiriman", "kind": "REPORT", "wajib": True,
        "status": "canonical", "builder": _e("header_heavy"),
    },
    "UI.REPORT.PENGIRIMAN_TODAY": {
        "group": "3.8 pengiriman hari ini", "kind": "REPORT", "wajib": True,
        "status": "canonical", "builder": _e("header_heavy"),
    },
    "UI.REPORT.PENJUALAN": {
        "group": "3.9 laporan penjualan", "kind": "REPORT", "wajib": True,
        "status": "canonical", "builder": _e("header_heavy"),
    },
    "UI.REPORT.INVOICE_DUE": {
        "group": "3.10 invoice jatuh tempo", "kind": "REPORT", "wajib": True,
        "status": "canonical", "builder": None,
        "note": "contoh lengkap di katalog 3.10; dibangun InvoiceReport",
    },
    # ---- 4. Transaction UI ----
    "UI.TRANSACTION.PRODUKSI": {
        "group": "4.1 Input produksi", "kind": "TRANSACTION", "wajib": False,
        "status": "canonical", "builder": None,
        "note": "step 1/10 s.d. 10/10 + error validasi",
    },
    "UI.TRANSACTION.PENJUALAN": {
        "group": "4.2 Input penjualan", "kind": "TRANSACTION", "wajib": False,
        "status": "canonical", "builder": _e("prompt_step"),
    },
    "UI.TRANSACTION.PENGIRIMAN": {
        "group": "4.3 Input pengiriman", "kind": "TRANSACTION", "wajib": False,
        "status": "canonical", "builder": _e("prompt_step"),
    },
    # ---- 5. Financial UI ----
    "UI.REPORT.PIUTANG": {
        "group": "5.1 Laporan piutang", "kind": "FINANCIAL", "wajib": True,
        "status": "canonical", "builder": _e("header_heavy"),
    },
    "UI.REPORT.BELUM_PEMBAYARAN": {
        "group": "5.1 list belum pembayaran", "kind": "FINANCIAL",
        "wajib": True, "status": "canonical", "builder": _e("header_heavy"),
        "note": "alias perintah 'list belum pembayaran' ke Laporan Piutang "
                "(penerimaan.unpaid_list); genapkan 13 perintah wajib katalog",
    },
    "UI.INVOICE.GATE": {
        "group": "5.2 Invoice gate/process", "kind": "FINANCIAL", "wajib": True,
        "status": "canonical", "builder": None,
        "note": "message API: Invoice Gate READY / Invoice diproses...",
    },
    # ---- 6. Error / exception UI ----
    "UI.ERROR.VALIDASI": {
        "group": "6.1 Validasi", "kind": "ERROR", "wajib": False,
        "status": "canonical", "builder": _e("error"),
    },
    "UI.ERROR.CANCEL": {
        "group": "6.2 Cancel", "kind": "ERROR", "wajib": False,
        "status": "canonical", "builder": _e("CANCEL_MSG"),
    },
    "UI.ERROR.GATEWAY": {
        "group": "6.3 Gateway error / timeout", "kind": "ERROR", "wajib": False,
        "status": "canonical", "builder": None,
        "note": "dibangkitkan apps_script_client.GatewayError",
    },
    "UI.ERROR.SESSION": {
        "group": "session tidak valid", "kind": "ERROR", "wajib": False,
        "status": "canonical", "builder": _e("SESSION_INVALID"),
    },
    "UI.ERROR.RATE_LIMIT": {
        "group": "rate limit 429", "kind": "ERROR", "wajib": False,
        "status": "BARU", "builder": None,
        "note": "format UI 429 belum ada di codebase (katalog 6.3)",
    },
    # ---- 7. Gateway/API non-UI ----
    "UI.GATEWAY.LAYER": {
        "group": "7 Gateway/API non-UI", "kind": "GATEWAY", "wajib": False,
        "status": "canonical", "builder": None,
        "note": "bukan UI WhatsApp; dokumentasi envelope JSON",
    },
    # ---- 8. Ringkasan ----
    "UI.RINGKASAN": {
        "group": "8 Ringkasan", "kind": "RINGKASAN", "wajib": False,
        "status": "canonical", "builder": None,
        "note": "13 perintah wajib + 31 kelompok format di katalog",
    },
    # ---- [BARU] template yang belum ada ----
    "UI.INVOICE.GATE_DETAIL": {
        "group": "template detail HOLD/POSTED invoice", "kind": "FINANCIAL",
        "wajib": False, "status": "BARU", "builder": None,
        "note": "katalog 5.2: belum ada di codebase",
    },
    "UI.FIXED.PRODUK": {
        "group": "template fixed produk", "kind": "REPORT", "wajib": False,
        "status": "BARU", "builder": None,
        "note": "belum ada; lihat ringkasan katalog",
    },
    "UI.FIXED.CUSTOMER": {
        "group": "template fixed customer", "kind": "REPORT", "wajib": False,
        "status": "BARU", "builder": None,
        "note": "belum ada; lihat ringkasan katalog",
    },
    "UI.PROMPT.ACTION": {
        "group": "prompt aksi Bali: 💡 *Balas:* ...", "kind": "MENU",
        "wajib": False, "status": "canonical", "builder": _e("action_prompt"),
    },
    "UI.PROMPT.MENU": {
        "group": "prompt navigasi Ketik *MENU* ...", "kind": "MENU",
        "wajib": False, "status": "canonical", "builder": None,
        "note": "MENU_PROMPT_KEMBALI + MENU_PROMPT_LOGIN",
    },
}


# Set untuk query test
WAJIB_IDS = frozenset(
    mid for mid, entry in UI_TEMPLATES.items() if entry.get("wajib")
)
BARU_IDS = frozenset(
    mid for mid, entry in UI_TEMPLATES.items()
    if entry.get("status") == "BARU"
)
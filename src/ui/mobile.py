# /home/nitesane98/Documents/Sistadim-ERP/src/ui/mobile.py
"""Aturan layout WhatsApp mobile: lebar baris, pemisah, markdown.

Semua konstanta pemisah dan lebar maksimal hidup di modul ini sehingga
test dan registry hanya bergantung pada satu sumber kebenaran tata letak.
"""

# ---- Pemisah (WAJIB pendek, tidak boleh 20+ karakter) ----
# Garis terang untuk antar-seksi; garis tebal hanya untuk heading laporan.
SEPARATOR_LIGHT = "──────────"   # 10 karakter
SEPARATOR_HEAVY = "━━━━━━━━━━━"  # 11 karakter

# ---- Ukuran ----
# Target lebar baris pada layar WhatsApp (28-32 karakter). Nilai dipakai
# untuk memvalidasi layout statis: menu, separator, heading, prompt aksi.
MAX_WIDTH = 32
MAX_SEPARATOR_WIDTH = 12
BULLET = "•"

# ---- Emoji yang diizinkan di awal baris bukan sebagai status ----
STATUS_EMOJIS = {"✅", "❌", "⚠️"}


def line_width(line: str) -> int:
    """Lebar baris dihitung dari karakter (bukan byte), cocok untuk teks chat."""
    return len(line)


def fits(line: str, max_width: int = MAX_WIDTH) -> bool:
    return line_width(line) <= max_width


def separator_ok(separator: str) -> bool:
    return 0 < line_width(separator) <= MAX_SEPARATOR_WIDTH


def iter_lines(text: str):
    return text.split("\n")


def has_double_blank(text: str) -> bool:
    """True bila ada dua baris kosong berurutan (dilarang di WhatsApp)."""
    lines = text.split("\n")
    return any(
        a.strip() == "" and b.strip() == "" for a, b in zip(lines, lines[1:])
    )


def has_heavy_markdown(text: str) -> bool:
    """True bila ada **...** atau heading '# ' (tidak dirender WhatsApp)."""
    return "**" in text or any(
        line.lstrip().startswith("#") for line in text.split("\n")
    )


def leading_emoji_ok(line: str) -> bool:
    """Max satu emoji di awal baris; baris data/label tidak wajib emoji."""
    stripped = line.strip()
    if not stripped:
        return True
    if stripped[0] == "*":
        return True  # heading *...* tanpa emoji diizinkan
    first_code = ord(stripped[0])
    # Rentang umum emoji (versi sederhana), tanpa membandingkan dengan spasi.
    return 0x1F000 <= first_code <= 0x1FAFF or first_code in (0x2195, 0x21A9) or 0x2600 <= first_code <= 0x27BF


def overlay_ok(text: str) -> dict[str, bool]:
    """Validasi sekilas teks utuh untuk aturan mobile dasar."""
    return {
        "double_blank": has_double_blank(text),
        "heavy_markdown": has_heavy_markdown(text),
    }
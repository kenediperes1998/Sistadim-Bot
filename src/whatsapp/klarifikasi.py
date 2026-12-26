# /home/nitesane98/Documents/Sistadim-ERP/src/whatsapp/klarifikasi.py
"""[REFACTOR-CENTRALIZED-REPORT-MODE] Seluruh regex piutang/pembayaran
yang sebelumnya diduplikasi (via `_PIUTANG_MODE_EXPLICIT` dan
`_PIUTANG_NAME_RE`) telah dipindahkan ke `src/services/query_filter`
sebagai satu sumber kebenaran:

    - `qf.is_piutang_specific_mode(text)`   ← summary/compact
    - `qf.extract_piutang_name(text)`       ← "piutang <name>"
    - `qf.is_payment_invoice(text)`         ← "pembayaran invoice ..."
    - `qf.extract_payment_name(text)`       ← "pembayaran <name>"

Modul ini TIDAK lagi memuat regex tersebut; hanya memakai helpers.
"""
from __future__ import annotations

import logging
import re

from src.services import query_filter as qf
from src.ui import QUESTION

logger = logging.getLogger(__name__)


KLARIFIKASI_STATE = "report_klarifikasi"
MAX_CLARIFICATION_ATTEMPTS: int = 3


KLARIFIKASI_REGISTRY: tuple[dict[str, str], ...] = (
    # ---------- REPORT (module.action = *.read) ----------
    {"module": "penjualan",  "action": "read",    "label": "laporan penjualan",   "permission": "penjualan.read",    "kind": "report"},
    {"module": "pengiriman", "action": "read",    "label": "laporan pengiriman",  "permission": "pengiriman.read",   "kind": "report"},
    {"module": "produksi",   "action": "read",    "label": "laporan produksi",    "permission": "produksi.read",     "kind": "report"},
    {"module": "piutang",    "action": "read",    "label": "laporan piutang",     "permission": "invoice.read",      "kind": "report"},
    {"module": "komisi",     "action": "read",    "label": "laporan komisi",      "permission": "komisi.read",       "kind": "report"},
    {"module": "pembayaran", "action": "read",    "label": "laporan pembayaran",  "permission": "pembayaran.read",   "kind": "report"},
    {"module": "riject",     "action": "read",    "label": "laporan riject",      "permission": "riject.read",       "kind": "report"},
    {"module": "cctv",       "action": "read",    "label": "laporan cctv",        "permission": "pengiriman.verify", "kind": "report"},
    {"module": "audit_log",  "action": "read",    "label": "laporan audit",       "permission": "audit_log.read",    "kind": "report"},
    {"module": "invoice",    "action": "read",    "label": "laporan invoice",     "permission": "invoice.read",      "kind": "report"},

    # ---------- CRUD / WORKFLOW ----------
    {"module": "penjualan",  "action": "create",  "label": "input penjualan",     "permission": "penjualan.create",  "kind": "crud"},
    {"module": "produksi",   "action": "create",  "label": "input produksi",      "permission": "produksi.create",   "kind": "crud"},
    {"module": "pengiriman", "action": "create",  "label": "input pengiriman",    "permission": "pengiriman.create", "kind": "crud"},
    {"module": "riject",     "action": "create",  "label": "input riject",        "permission": "riject.create",     "kind": "crud"},
    {"module": "invoice",    "action": "approve", "label": "input invoice",       "permission": "invoice.approve",   "kind": "crud"},
    {"module": "pembayaran", "action": "create",  "label": "input pembayaran",    "permission": "pembayaran.create", "kind": "crud"},
    {"module": "komisi",     "action": "create",  "label": "input komisi",        "permission": "komisi.create",     "kind": "crud"},
    {"module": "cctv",       "action": "verify",  "label": "validasi cctv",       "permission": "pengiriman.verify", "kind": "crud"},
)

# ---------- Menu Triggers ----------
KLARIFIKASI_TRIGGERS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("faktur", (
        "laporan invoice",
        "laporan faktur",
    )),
    ("invoice", (
        "laporan invoice",
        "laporan faktur",
        "input invoice",
    )),
    ("produksi", (
        "laporan produksi",
        "input produksi",
    )),
    ("pengiriman", (
        "laporan pengiriman",
        "input pengiriman",
        "validasi cctv",
    )),
    ("komisi", (
        "laporan komisi",
        "input komisi",
    )),
    ("pembayaran", (
        "laporan pembayaran",
        "input pembayaran",
    )),
    ("agen", (
        "laporan agen",
        "input agen",
    )),
    ("customer", (
        "laporan customer",
        "input customer",
    )),
    ("piutang", (
        "laporan piutang",
        "input piutang",
    )),
    ("batch", (
        "laporan batch",
        "input batch",
    )),
    ("jatuh tempo", (
        "laporan jatuh tempo",
    )),
    ("saldo", (
        "laporan saldo",
    )),
)


_DISAMBIGUATING_PREFIXES = re.compile(
    r"^(?:"
    r"laporan|report|lapor"
    r"|input|catat|masukkan|entri"
    r"|buat|buatkan|tambah|tambahkan|add|create"
    r"|lihat|lihatkan|tampilkan|tunjukkan|show"
    r"|cari|cek|buka|daftar|list|read"
    r"|ubah|edit|update|perbarui|perbaharui"
    r"|hapus|delete|hapuskan|buang|remove"
    r"|validasi|verifikasi"
    r"|pencairan|cairkan"
    r"|menu|help|bantuan|logout|keluar"
    r"|ringkasan|summary|total|rekap|detail|riwayat"
    r")\b",
    re.IGNORECASE,
)

_CONTEXT_INDICATORS = re.compile(
    r"\b(?:"
    r"jatuh\s*tempo|tempo|tenggang|due"
    r"|hari\s*ini|today|kemarin|kemaren|yesterday|sekarang|saat\s*ini"
    r"|bulan|tahun|tanggal|tgl"
    r"|audit"
    r"|validasi|verifikasi"
    r"|cair|cairkan|pencairan"
    r"|belum\s+bayar|belum\s+lunas|sudah\s+bayar|sudah\s+lunas"
    r"|outstanding"
    r")\b",
    re.IGNORECASE,
)


_GENERIC_TOKENS: frozenset[str] = frozenset({
    "laporan", "report", "lapor", "data", "info", "informasi",
    "lihat", "tampilkan", "daftar", "list",
    "input", "catat", "masukkan", "entri",
    "buat", "buatkan", "tambah", "tambahkan", "add", "create",
    "kelola", "update", "ubah", "edit", "perbarui",
    "hapus", "delete", "remove",
    "menu", "help", "bantuan", "logout", "keluar",
    "ringkasan", "summary", "total", "rekap", "detail", "riwayat",
    "semua", "all", "sedang", "yang", "dan", "atau",
})


def _all_suggestable_labels() -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for entry in KLARIFIKASI_REGISTRY:
        label = str(entry.get("label") or "").strip()
        if label and label not in seen:
            seen.add(label)
            out.append(label)
    for _kw, labels in KLARIFIKASI_TRIGGERS:
        for label in labels:
            clean = str(label or "").strip()
            if clean and clean not in seen:
                seen.add(clean)
                out.append(clean)
    return out


def _token_matches(token: str, label_token: str) -> bool:
    if not token or not label_token:
        return False
    if token in label_token or label_token in token:
        return True
    if abs(len(token) - len(label_token)) > 2:
        return False
    try:
        from src.ai.nlu.fuzzy import levenshtein
    except ImportError:
        return False
    max_len = max(len(token), len(label_token))
    if max_len == 0:
        return False
    if max_len < 4:
        max_distance = 1
    elif max_len <= 7:
        max_distance = 2
    else:
        max_distance = 3
    dist = levenshtein(token, label_token, max_distance=max_distance)
    if dist > max_distance:
        return False
    return (1.0 - dist / max_len) >= 0.65


def _suggest_by_token_overlap(raw: str) -> list[str]:
    tokens = [t for t in str(raw or "").lower().split() if len(t) >= 3]
    specific_tokens = [t for t in tokens if t not in _GENERIC_TOKENS]
    if not specific_tokens:
        return []
    all_labels = _all_suggestable_labels()
    scored: list[tuple[int, str]] = []
    for label in all_labels:
        label_lower = label.lower()
        label_tokens = label_lower.split()
        overlap = 0
        for t in specific_tokens:
            if t in label_lower:
                overlap += 1
                continue
            for lt in label_tokens:
                if _token_matches(t, lt):
                    overlap += 1
                    break
        if overlap > 0:
            scored.append((overlap, label))
    if not scored:
        return []
    scored.sort(key=lambda x: (-x[0], x[1]))
    top_score = scored[0][0]
    result: list[str] = []
    seen: set[str] = set()
    for score, label in scored:
        if score < top_score:
            continue
        if label in seen:
            continue
        seen.add(label)
        result.append(label)
        if len(result) >= 5:
            break
    return result


_AMBIGUOUS_SPECIFIC_RE = re.compile(
    r"^(?:laporan|report|lapor)\s+"
    r"(?:agen|customer|pelanggan)\s*$",
    re.IGNORECASE,
)

# Label yang ditampilkan saat "laporan agen" ambigu. Semuanya adalah
# label yang terdaftar di `KLARIFIKASI_REGISTRY` sehingga
# `registry_label_lookup()` mengembalikan metadata valid dan
# `_handle_klarifikasi()` dapat men-dispatch lewat `handle()`.
_AGEN_SPECIFIC_LABELS: tuple[str, ...] = (
    "laporan penjualan",
    "laporan komisi",
    "laporan piutang",
)


def detect_klarifikasi_labels(raw: str) -> list[str]:
    text = " ".join(str(raw or "").lower().split())
    if not text:
        return []

    # [FIX-REQUEST01-KLARIFIKASI] `laporan agen` / `laporan customer` /
    # `laporan pelanggan` WAJIB memicu klarifikasi walau ber-prefix
    # "laporan" — prefix tersebut ambigu (tidak menunjuk tipe laporan).
    if _AMBIGUOUS_SPECIFIC_RE.match(text):
        return list(_AGEN_SPECIFIC_LABELS)

    if _DISAMBIGUATING_PREFIXES.match(text):
        return []
    if _CONTEXT_INDICATORS.search(text):
        return []

    # [REFACTOR] Guard piutang (summary/compact) — helper terpusat.
    if qf.is_piutang_specific_mode(text):
        return []

    # [REFACTOR] Guard piutang name (drill-down).
    if qf.extract_piutang_name(text):
        return []

    # [REFACTOR] Guard payment invoice & payment name — helper terpusat.
    if qf.is_payment_invoice(text):
        return []
    if qf.extract_payment_name(text):
        return []
    if qf.is_payment_specific_mode(text):
        return []

    # [FIX-INTENT-REGISTRY] Coba trigger dari DB lebih dulu.
    db_triggers = None
    try:
        from src.services.intent_registry import get_registry as _get_reg
        db_triggers = _get_reg().clarifikasi_triggers()
    except Exception:  # noqa: BLE001
        db_triggers = None

    if db_triggers:
        for keyword, labels in db_triggers:
            if keyword in text:
                return list(labels)
        # DB punya trigger tapi tidak ada yang match → return []
        # (bukan fallback ke static, karena DB sengaja override).
        return []

    # Fallback ke trigger statis (existing behavior)
    for keyword, labels in KLARIFIKASI_TRIGGERS:
        if keyword in text:
            return list(labels)
    return []


def detect_klarifikasi_labels_smart(
    raw: str,
    *,
    nlu_result=None,
    use_claude: bool = True,
    min_confidence: float = 0.7,
) -> list[str]:
    labels = detect_klarifikasi_labels(raw)
    if labels:
        return labels

    text = " ".join(str(raw or "").strip().lower().split())
    if not text or len(text) < 3:
        return []

    if nlu_result is not None:
        is_unknown = bool(getattr(nlu_result, "is_unknown", False))
        confidence = float(getattr(nlu_result, "confidence", 0.0) or 0.0)
        if is_unknown or confidence < min_confidence:
            return _suggest_by_token_overlap(raw)
        return []

    if not use_claude:
        return _suggest_by_token_overlap(raw)

    try:
        from src.ai.nlu.claude_nlu import ClaudeNLU
        nlu = ClaudeNLU()
        if not nlu.available():
            return _suggest_by_token_overlap(raw)
        result = nlu.resolve(raw)
    except Exception as exc:  # noqa: BLE001
        logger.warning("Claude smart detection gagal: %s", exc)
        return _suggest_by_token_overlap(raw)

    if result is None:
        return _suggest_by_token_overlap(raw)

    intent = str(result.intent or "").strip().upper()
    confidence = float(result.confidence or 0.0)
    if intent and intent != "NONE" and confidence >= min_confidence:
        return []
    return _suggest_by_token_overlap(raw)


def registry_label_lookup(label: str) -> dict[str, str] | None:
    target = str(label or "").strip().lower()
    if not target:
        return None
    for entry in KLARIFIKASI_REGISTRY:
        if str(entry.get("label") or "").strip().lower() == target:
            return dict(entry)
    return None


def format_menu(labels: list[str]) -> str:
    clean_labels = [
        str(lbl).strip() for lbl in (labels or []) if str(lbl).strip()
    ]
    lines: list[str] = [
        f"{QUESTION} *Apakah maksud Anda?*",
        "",
    ]
    for idx, label in enumerate(clean_labels, 1):
        lines.append(f"{idx}. {label}")
    lines.append("")
    if clean_labels:
        lines.append(f"Balas nomor 1-{len(clean_labels)}")
    lines.append("Ketik *0* untuk kembali ke menu utama")
    lines.append("Ketik *BATAL* untuk membatalkan klarifikasi")
    return "\n".join(lines)


def format_invalid_choice(labels: list[str], attempts: int) -> str:
    return (
        f"❌ Pilihan tidak valid "
        f"(percobaan {attempts}/{MAX_CLARIFICATION_ATTEMPTS}).\n\n"
        + format_menu(labels)
    )


def format_max_attempts_exceeded() -> str:
    return (
        f"⚠️ Batas percobaan klarifikasi tercapai "
        f"({MAX_CLARIFICATION_ATTEMPTS}×).\n\n"
        "Ketik *MENU* untuk kembali ke menu utama, atau ulangi "
        "perintah dengan lebih spesifik."
    )


__all__ = [
    "KLARIFIKASI_STATE",
    "KLARIFIKASI_REGISTRY",
    "KLARIFIKASI_TRIGGERS",
    "MAX_CLARIFICATION_ATTEMPTS",
    "detect_klarifikasi_labels",
    "detect_klarifikasi_labels_smart",
    "registry_label_lookup",
    "format_menu",
    "format_invalid_choice",
    "format_max_attempts_exceeded",
]
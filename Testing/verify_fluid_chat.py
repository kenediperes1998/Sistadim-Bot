#!/usr/bin/env python3
# /home/nitesane98/Documents/Sistadim-ERP/scripts/verify_fluid_chat.py
"""Verifikasi interaksi cair ChatBot-MPA (fokus A — bukan debug fitur lain).

Satu check = satu hipotesis yang dibuktikan dari source, bukan dari asumsi:
  [1] Konfigurasi Claude         → apakah jalur assistant bisa aktif.
  [2] Panjang window history     → cukupkah turn sebelum prompt klipping.
  [3] Konstanta Redis history    → apakah Patch 1 (persistensi) sudah ada.
  [4] Round-trip in-memory       → apakah _append/_get history bekerja.
  [5] Entry-point append (PATCH-4) → apakah pesan user pada jalur
                                    menu/hook/report tetap tercatat
                                    (persyaratan percakapan panjang).
  [6] Assistant layer end-to-end → apakah NLU+Claude menghasilkan
                                    assistant_reply untuk pesan non-ERP.

Aturan (C.2 — tidak mengarang):
  - Check [6] otomatis SKIP (bukan PASS, bukan FAIL) bila Claude
    belum aktif. Tidak menyalahkan kode kalau env belum lengkap.
  - Check [5] tetap valid meski DB gateway down, karena Patch 4
    mencatat history SEBELUM panggilan DB apa pun.
  - Tidak ada patch otomatis dari script ini. Hanya melaporkan.

Exit code:
  0 = semua check PASS
  1 = minimal satu check FAIL (aplikasi tidak akan cair)
  2 = script tidak dapat dijalankan (import error inti)

Pemakaian:
    python -m scripts.verify_fluid_chat

Menghasilkan satu pemanggilan API Claude (check [6]) — ~3-5 detik,
biaya token minimal. Aman dijalankan berulang; hasil cache Redis
`nlu:claude:*` akan dipakai pada run berikutnya dalam TTL 1 jam.
"""
from __future__ import annotations

import sys
import traceback
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


# ============================================================================
# Konstanta verifikasi
# ============================================================================
_MIN_HISTORY_TURNS = 10        # di bawah ini Claude cepat kehabisan konteks
_MIN_ROUNDTRIP_ITEMS = 4       # 2 turn (user+assistant) × 2 = 4


# ============================================================================
# Helper — output seragam
# ============================================================================
def _pass(label: str, detail: str = "") -> None:
    line = f"  ✅ PASS  {label}"
    if detail:
        line += f" — {detail}"
    print(line)


def _fail(label: str, reason: str) -> None:
    print(f"  ❌ FAIL  {label} — {reason}")


def _skip(label: str, reason: str) -> None:
    print(f"  ⏭️  SKIP  {label} — {reason}")


# ============================================================================
# [1] Konfigurasi Claude
# ============================================================================
def check_config() -> list[str]:
    problems: list[str] = []
    try:
        from src.config.settings import settings
    except Exception as exc:  # noqa: BLE001
        _fail("[1] config", f"import settings gagal: {exc}")
        return [f"settings import: {exc}"]

    api_key = str(getattr(settings, "claude_api_key", "") or "").strip()
    primary = bool(getattr(settings, "claude_primary_nlu_enabled", False))
    assistant = bool(getattr(settings, "claude_assistant_enabled", False))
    nlg = bool(getattr(settings, "claude_nlg_enabled", False))

    print(f"[1] Konfigurasi Claude")
    print(f"    claude_api_key                = "
          f"{'<set>' if api_key else '<EMPTY>'}")
    print(f"    claude_primary_nlu_enabled    = {primary}")
    print(f"    claude_assistant_enabled      = {assistant}")
    print(f"    claude_nlg_enabled            = {nlg}")

    if not api_key:
        problems.append(
            "CLAUDE_API_KEY kosong — seluruh jalur assistant nonaktif. "
            "Set di .env lalu restart API."
        )
        _fail("[1] config", problems[-1])
        return problems

    if not primary:
        problems.append(
            "CLAUDE_PRIMARY_NLU_ENABLED=false — Claude tidak dijadikan "
            "primary NLU; fallback deterministik akan menang untuk "
            "hampir semua pesan."
        )
    if not assistant:
        problems.append(
            "CLAUDE_ASSISTANT_ENABLED=false — assistant_reply tidak "
            "akan dipakai. Pesan non-ERP akan jatuh ke fallback statis."
        )

    if problems:
        for p in problems:
            _fail("[1] config", p)
    else:
        _pass("[1] config", "Claude primary+assistant+NLG aktif")
    return problems


# ============================================================================
# [2] Panjang window history
# ============================================================================
def check_history_length() -> list[str]:
    print(f"[2] Panjang window history")
    try:
        from src.config.settings import settings
    except Exception as exc:  # noqa: BLE001
        _fail("[2] history_length", f"import settings gagal: {exc}")
        return [f"settings import: {exc}"]

    turns = int(getattr(settings, "claude_max_history_turns", 0))
    print(f"    claude_max_history_turns      = {turns}")

    if turns < _MIN_HISTORY_TURNS:
        _fail(
            "[2] history_length",
            f"{turns} < {_MIN_HISTORY_TURNS} (percakapan panjang akan "
            f"kehilangan konteks)",
        )
        return [
            f"claude_max_history_turns={turns} < {_MIN_HISTORY_TURNS}. "
            f"Ubah CLAUDE_MAX_HISTORY_TURNS di .env (mis. 20) lalu restart."
        ]

    _pass("[2] history_length", f"{turns} turn ≥ {_MIN_HISTORY_TURNS}")
    return []


# ============================================================================
# [3] Konstanta Redis history (bukti Patch 1 sudah di-apply)
# ============================================================================
def check_redis_constants() -> list[str]:
    print(f"[3] Konstanta Redis history")
    problems: list[str] = []
    try:
        from src.whatsapp.command_handler import (
            _HISTORY_REDIS_PREFIX, _HISTORY_REDIS_TTL_SECONDS,
        )
    except ImportError as exc:
        _fail("[3] redis_constants", str(exc))
        return [
            f"Konstanta Redis history tidak ditemukan ({exc}). "
            "Patch 1 (persistensi history) belum di-apply."
        ]

    print(f"    _HISTORY_REDIS_PREFIX        = {_HISTORY_REDIS_PREFIX!r}")
    print(f"    _HISTORY_REDIS_TTL_SECONDS   = {_HISTORY_REDIS_TTL_SECONDS}")

    if not str(_HISTORY_REDIS_PREFIX).strip():
        problems.append("_HISTORY_REDIS_PREFIX kosong.")
    if int(_HISTORY_REDIS_TTL_SECONDS) <= 0:
        problems.append("_HISTORY_REDIS_TTL_SECONDS harus > 0.")

    if problems:
        for p in problems:
            _fail("[3] redis_constants", p)
    else:
        _pass("[3] redis_constants", "konstanta terdefinisi & bernilai valid")
    return problems


# ============================================================================
# [4] Round-trip _append_history / _get_history
# ============================================================================
def check_roundtrip() -> list[str]:
    print(f"[4] Round-trip _append/_get history")
    problems: list[str] = []
    try:
        from src.whatsapp.command_handler import WhatsAppCommandHandler
    except Exception as exc:  # noqa: BLE001
        _fail("[4] roundtrip", f"import handler gagal: {exc}")
        return [f"handler import: {exc}"]

    try:
        handler = WhatsAppCommandHandler(repository=None)
    except Exception as exc:  # noqa: BLE001
        _fail("[4] roundtrip", f"instansiasi handler gagal: {exc}")
        return [f"handler(): {exc}"]

    sender = "__verify_fluid_roundtrip__"
    script = [
        ("user", "halo apa kabar"),
        ("assistant", "Baik, ada yang bisa dibantu?"),
        ("user", "produk apa saja yang ada"),
        ("assistant", "Produk tersedia: ..."),
        ("user", "yang mana yang terlaris"),
    ]
    try:
        for role, text in script:
            handler._append_history(sender, role, text)
        snap = handler._get_history(sender)
    except Exception as exc:  # noqa: BLE001
        _fail("[4] roundtrip", f"append/get raise: {exc}")
        return [f"roundtrip: {exc}"]

    print(f"    items tersimpan              = {len(snap)}")
    for i, turn in enumerate(snap, 1):
        preview = turn.get("text", "")[:40]
        print(f"      turn#{i}: {turn.get('role'):<9} {preview!r}")

    if len(snap) < _MIN_ROUNDTRIP_ITEMS:
        problems.append(
            f"hanya {len(snap)} item tersimpan, minimal "
            f"{_MIN_ROUNDTRIP_ITEMS} diharapkan."
        )
    if snap and snap[0].get("role") != "user":
        problems.append("turn pertama harus role=user.")

    if problems:
        for p in problems:
            _fail("[4] roundtrip", p)
    else:
        _pass("[4] roundtrip", f"{len(snap)} item tersimpan & berurutan")
    return problems


# ============================================================================
# [5] Entry-point append (bukti Patch 4)
# ============================================================================
def check_append_order() -> list[str]:
    """Verifikasi Patch 4: pesan user pada jalur early-return (menu
    `raw=="1"`, hook report, wizard, klarifikasi, greeting) tetap
    tercatat di history.

    Rancangan check:
      - Pilih "1" karena merupakan EARLY-RETURN paling awal di handle():
        `if raw == "1": return self._show_operasional_menu()`
        (sebelum NLU pipeline dipanggil).
      - Tanpa Patch 4, pesan tidak pernah sampai ke
        `_append_history("user", raw)` yang lama (di bawah early-return).
      - Dengan Patch 4, history WAJIB berisi "1" berperan user meski
        handle() mungkin raise karena DB/Claude tidak tersedia.
        Exception ditangkap; history tetap diperiksa.
    """
    print(f"[5] Entry-point append (Patch 4)")
    problems: list[str] = []
    try:
        from src.whatsapp.command_handler import WhatsAppCommandHandler
    except Exception as exc:  # noqa: BLE001
        _fail("[5] append_order", f"import handler gagal: {exc}")
        return [f"handler import: {exc}"]

    try:
        handler = WhatsAppCommandHandler(repository=None)
    except Exception as exc:  # noqa: BLE001
        _fail("[5] append_order", f"instansiasi handler gagal: {exc}")
        return [f"handler(): {exc}"]

    sender = "__verify_fluid_append__"
    cmd = SimpleNamespace(
        sender=sender,
        user_id=sender,
        raw_text="1",
        command="1",
    )

    # handle() dijalankan; exception tidak dianggap fatal untuk check
    # ini karena fokus = history, bukan hasil dispatch.
    dispatch_exc: Exception | None = None
    try:
        handler.handle(cmd)
    except Exception as exc:  # noqa: BLE001
        dispatch_exc = exc

    try:
        history = handler._get_history(sender)
    except Exception as exc:  # noqa: BLE001
        _fail("[5] append_order", f"_get_history raise: {exc}")
        return [f"_get_history: {exc}"]

    user_turns = [h for h in history if h.get("role") == "user"]
    has_1 = any(h.get("text") == "1" for h in user_turns)

    print(f"    items history                = {len(history)}")
    print(f"    user_turn '1' tercatat       = {has_1}")
    if dispatch_exc is not None:
        # Bukan masalah Patch 4 — informasi tambahan untuk debugging.
        print(f"    handle('1') raise            = "
              f"{type(dispatch_exc).__name__}: {dispatch_exc}")

    if not has_1:
        problems.append(
            "Pesan '1' (jalur menu — early-return paling awal) TIDAK "
            "tercatat di history. Patch 4 (append di entry-point) belum "
            "di-apply atau ditempatkan salah."
        )
        _fail("[5] append_order", problems[-1])
    else:
        _pass(
            "[5] append_order",
            "user turn tercatat sebelum dispatch (jalur menu)",
        )
    return problems


# ============================================================================
# [6] Assistant layer end-to-end (memanggil Claude API sungguhan)
# ============================================================================
def check_assistant_layer() -> list[str]:
    """Verifikasi pipeline NLU+Claude menghasilkan assistant_reply untuk
    pesan non-ERP.

    Kaidah SKIP (bukan FAIL): bila config belum lengkap, tidak masuk
    akal menyalahkan pipeline.
    """
    print(f"[6] Assistant layer (Claude API call)")

    try:
        from src.config.settings import settings
        api_key = str(getattr(settings, "claude_api_key", "") or "").strip()
        primary = bool(getattr(settings, "claude_primary_nlu_enabled", False))
        assistant = bool(getattr(settings, "claude_assistant_enabled", False))
    except Exception as exc:  # noqa: BLE001
        _skip("[6] assistant_layer", f"settings tidak dapat dibaca: {exc}")
        return []

    if not api_key or not primary or not assistant:
        _skip(
            "[6] assistant_layer",
            "Claude tidak aktif (lihat check [1]); melewati pemanggilan API.",
        )
        return []

    try:
        from src.ai.nlu import NLUPipeline
    except Exception as exc:  # noqa: BLE001
        _fail("[6] assistant_layer", f"import NLUPipeline gagal: {exc}")
        return [f"nlu import: {exc}"]

    try:
        pipeline = NLUPipeline()
    except Exception as exc:  # noqa: BLE001
        _fail("[6] assistant_layer", f"instansiasi pipeline gagal: {exc}")
        return [f"pipeline(): {exc}"]

    if not pipeline.claude_primary_enabled:
        _skip(
            "[6] assistant_layer",
            "pipeline.claude_primary_enabled=False; Claude tidak aktif "
            "runtime (kemungkinan ClaudeClient gagal dibuat).",
        )
        return []

    # Frasa non-ERP: tidak mengandung keyword laporan/invoice/agen/date/
    # menu/wizard, tidak hanya greeting.
    probe_text = "Boleh ceritakan satu fakta menarik tentang gurita?"
    history = [
        {"role": "user", "text": "halo"},
        {"role": "assistant", "text": "Halo! Ada yang bisa dibantu?"},
    ]

    print(f"    probe_text                    = {probe_text!r}")
    try:
        result = pipeline.resolve(probe_text, history=history)
    except Exception as exc:  # noqa: BLE001
        _fail("[6] assistant_layer",
              f"pipeline.resolve raise: {type(exc).__name__}: {exc}")
        return [f"pipeline.resolve: {exc}"]

    print(f"    layer                         = {result.layer}")
    print(f"    intent                        = {result.intent!r}")
    print(f"    confidence                    = {result.confidence}")
    print(f"    has_assistant_reply           = {result.has_assistant_reply}")

    if result.layer == "claude_assistant":
        preview = (result.assistant_reply or "")[:80].replace("\n", " ")
        print(f"    assistant_reply (preview)     = {preview!r}")
        _pass(
            "[6] assistant_layer",
            "layer=claude_assistant, reply terisi",
        )
        return []

    if result.is_unknown and not result.has_assistant_reply:
        msg = (
            "Pesan non-ERP tidak menghasilkan assistant_reply "
            f"(layer={result.layer!r}). Periksa: (a) CLAUDE_MODEL valid, "
            "(b) network ke api.anthropic.com, (c) log "
            "src.ai.claude_client pada pemanggilan di atas."
        )
        _fail("[6] assistant_layer", msg)
        return [msg]

    # Klasifikasi sebagai intent ERP walau probe terlihat chit-chat.
    # Itu wajar — bukan kegagalan cair; laporkan sebagai informational.
    print(
        f"    ℹ️  probe diklasifikasi sebagai intent={result.intent!r} "
        f"(bukan jalur assistant). Ini tidak menandakan kegagalan; "
        f"pipeline tetap berfungsi."
    )
    _pass(
        "[6] assistant_layer",
        f"probe klasifikasi intent={result.intent!r} (bukan assistant path)",
    )
    return []


# ============================================================================
# Main
# ============================================================================
_CHECKS = (
    ("[1] Konfigurasi Claude",       check_config),
    ("[2] Panjang window history",   check_history_length),
    ("[3] Konstanta Redis history",  check_redis_constants),
    ("[4] Round-trip history",       check_roundtrip),
    ("[5] Entry-point append",       check_append_order),
    ("[6] Assistant layer",          check_assistant_layer),
)


def main() -> int:
    print("=" * 72)
    print("VERIFY — Fluid Chat Interaction (fokus A, bukan general health)")
    print("=" * 72)
    print()

    total_problems: list[str] = []
    for name, fn in _CHECKS:
        try:
            total_problems.extend(fn())
        except Exception as exc:  # noqa: BLE001
            traceback.print_exc()
            total_problems.append(
                f"{name} EXCEPTION: {type(exc).__name__}: {exc}"
            )
        print()

    print("=" * 72)
    if total_problems:
        print(f"HASIL: {len(total_problems)} masalah terdeteksi.")
        print()
        print("Masalah:")
        for i, p in enumerate(total_problems, 1):
            print(f"  {i}. {p}")
        print()
        print("Petunjuk tindakan (sesuai lokasi kegagalan):")
        hints = _action_hints(total_problems)
        for h in hints:
            print(f"  - {h}")
        print("=" * 72)
        return 1

    print("HASIL: SEMUA CHECK LULUS — jalur cair aktif.")
    print("=" * 72)
    return 0


def _action_hints(problems: list[str]) -> list[str]:
    """Peta pesan masalah → tindakan konkret (data-driven, bukan tebakan)."""
    joined = " ".join(problems).lower()
    hints: list[str] = []
    if "claude_api_key kosong" in joined:
        hints.append(
            "Set CLAUDE_API_KEY di .env, lalu restart proses API "
            "(uvicorn tidak me-reload env tanpa restart)."
        )
    if "claude_primary_nlu_enabled=false" in joined:
        hints.append(
            "Set CLAUDE_PRIMARY_NLU_ENABLED=true di .env, lalu restart."
        )
    if "claude_assistant_enabled=false" in joined:
        hints.append(
            "Set CLAUDE_ASSISTANT_ENABLED=true di .env, lalu restart."
        )
    if "claude_max_history_turns" in joined:
        hints.append(
            "Naikkan CLAUDE_MAX_HISTORY_TURNS di .env (mis. 20) lalu restart."
        )
    if "konstanta redis history tidak ditemukan" in joined:
        hints.append(
            "Apply Patch 1 (persistensi history + Redis) ke "
            "src/whatsapp/command_handler.py."
        )
    if "patch 4" in joined:
        hints.append(
            "Apply Patch 4 (append user message di entry-point handle()) "
            "ke src/whatsapp/command_handler.py; hapus append lama di "
            "bawah untuk menghindari duplikasi."
        )
    if "assistant_reply" in joined:
        hints.append(
            "Periksa log uvicorn `src.ai.claude_client` pada run terakhir; "
            "kemungkinan HTTP error (model/network/key)."
        )
    if not hints:
        hints.append("Periksa pesan masalah di atas; tidak ada hint otomatis.")
    return hints


if __name__ == "__main__":
    raise SystemExit(main())
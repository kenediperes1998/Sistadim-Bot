"""Verifikasi fitur A.1: Dynamic Prompt + Tool Use + RAG.

Semua cek berbasis DATA AKTUAL (bukan mock). Read-only, tidak menulis DB.

Pemakaian:
    python -m scripts.verify_ai_dynamic --all
    python -m scripts.verify_ai_dynamic --check-pgvector
    python -m scripts.verify_ai_dynamic --check-pg-trgm
    python -m scripts.verify_ai_dynamic --check-context-injector
    python -m scripts.verify_ai_dynamic --check-tools
    python -m scripts.verify_ai_dynamic --check-rag "laporan invoice jatuh tempo"
    python -m scripts.verify_ai_dynamic --check-claude-tools
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


# ============================================================
# Cek prasyarat
# ============================================================
def check_pgvector() -> tuple[bool | None, str]:
    """INFO-only: pgvector adalah ALTERNATIF, bukan requirement A.1.

    Design A.1 memakai lexical RAG via `pg_trgm` (terverifikasi
    terpasang di schema `security`). pgvector TIDAK dipakai.
    """
    try:
        from sqlalchemy import text
        from src.database.connection import pg_engine
        with pg_engine.connect() as c:
            avail = c.execute(text(
                "SELECT 1 FROM pg_available_extensions "
                " WHERE name = 'vector'"
            )).fetchone()
            inst = c.execute(text(
                "SELECT 1 FROM pg_extension WHERE extname = 'vector'"
            )).fetchone()
        if inst:
            return True, "pgvector INSTALLED (opsional; design A.1 pakai pg_trgm)"
        if avail:
            return None, (
                "pgvector AVAILABLE but NOT installed "
                "(opsional; design A.1 pakai pg_trgm)"
            )
        return None, (
            "pgvector NOT available "
            "(opsional; design A.1 pakai pg_trgm)"
        )
    except Exception as exc:
        return False, f"check gagal: {exc}"


def check_pg_trgm() -> tuple[bool | None, str]:
    try:
        from sqlalchemy import text
        from src.database.connection import pg_engine
        with pg_engine.connect() as c:
            ext = c.execute(text(
                "SELECT n.nspname FROM pg_extension e "
                " JOIN pg_namespace n ON n.oid = e.extnamespace "
                " WHERE e.extname = 'pg_trgm' LIMIT 1"
            )).fetchone()
            idx = c.execute(text(
                "SELECT indexname FROM pg_indexes "
                " WHERE schemaname = 'security' "
                "   AND indexname = 'idx_lexicon_phrase_trgm'"
            )).fetchone()
    except Exception as exc:
        return False, f"check gagal: {exc}"
    if not ext:
        return False, (
            "pg_trgm NOT installed (lihat 002_security_tables.sql)"
        )
    if not idx:
        return False, (
            "idx_lexicon_phrase_trgm NOT found (lihat 005_indexes.sql)"
        )
    return True, (
        f"pg_trgm INSTALLED (schema={ext[0]}) + "
        f"idx_lexicon_phrase_trgm EXISTS"
    )


# ============================================================
# Cek fitur
# ============================================================
def check_context_injector(probe_text: str) -> tuple[bool | None, str]:
    try:
        from src.ai.context_injector import ContextInjector
    except Exception as exc:
        return False, f"import gagal: {exc}"

    # [PATCH-DETECT] Pastikan patch FIX-TRGM-SCHEMA sudah diterapkan.
    if not hasattr(ContextInjector, "_resolve_trgm_schema"):
        return False, (
            "PATCH BELUM DITERAPKAN: ContextInjector tidak memiliki "
            "method _resolve_trgm_schema(). Ganti seluruh isi "
            "src/ai/context_injector.py dengan source versi terbaru."
        )

    try:
        injector = ContextInjector()
        injected = injector.build(
            user_id=None, text=probe_text, history=None,
        )
        block = injected.to_prompt_block()
    except Exception as exc:
        return False, f"build/to_prompt_block gagal: {exc}"

    if not block:
        return False, (
            "to_prompt_block() menghasilkan string kosong — periksa "
            "koneksi DB + data lexicon"
        )

    has_catalog = bool(
        injected.catalog.get("sheets") or injected.catalog.get("products")
    )
    has_rag = bool(injected.rag_snippets)
    if not (has_catalog or has_rag):
        return False, (
            "Konteks kosong: tidak ada katalog maupun RAG snippet. "
            "Kemungkinan DB tidak dapat diakses atau lexicon kosong."
        )
    return True, (
        f"OK (catalog.sheets={len(injected.catalog.get('sheets') or [])}, "
        f"catalog.products={len(injected.catalog.get('products') or [])}, "
        f"rag={len(injected.rag_snippets)})"
    )


def check_tools(user_id: str | None) -> tuple[bool | None, str]:
    try:
        from src.ai.tools import TOOL_DEFINITIONS, ToolExecutor
    except Exception as exc:
        return False, f"import gagal: {exc}"

    names = {t.get("name") for t in TOOL_DEFINITIONS}
    if not {"dispatch_intent", "list_intents"}.issubset(names):
        return False, f"tool yang wajib tidak lengkap: {sorted(names)}"

    executor = ToolExecutor(user_id=user_id or "")
    list_res = executor.execute("list_intents", {})
    if not list_res.get("ok"):
        return False, f"list_intents gagal: {list_res.get('error')}"
    intents = list_res.get("intents") or []
    if not intents:
        return False, "list_intents() kosong (IntentRegistry tidak terisi)"

    bad = executor.execute(
        "dispatch_intent", {"intent_key": "__NONEXISTENT__"},
    )
    if bad.get("ok"):
        return False, "dispatch_intent tidak menolak intent_key tidak valid"
    return True, (
        f"OK (tools={sorted(names)}, intents_count={len(intents)}, "
        f"invalid-intent ditolak)"
    )


def check_rag(probe_text: str) -> tuple[bool | None, str]:
    try:
        from src.ai.context_injector import ContextInjector
    except Exception as exc:
        return False, f"import gagal: {exc}"

    # [PATCH-DETECT] Sinyal jelas bila file belum diganti.
    if not hasattr(ContextInjector, "_resolve_trgm_schema"):
        return False, (
            "PATCH BELUM DITERAPKAN: ContextInjector tidak memiliki "
            "method _resolve_trgm_schema(). Ganti seluruh isi "
            "src/ai/context_injector.py dengan source versi terbaru."
        )

    try:
        injector = ContextInjector(rag_limit=5, rag_min_similarity=0.20)
        schema = injector._resolve_trgm_schema()
        results = injector._retrieve_rag(probe_text)
    except Exception as exc:
        return False, f"retrieve_rag exception: {exc}"

    if results:
        top = results[0]
        return True, (
            f"OK (schema={schema!r}, n={len(results)}, "
            f"top={top['phrase']!r} -> intent={top['intent']!r} "
            f"sim={top['similarity']:.3f})"
        )

    # 0 hasil — pisahkan corpus kosong vs threshold vs probe tidak cocok.
    try:
        from sqlalchemy import text
        from src.database.connection import pg_engine
        with pg_engine.connect() as c:
            cnt = c.execute(text(
                "SELECT count(*) FROM security.lexicon "
                " WHERE is_active = TRUE AND status = 'APPROVED'"
            )).scalar() or 0
    except Exception as exc:
        return False, (
            f"0 hasil RAG untuk {probe_text!r}; "
            f"gagal cek corpus: {exc}"
        )

    if not cnt:
        return False, (
            "0 hasil RAG. security.lexicon KOSONG untuk "
            "status='APPROVED' AND is_active=TRUE. Isi corpus "
            "via src.ai.lexicon.distiller + LexiconPromoter.promote."
        )
    return False, (
        f"0 hasil RAG meskipun corpus berisi {cnt} baris. "
        f"Frasa probe {probe_text!r} tidak mirip dengan satu pun "
        f"baris APPROVED (threshold=0.20). Coba frasa lain atau "
        f"tambahkan frasa terkait ke lexicon."
    )


def check_claude_tools() -> tuple[bool | None, str]:
    try:
        from src.ai.claude_client import ClaudeClient
    except Exception as exc:
        return False, f"import gagal: {exc}"
    try:
        client = ClaudeClient()
    except Exception as exc:
        return False, (
            f"ClaudeClient() gagal init: {exc} "
            "(kemungkinan CLAUDE_API_KEY belum diset)"
        )
    if not hasattr(client, "generate_with_tools"):
        return False, "method generate_with_tools() tidak ditemukan"
    return True, (
        "OK (ClaudeClient.generate_with_tools tersedia; "
        "pemanggilan API tidak dilakukan untuk menghindari biaya)"
    )


# ============================================================
# Main
# ============================================================
def _run(label: str, status, detail: str) -> bool:
    """status: True=PASS, False=FAIL, None=INFO (tidak mempengaruhi overall)."""
    if status is None:
        mark = "INFO"
    else:
        mark = "PASS" if status else "FAIL"
    print(f"[{mark}] {label}: {detail}")
    return status is not False


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(
        description="Verifikasi A.1 (Dynamic Prompt + Tool Use + RAG)."
    )
    p.add_argument("--check-pgvector", action="store_true")
    p.add_argument("--check-pg-trgm", action="store_true")
    p.add_argument("--check-context-injector", action="store_true")
    p.add_argument("--check-tools", action="store_true")
    p.add_argument("--check-claude-tools", action="store_true")
    p.add_argument("--check-rag", metavar="TEXT", default=None)
    p.add_argument("--user-id", default=None,
                   help="user_id untuk cek tool dispatch (opsional)")
    p.add_argument("--probe", default="laporan invoice jatuh tempo",
                   help="teks probe untuk cek context/RAG")
    p.add_argument("--all", action="store_true")
    args = p.parse_args(argv if argv is not None else sys.argv[1:])

    checks: list[tuple[str, callable]] = []
    if args.all or args.check_pgvector:
        checks.append(("check_pgvector", check_pgvector))
    if args.all or args.check_pg_trgm:
        checks.append(("check_pg_trgm", check_pg_trgm))
    if args.all or args.check_context_injector:
        checks.append((
            "check_context_injector",
            lambda: check_context_injector(args.probe),
        ))
    if args.all or args.check_tools:
        checks.append(("check_tools", lambda: check_tools(args.user_id)))
    if args.all or args.check_claude_tools:
        checks.append(("check_claude_tools", check_claude_tools))
    if args.all or args.check_rag:
        probe = args.check_rag or args.probe
        checks.append(("check_rag", lambda: check_rag(probe)))

    if not checks:
        p.print_help()
        return 1

    all_ok = True
    for name, fn in checks:
        try:
            ok, detail = fn()
        except Exception as exc:  # noqa: BLE001
            ok, detail = False, f"exception: {exc}"
        if not _run(name, ok, detail):
            all_ok = False
    print()
    print("SEMUA OK" if all_ok else "ADA YANG GAGAL — periksa detail di atas.")
    return 0 if all_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
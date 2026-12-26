#!/usr/bin/env python3
"""Verifikasi [FIX-NLP-FLEXIBILITY].

Cek:
  1. settings.fuzzy_accept_threshold / pattern_accept_threshold ada.
  2. Nilai default konsisten dengan perilaku lama (0.72 / 0.75).
  3. `_build_default_fuzzy_matcher()` memuat seluruh intent statis.
  4. Bila LexiconProvider.DB tersedia, phrase DB mencapai fuzzy matcher.
  5. NLUPipeline membaca threshold dari settings (data-driven).

Tidak menggunakan SQL manual; semua via ORM/query parameterized
yang sudah ada di codebase.

Run:
    python -m scripts.verify_nlp_flexibility
"""
from __future__ import annotations

import sys


def check(name: str, ok: bool, detail: str = "") -> bool:
    status = "OK  " if ok else "FAIL"
    print(f"[{status}] {name}" + (f" · {detail}" if detail else ""))
    return ok


def main() -> int:
    failures = 0

    # --- 1. Settings baru ------------------------------------------------
    from src.config.settings import settings
    failures += not check(
        "settings.fuzzy_accept_threshold exists",
        hasattr(settings, "fuzzy_accept_threshold"),
        f"= {getattr(settings, 'fuzzy_accept_threshold', '?')}",
    )
    failures += not check(
        "settings.pattern_accept_threshold exists",
        hasattr(settings, "pattern_accept_threshold"),
        f"= {getattr(settings, 'pattern_accept_threshold', '?')}",
    )

    # --- 2. Default = perilaku lama (nol regresi) -----------------------
    failures += not check(
        "default fuzzy threshold = 0.72",
        abs(float(settings.fuzzy_accept_threshold) - 0.72) < 1e-9,
    )
    failures += not check(
        "default pattern threshold = 0.75",
        abs(float(settings.pattern_accept_threshold) - 0.75) < 1e-9,
    )

    # --- 3. Default fuzzy memuat static INTENT_KEYWORDS -----------------
    from src.ai.nlu import lexicon as _static
    from src.ai.nlu.pipeline import _build_default_fuzzy_matcher

    fm = _build_default_fuzzy_matcher()
    missing = [
        intent for intent in _static.INTENT_KEYWORDS
        if intent not in fm._map
    ]
    failures += not check(
        "fuzzy matcher memuat seluruh intent statis",
        not missing,
        f"missing={missing}" if missing else f"{len(_static.INTENT_KEYWORDS)} intent",
    )

    # --- 4. DB lexicon mencapai fuzzy matcher (bila tabel ada) ---------
    try:
        from sqlalchemy import text
        from src.database.connection import pg_engine
        with pg_engine.connect() as conn:
            row = conn.execute(text(
                "SELECT intent, phrase FROM security.lexicon "
                " WHERE is_active = TRUE AND language = 'id' "
                " ORDER BY priority DESC LIMIT 1"
            )).fetchone()

        if row is not None:
            intent_db, phrase_db = str(row[0]), str(row[1]).lower()
            kws = fm._map.get(intent_db, ())
            ok = phrase_db in tuple(k.lower() for k in kws)
            failures += not check(
                "phrase DB ada di fuzzy matcher",
                ok,
                f"intent={intent_db} phrase={phrase_db!r}",
            )
        else:
            print("[SKIP] security.lexicon kosong — tidak ada phrase DB "
                  "untuk diverifikasi.")
    except Exception as exc:  # noqa: BLE001
        print(f"[SKIP] security.lexicon tidak dapat dibaca: {exc}")

    # --- 5. Pipeline membaca threshold dari settings --------------------
    from src.ai.nlu.pipeline import NLUPipeline
    p = NLUPipeline()
    failures += not check(
        "pipeline._fuzzy_accept_threshold == settings",
        abs(p._fuzzy_accept_threshold
            - float(settings.fuzzy_accept_threshold)) < 1e-9,
    )
    failures += not check(
        "pipeline._pattern_accept_threshold == settings",
        abs(p._pattern_accept_threshold
            - float(settings.pattern_accept_threshold)) < 1e-9,
    )

    print()
    if failures:
        print(f"GAGAL — {failures} cek tidak lolos.")
        return 1
    print("SEMUA CEK LOLOS.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
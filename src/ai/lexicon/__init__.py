# /home/nitesane98/Documents/Sistadim-ERP/src/ai/lexicon/__init__.py
"""Paket lexicon continuous learning.

Komponen:
    promoter  — promote lexicon_candidate → lexicon (post-review admin)
    distiller — Claude-assisted distillation: chat_log → lexicon_candidate

Lazy-import via __getattr__ (PEP 562) agar `python -m src.ai.lexicon.distiller`
tidak memicu RuntimeWarning (double-import).
"""
from __future__ import annotations

from typing import Any

__all__ = ["LexiconPromoter", "LexiconDistiller"]


def __getattr__(name: str) -> Any:
    if name == "LexiconPromoter":
        from src.ai.lexicon.promoter import LexiconPromoter
        return LexiconPromoter
    if name == "LexiconDistiller":
        from src.ai.lexicon.distiller import LexiconDistiller
        return LexiconDistiller
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
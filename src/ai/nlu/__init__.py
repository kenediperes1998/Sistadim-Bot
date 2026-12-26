# /home/nitesane98/Documents/Sistadim-ERP/src/ai/nlu/__init__.py
"""SISTADIM NLU — layered natural language understanding.

Public API:
    from src.ai.nlu import NLUPipeline, NLUResult

L4 = Claude (Anthropic).

Constraint:
    - Pure text processing untuk L1-L3; L4 hanya memahami, tidak mengeksekusi.
    - Tidak menyentuh Google Sheets atau Apps Script.
    - Tidak menambah/mengubah schema A/B/C.
"""
from src.ai.nlu.normalizer import Normalizer, NormalizedText
from src.ai.nlu.fuzzy import FuzzyMatcher, FuzzyMatch
from src.ai.nlu.slot_filler import SlotFiller, NLUSlots
from src.ai.nlu.multi_intent import split_multi_intent
from src.ai.nlu.claude_nlu import ClaudeNLU, ClaudeNLUResult
from src.ai.nlu.metrics import nlu_metrics, NLUMetrics
from src.ai.nlu.pipeline import NLUPipeline, NLUResult

__all__ = [
    "Normalizer",
    "NormalizedText",
    "FuzzyMatcher",
    "FuzzyMatch",
    "SlotFiller",
    "NLUSlots",
    "split_multi_intent",
    "ClaudeNLU",
    "ClaudeNLUResult",
    "nlu_metrics",
    "NLUMetrics",
    "NLUPipeline",
    "NLUResult",
]

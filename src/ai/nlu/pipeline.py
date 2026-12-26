# /home/nitesane98/Documents/Sistadim-ERP/src/ai/nlu/pipeline.py
"""Orchestrator NLU SISTADIM (L1-L4) — Claude sebagai otak utama.

[FIX-PASSIVE-CLAUDE — iterasi 1]
  - `NLUResult` mendapat `assistant_reply` + `suggested_action`.
  - `NLUResult.is_unknown` False bila `assistant_reply` terisi.
  - `resolve()` / `resolve_async()` menerima `history`.
  - Layer `"claude_assistant"` untuk pesan non-ERP yang dibalas natural.

[FIX-ASSISTANT-LOW-CONFIDENCE — iterasi 2]
  - Threshold terpisah untuk jalur assistant
    (`claude_assistant_min_confidence`, default 0.4).

[FIX-NONE-INTENT-LEAK — iterasi 3]
  - Bug pre-existing: `_INTENT_CANONICAL` memetakan "NONE" → "unknown"
    karena `ALLOWED_INTENTS["unknown"]` bernilai None lalu di-`or` dengan
    `_lower` ("unknown"). Akibatnya `_canonical_intent("NONE")` mengembalikan
    "unknown" (truthy), sehingga pipeline menganggap payload Claude NONE
    sebagai intent ERP valid dan **tidak pernah** masuk jalur assistant.
  - Fix 1 (root): loop pembangunan `_INTENT_CANONICAL` men-skip entri
    dengan `_lower == "unknown"`.
  - Fix 2 (defensif): `_canonical_intent()` mem-normalisasi hasil
    "unknown" / "none" menjadi None.

Constraint tidak berubah:
  - Tidak ada eksekusi transaksi di sini.
  - Modul ini tidak mengubah intent parser lama; bersifat additive.
  - Semua pemanggil lama tetap kompatibel — `history` default None.
"""
from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from typing import Any, Callable, Iterable

from src.ai.nlu.claude_nlu import ClaudeNLU
from src.ai.nlu.fuzzy import FuzzyMatcher
from src.ai.nlu.metrics import nlu_metrics
from src.ai.nlu.multi_intent import split_multi_intent
from src.ai.nlu.normalizer import NormalizedText, Normalizer
from src.ai.nlu.slot_filler import NLUSlots, SlotFiller
from src.ai.response_validator import (
    ALLOWED_INTENTS,
    CLAUDE_INTENT_TO_CANONICAL,
)

logger = logging.getLogger(__name__)


# ============================================================
# Result dataclass
# ============================================================
@dataclass
class NLUResult:
    layer: str
    intent: str | None
    entity: str | None
    slots: NLUSlots
    confidence: float
    normalized: NormalizedText
    raw_text: str
    parts: list["NLUResult"] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    claude_reason: str | None = None
    assistant_reply: str | None = None
    suggested_action: str | None = None

    @property
    def has_assistant_reply(self) -> bool:
        return bool(self.assistant_reply and self.assistant_reply.strip())

    @property
    def is_unknown(self) -> bool:
        if self.has_assistant_reply:
            return False
        return self.intent is None or self.layer == "unknown"

    def to_dict(self) -> dict[str, Any]:
        return {
            "layer": self.layer,
            "intent": self.intent,
            "entity": self.entity,
            "confidence": round(self.confidence, 4),
            "slots": {
                "date": self.slots.date.isoformat() if self.slots.date else None,
                "date_preset": self.slots.date_preset,
                "sheet": self.slots.sheet,
                "product": self.slots.product,
                "vehicle": self.slots.vehicle,
                "shift": self.slots.shift,
                "status": self.slots.status,
                "parameter_type": self.slots.parameter_type,
                "missing": list(self.slots.missing),
            },
            "notes": list(self.notes),
            "claude_reason": self.claude_reason,
            "assistant_reply": self.assistant_reply,
            "suggested_action": self.suggested_action,
            "parts": [p.to_dict() for p in self.parts],
        }


_SLOT_FILLER_DEFAULT_TTL_SECONDS = 900


# ============================================================
# Konfigurasi runtime (settings-driven, fallback aman)
# ============================================================
def _resolve_claude_primary_default() -> bool:
    try:
        from src.config.settings import settings
        return bool(getattr(settings, "claude_primary_nlu_enabled", True))
    except Exception:  # noqa: BLE001
        return True


def _assistant_min_confidence() -> float:
    """[FIX-ASSISTANT-LOW-CONFIDENCE] Threshold terpisah untuk jalur
    assistant. Pesan non-ERP dari Claude umumnya confidence 0.3-0.6,
    jauh di bawah `claude_min_confidence` (0.70)."""
    try:
        from src.config.settings import settings
        v = float(
            getattr(settings, "claude_assistant_min_confidence", 0.4)
        )
        return max(0.0, min(1.0, v))
    except Exception:  # noqa: BLE001
        return 0.4


# ============================================================
# Phrase-matcher deterministik
# ============================================================
def _match_compound_intent(text: str) -> str | None:
    """Return intent yang punya frasa multi-kata cocok di `text`.

    Frasa terpanjang menang. Kandidat: nama intent (dict key) + keyword
    multi-kata dari `lexicon.INTENT_KEYWORDS`.
    """
    try:
        from src.ai.nlu.lexicon import INTENT_KEYWORDS
    except Exception:
        return None

    low = " ".join(str(text or "").lower().split())
    if not low:
        return None

    best_intent: str | None = None
    best_len = 0
    for intent, kws in INTENT_KEYWORDS.items():
        candidates: tuple[str, ...] = (intent, *tuple(kws))
        for kw in candidates:
            kw_clean = " ".join(str(kw).strip().lower().split())
            if not kw_clean or " " not in kw_clean:
                continue
            if kw_clean in low and len(kw_clean) > best_len:
                best_len = len(kw_clean)
                best_intent = intent
    return best_intent

def _build_default_fuzzy_matcher() -> FuzzyMatcher:
    """[FIX-NLP-FLEXIBILITY] Default FuzzyMatcher = static ⊕ DB lexicon.

    Sebelumnya default `FuzzyMatcher()` hanya memakai
    `lexicon.INTENT_KEYWORDS` statis. DB lexicon
    (`security.lexicon` — hasil `LexiconPromoter.promote()`) TIDAK
    pernah sampai ke fuzzy matcher, sehingga frasa yang di-approve
    lewat continuous learning tetap tidak dikenali.

    `LexiconProvider` (`src/ai/nlu/lexicon_provider.py`) sudah
    menyediakan merge static ⊕ DB (TTL 300s, fallback ke static bila
    DB unreachable). Wiring ini mengaktifkannya sebagai default
    tanpa mengubah kontrak apa pun.

    Fail-safe: kegagalan import / DB → `FuzzyMatcher()` statis murni
    (perilaku identik dengan sebelum patch).
    """
    try:
        from src.ai.nlu.lexicon_provider import LexiconProvider
        provider = LexiconProvider()
        merged = provider.keywords()
        if merged:
            return FuzzyMatcher(keyword_map=merged)
    except Exception:  # noqa: BLE001
        pass
    return FuzzyMatcher()


def _resolve_threshold(
    explicit: float | None,
    settings_name: str,
    default: float,
) -> float:
    """Resolve threshold: explicit → settings → default (data-driven)."""
    if explicit is not None:
        try:
            return float(explicit)
        except (TypeError, ValueError):
            pass
    try:
        from src.config.settings import settings
        value = getattr(settings, settings_name, None)
        if value is not None:
            return float(value)
    except Exception:  # noqa: BLE001
        pass
    return float(default)


# ============================================================
# NLUPipeline
# ============================================================
class NLUPipeline:
    """Orkestrasi L1-L4. Stateless (aman multi-thread)."""
    def __init__(
        self,
        *,
        normalizer: Normalizer | None = None,
        fuzzy: FuzzyMatcher | None = None,
        slot_filler: SlotFiller | None = None,
        claude: ClaudeNLU | None = None,
        pattern_matcher: Callable[[str], tuple[str | None, float]] | None = None,
        sheet_provider: Callable[[], Iterable[str]] | None = None,
        product_provider: Callable[[], Iterable[str]] | None = None,
        enable_claude: bool = True,
        claude_primary: bool | None = None,
        claude_min_confidence: float = 0.45,
        slot_filler_ttl_seconds: int = _SLOT_FILLER_DEFAULT_TTL_SECONDS,
        fuzzy_accept_threshold: float | None = None,
        pattern_accept_threshold: float | None = None,
    ):
        self._normalizer = normalizer or Normalizer()
        self._fuzzy = fuzzy or _build_default_fuzzy_matcher()
        self._fuzzy_accept_threshold = _resolve_threshold(
            fuzzy_accept_threshold, "fuzzy_accept_threshold", 0.72,
        )
        self._pattern_accept_threshold = _resolve_threshold(
            pattern_accept_threshold, "pattern_accept_threshold", 0.75,
        )
        self._sheet_provider = sheet_provider
        self._product_provider = product_provider
        self._slot_filler = slot_filler
        self._claude = claude if claude is not None else (
            ClaudeNLU() if enable_claude else None
        )
        self._pattern_matcher = pattern_matcher
        self._claude_min_confidence = float(claude_min_confidence)

        self._claude_primary = (
            _resolve_claude_primary_default()
            if claude_primary is None
            else bool(claude_primary)
        )

        self._slot_filler_cache: SlotFiller | None = None
        try:
            self._slot_filler_ttl_seconds = int(slot_filler_ttl_seconds)
        except (TypeError, ValueError):
            self._slot_filler_ttl_seconds = _SLOT_FILLER_DEFAULT_TTL_SECONDS
        self._slot_filler_built_at: float = 0.0

    @property
    def claude_primary_enabled(self) -> bool:
        return (
            bool(self._claude_primary)
            and self._claude is not None
            and self._claude.available()
        )

    # ------------------------------------------------------------------
    # Public — sync
    # ------------------------------------------------------------------
    def resolve(
        self,
        text: str,
        *,
        context: dict[str, Any] | None = None,
        history: list[dict[str, str]] | None = None,
    ) -> NLUResult:
        started = time.perf_counter()
        normalized = self._normalizer.normalize(text)

        parts = split_multi_intent(normalized.greeting_stripped)
        if len(parts) > 1:
            sub_results = [
                self._resolve_single(
                    p,
                    context=context,
                    normalized_override=None,
                    history=history,
                )
                for p in parts
            ]
            primary = sub_results[0]
            primary.parts = sub_results
            primary.notes.append(f"multi_intent:{len(sub_results)}")
            self._record_metric(primary, started)
            return primary

        result = self._resolve_single(
            normalized.greeting_stripped,
            context=context,
            normalized_override=normalized,
            history=history,
        )
        self._record_metric(result, started)
        return result

    # ------------------------------------------------------------------
    # Public — async
    # ------------------------------------------------------------------
    async def resolve_async(
        self,
        text: str,
        *,
        context: dict[str, Any] | None = None,
        history: list[dict[str, str]] | None = None,
    ) -> NLUResult:
        started = time.perf_counter()
        normalized = self._normalizer.normalize(text)

        parts = split_multi_intent(normalized.greeting_stripped)
        if len(parts) > 1:
            sub_results = [
                await self._resolve_single_async(
                    p,
                    context=context,
                    normalized_override=None,
                    history=history,
                )
                for p in parts
            ]
            primary = sub_results[0]
            primary.parts = sub_results
            primary.notes.append(f"multi_intent:{len(sub_results)}")
            self._record_metric(primary, started)
            return primary

        result = await self._resolve_single_async(
            normalized.greeting_stripped,
            context=context,
            normalized_override=normalized,
            history=history,
        )
        self._record_metric(result, started)
        return result

    # ------------------------------------------------------------------
    # Single resolution — sync
    # ------------------------------------------------------------------
    # ------------------------------------------------------------------
    # [FIX-REQUEST01-B1/B2] _resolve_single — sync.
    #
    # Branch tambahan "claude_custom_intent": bila Claude mengenali intent
    # di luar whitelist (canonical is None) dengan confidence tinggi dan
    # tidak menyertakan assistant_reply, teruskan ke handler assistant
    # (B.2: "jangan drop intent Claude yang tidak whitelist").
    # ------------------------------------------------------------------
    def _resolve_single(
        self,
        text: str,
        *,
        context: dict[str, Any] | None,
        normalized_override: NormalizedText | None,
        history: list[dict[str, str]] | None = None,
    ) -> NLUResult:
        normalized = normalized_override or self._normalizer.normalize(text)

        if normalized.is_greeting_only:
            return NLUResult(
                layer="normalizer",
                intent="GREETING",
                entity=None,
                slots=NLUSlots(intent="GREETING", parameter_type="today"),
                confidence=1.0,
                normalized=normalized,
                raw_text=text,
            )

        if (
            self._claude_primary
            and self._claude is not None
            and self._claude.available()
        ):
            claude_result = self._claude.resolve(
                normalized.normalized,
                context=context or {},
                history=history or [],
            )
            if claude_result is not None:
                canonical = _canonical_intent(claude_result.intent)
                high_intent_conf = (
                    claude_result.confidence >= self._claude_min_confidence
                )
                assistant_conf = (
                    claude_result.confidence >= _assistant_min_confidence()
                )

                if high_intent_conf and canonical:
                    slots = self._slot_filler_for().fill(
                        normalized, context=context, intent_hint=canonical
                    )
                    if claude_result.sheet and not slots.sheet:
                        slots.sheet = claude_result.sheet
                    if claude_result.product and not slots.product:
                        slots.product = claude_result.product
                    if claude_result.vehicle and not slots.vehicle:
                        slots.vehicle = claude_result.vehicle
                    if claude_result.shift and not slots.shift:
                        slots.shift = claude_result.shift
                    if claude_result.date_preset and not slots.date_preset:
                        slots.date_preset = claude_result.date_preset
                        slots.parameter_type = claude_result.date_preset
                    return NLUResult(
                        layer="claude",
                        intent=canonical,
                        entity=_resolve_result_entity(
                            canonical, claude_result.entity,
                        ),
                        slots=slots,
                        confidence=claude_result.confidence,
                        normalized=normalized,
                        raw_text=text,
                        notes=[
                            "claude_primary",
                            "claude_cached" if claude_result.cached
                            else "claude_fresh",
                        ],
                        claude_reason=claude_result.reason,
                        assistant_reply=claude_result.assistant_reply,
                        suggested_action=claude_result.suggested_action,
                    )

                # [FIX-REQUEST01-B1/B2] Intent di luar whitelist, tanpa
                # assistant_reply → tetap teruskan ke handler assistant.
                if (
                    high_intent_conf
                    and canonical is None
                    and not claude_result.assistant_reply
                    and claude_result.intent
                    and str(claude_result.intent).upper()
                        not in {"NONE", "UNKNOWN", ""}
                ):
                    slots = self._slot_filler_for().fill(
                        normalized, context=context, intent_hint=None,
                    )
                    return NLUResult(
                        layer="claude_assistant",
                        intent=None,
                        entity=None,
                        slots=slots,
                        confidence=claude_result.confidence,
                        normalized=normalized,
                        raw_text=text,
                        notes=[
                            "claude_primary",
                            "claude_custom_intent",
                            "no_assistant_reply",
                        ],
                        claude_reason=claude_result.reason,
                        assistant_reply=None,
                    )

                if (
                    canonical is None
                    and claude_result.assistant_reply
                    and (high_intent_conf or assistant_conf)
                ):
                    slots = self._slot_filler_for().fill(
                        normalized, context=context, intent_hint=None,
                    )
                    return NLUResult(
                        layer="claude_assistant",
                        intent=None,
                        entity=None,
                        slots=slots,
                        confidence=claude_result.confidence,
                        normalized=normalized,
                        raw_text=text,
                        notes=[
                            "claude_primary",
                            "claude_assistant_reply",
                            "claude_assistant_high_conf"
                            if high_intent_conf
                            else "claude_assistant_low_conf",
                        ],
                        claude_reason=claude_result.reason,
                        assistant_reply=claude_result.assistant_reply,
                        suggested_action=claude_result.suggested_action,
                    )

        _compound = _match_compound_intent(normalized.normalized)
        if _compound:
            _compound_canonical = _canonical_intent(_compound)
            if _compound_canonical:
                slots = self._slot_filler_for().fill(
                    normalized, context=context, intent_hint=_compound_canonical
                )
                return NLUResult(
                    layer="pattern",
                    intent=_compound_canonical,
                    entity=_entity_for(_compound_canonical),
                    slots=slots,
                    confidence=0.92,
                    normalized=normalized,
                    raw_text=text,
                    notes=[
                        "fallback_compound_phrase",
                        f"phrase:{_compound}",
                    ],
                )

        if self._pattern_matcher is not None:
            try:
                intent, confidence = self._pattern_matcher(
                    normalized.normalized
                )
            except Exception as exc:
                logger.warning("pattern_matcher gagal: %s", exc)
                intent, confidence = None, 0.0
            if intent and confidence >= self._pattern_accept_threshold:
                slots = self._slot_filler_for().fill(
                    normalized, context=context, intent_hint=intent
                )
                return NLUResult(
                    layer="pattern",
                    intent=intent,
                    entity=_entity_for(intent),
                    slots=slots,
                    confidence=confidence,
                    normalized=normalized,
                    raw_text=text,
                    notes=["fallback_pattern"],
                )

        fuzzy_hit = self._fuzzy.best_intent(normalized.tokens)
        if fuzzy_hit is not None:
            raw_intent, score = fuzzy_hit
            canonical = _canonical_intent(raw_intent)
            if canonical and score >= self._fuzzy_accept_threshold:
                slots = self._slot_filler_for().fill(
                    normalized, context=context, intent_hint=canonical
                )
                return NLUResult(
                    layer="fuzzy",
                    intent=canonical,
                    entity=_entity_for(canonical),
                    slots=slots,
                    confidence=score,
                    normalized=normalized,
                    raw_text=text,
                    notes=["fallback_fuzzy"],
                )

        if context:
            ctx_intent = context.get("intent")
            if isinstance(ctx_intent, str) and ctx_intent:
                canonical = _canonical_intent(ctx_intent)
                if canonical:
                    slots = self._slot_filler_for().fill(
                        normalized, context=context, intent_hint=canonical
                    )
                    return NLUResult(
                        layer="slot_filler",
                        intent=canonical,
                        entity=_entity_for(canonical),
                        slots=slots,
                        confidence=0.65,
                        normalized=normalized,
                        raw_text=text,
                        notes=["fallback_context", "intent_from_context"],
                    )

        return NLUResult(
            layer="unknown",
            intent=None,
            entity=None,
            slots=NLUSlots(),
            confidence=0.0,
            normalized=normalized,
            raw_text=text,
        )

    # ------------------------------------------------------------------
    # [FIX-REQUEST01-B1/B2] _resolve_single_async — paritas dengan sync.
    # ------------------------------------------------------------------
    async def _resolve_single_async(
        self,
        text: str,
        *,
        context: dict[str, Any] | None,
        normalized_override: NormalizedText | None,
        history: list[dict[str, str]] | None = None,
    ) -> NLUResult:
        normalized = normalized_override or self._normalizer.normalize(text)

        if normalized.is_greeting_only:
            return NLUResult(
                layer="normalizer",
                intent="GREETING",
                entity=None,
                slots=NLUSlots(intent="GREETING", parameter_type="today"),
                confidence=1.0,
                normalized=normalized,
                raw_text=text,
            )

        if (
            self._claude_primary
            and self._claude is not None
            and self._claude.available()
        ):
            claude_result = await self._claude.resolve_async(
                normalized.normalized,
                context=context or {},
                history=history or [],
            )
            if claude_result is not None:
                canonical = _canonical_intent(claude_result.intent)
                high_intent_conf = (
                    claude_result.confidence >= self._claude_min_confidence
                )
                assistant_conf = (
                    claude_result.confidence >= _assistant_min_confidence()
                )

                if high_intent_conf and canonical:
                    slots = self._slot_filler_for().fill(
                        normalized, context=context, intent_hint=canonical
                    )
                    if claude_result.sheet and not slots.sheet:
                        slots.sheet = claude_result.sheet
                    if claude_result.product and not slots.product:
                        slots.product = claude_result.product
                    if claude_result.vehicle and not slots.vehicle:
                        slots.vehicle = claude_result.vehicle
                    if claude_result.shift and not slots.shift:
                        slots.shift = claude_result.shift
                    if claude_result.date_preset and not slots.date_preset:
                        slots.date_preset = claude_result.date_preset
                        slots.parameter_type = claude_result.date_preset
                    return NLUResult(
                        layer="claude",
                        intent=canonical,
                        entity=_resolve_result_entity(
                            canonical, claude_result.entity,
                        ),
                        slots=slots,
                        confidence=claude_result.confidence,
                        normalized=normalized,
                        raw_text=text,
                        notes=[
                            "claude_primary",
                            "claude_cached" if claude_result.cached
                            else "claude_fresh",
                        ],
                        claude_reason=claude_result.reason,
                        assistant_reply=claude_result.assistant_reply,
                        suggested_action=claude_result.suggested_action,
                    )

                if (
                    high_intent_conf
                    and canonical is None
                    and not claude_result.assistant_reply
                    and claude_result.intent
                    and str(claude_result.intent).upper()
                        not in {"NONE", "UNKNOWN", ""}
                ):
                    slots = self._slot_filler_for().fill(
                        normalized, context=context, intent_hint=None,
                    )
                    return NLUResult(
                        layer="claude_assistant",
                        intent=None,
                        entity=None,
                        slots=slots,
                        confidence=claude_result.confidence,
                        normalized=normalized,
                        raw_text=text,
                        notes=[
                            "claude_primary",
                            "claude_custom_intent",
                            "no_assistant_reply",
                        ],
                        claude_reason=claude_result.reason,
                        assistant_reply=None,
                    )

                if (
                    canonical is None
                    and claude_result.assistant_reply
                    and (high_intent_conf or assistant_conf)
                ):
                    slots = self._slot_filler_for().fill(
                        normalized, context=context, intent_hint=None,
                    )
                    return NLUResult(
                        layer="claude_assistant",
                        intent=None,
                        entity=None,
                        slots=slots,
                        confidence=claude_result.confidence,
                        normalized=normalized,
                        raw_text=text,
                        notes=[
                            "claude_primary",
                            "claude_assistant_reply",
                            "claude_assistant_high_conf"
                            if high_intent_conf
                            else "claude_assistant_low_conf",
                        ],
                        claude_reason=claude_result.reason,
                        assistant_reply=claude_result.assistant_reply,
                        suggested_action=claude_result.suggested_action,
                    )

        _compound = _match_compound_intent(normalized.normalized)
        if _compound:
            _compound_canonical = _canonical_intent(_compound)
            if _compound_canonical:
                slots = self._slot_filler_for().fill(
                    normalized, context=context, intent_hint=_compound_canonical
                )
                return NLUResult(
                    layer="pattern",
                    intent=_compound_canonical,
                    entity=_entity_for(_compound_canonical),
                    slots=slots,
                    confidence=0.92,
                    normalized=normalized,
                    raw_text=text,
                    notes=[
                        "fallback_compound_phrase",
                        f"phrase:{_compound}",
                    ],
                )

        if self._pattern_matcher is not None:
            try:
                intent, confidence = self._pattern_matcher(
                    normalized.normalized
                )
            except Exception as exc:
                logger.warning("pattern_matcher gagal: %s", exc)
                intent, confidence = None, 0.0
            if intent and confidence >= self._pattern_accept_threshold:
                slots = self._slot_filler_for().fill(
                    normalized, context=context, intent_hint=intent
                )
                return NLUResult(
                    layer="pattern",
                    intent=intent,
                    entity=_entity_for(intent),
                    slots=slots,
                    confidence=confidence,
                    normalized=normalized,
                    raw_text=text,
                    notes=["fallback_pattern"],
                )

        fuzzy_hit = self._fuzzy.best_intent(normalized.tokens)
        if fuzzy_hit is not None:
            raw_intent, score = fuzzy_hit
            canonical = _canonical_intent(raw_intent)
            if canonical and score >= self._fuzzy_accept_threshold:
                slots = self._slot_filler_for().fill(
                    normalized, context=context, intent_hint=canonical
                )
                return NLUResult(
                    layer="fuzzy",
                    intent=canonical,
                    entity=_entity_for(canonical),
                    slots=slots,
                    confidence=score,
                    normalized=normalized,
                    raw_text=text,
                    notes=["fallback_fuzzy"],
                )

        if context:
            ctx_intent = context.get("intent")
            if isinstance(ctx_intent, str) and ctx_intent:
                canonical = _canonical_intent(ctx_intent)
                if canonical:
                    slots = self._slot_filler_for().fill(
                        normalized, context=context, intent_hint=canonical
                    )
                    return NLUResult(
                        layer="slot_filler",
                        intent=canonical,
                        entity=_entity_for(canonical),
                        slots=slots,
                        confidence=0.65,
                        normalized=normalized,
                        raw_text=text,
                        notes=["fallback_context", "intent_from_context"],
                    )

        return NLUResult(
            layer="unknown",
            intent=None,
            entity=None,
            slots=NLUSlots(),
            confidence=0.0,
            normalized=normalized,
            raw_text=text,
        )

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------
    def _slot_filler_for(self) -> SlotFiller:
        if self._slot_filler is not None:
            return self._slot_filler

        if self._slot_filler_cache is not None:
            if self._slot_filler_ttl_seconds <= 0:
                return self._slot_filler_cache
            age = time.monotonic() - self._slot_filler_built_at
            if age < self._slot_filler_ttl_seconds:
                return self._slot_filler_cache

        sheets = self._safe_provider(self._sheet_provider)
        products = self._safe_provider(self._product_provider)
        if self._claude is not None:
            try:
                self._claude.update_catalog(
                    known_sheets=sheets,
                    known_products=products,
                )
            except Exception as exc:
                logger.warning("update_catalog ClaudeNLU gagal: %s", exc)
        self._slot_filler_cache = SlotFiller(
            normalizer=self._normalizer,
            known_sheets=sheets,
            known_products=products,
        )
        self._slot_filler_built_at = time.monotonic()
        return self._slot_filler_cache

    def refresh_catalog(self) -> None:
        self._slot_filler_cache = None
        self._slot_filler_built_at = 0.0
        try:
            self._slot_filler_for()
        except Exception as exc:
            logger.warning("refresh_catalog gagal membangun SlotFiller: %s", exc)

    @staticmethod
    def _safe_provider(
        provider: Callable[[], Iterable[str]] | None,
    ) -> list[str]:
        if provider is None:
            return []
        try:
            return [str(x) for x in provider() if str(x).strip()]
        except Exception as exc:
            logger.warning("provider NLU gagal: %s", exc)
            return []

    @staticmethod
    def _record_metric(result: NLUResult, started: float) -> None:
        latency_ms = (time.perf_counter() - started) * 1000.0
        nlu_metrics.record_resolution(
            layer=result.layer,
            intent=result.intent,
            confidence=result.confidence,
            latency_ms=latency_ms,
            raw_text=result.raw_text,
        )


# ============================================================
# Entity resolver untuk CRUD intent
# ============================================================
_CRUD_CANONICAL_INTENTS: frozenset[str] = frozenset({
    "read", "create", "update", "delete",
})


def _resolve_result_entity(
    canonical: str | None,
    claude_entity: str | None,
) -> str | None:
    if canonical in _CRUD_CANONICAL_INTENTS and claude_entity:
        return claude_entity
    return _entity_for(canonical)


# ============================================================================
# [FIX-BOUNDARY-CONSUME] Canonical intent mapping.
#
# [FIX-NONE-INTENT-LEAK] Entri `_lower == "unknown"` di-SKIP dari
# pembangunan map. Tanpa skip ini:
#     ALLOWED_INTENTS["unknown"] == None
#     _command = None or "unknown" == "unknown"
#     _INTENT_CANONICAL["NONE"] = "unknown"
#     _INTENT_CANONICAL["unknown"] = "unknown"
# Akibatnya `_canonical_intent("NONE")` mengembalikan "unknown" (truthy)
# dan pipeline salah menganggapnya sebagai intent ERP valid — jalur
# `claude_assistant` tidak pernah tercapai.
# ============================================================================
_INTENT_CANONICAL: dict[str, str] = dict()
for _upper, _lower in CLAUDE_INTENT_TO_CANONICAL.items():
    if _lower == "unknown":
        # Intent "no-op" — TIDAK dipetakan ke string apa pun.
        continue
    _command = ALLOWED_INTENTS.get(_lower) or _lower
    _INTENT_CANONICAL[_upper] = _command
    _INTENT_CANONICAL[_lower] = _command

# Override route-internal (dibedakan dari boundary value).
_INTENT_CANONICAL.update({
    "KELOLA_DATA": "kelola",
    "kelola_data": "kelola",
    "HAPUS_DATA":  "hapus",
    "hapus_data":  "hapus",
    "REPORT_MENU": "laporan",
    "menu":        "laporan",
})

# Bersihkan variabel loop dari namespace modul.
try:
    del _upper, _lower, _command
except NameError:
    pass


# ============================================================================
# Canonical-lower set: seluruh command string dari boundary + singkatan
# pipeline + override route-internal + informational passthrough.
# ============================================================================
_CANONICAL_LOWER: frozenset[str] = (
    frozenset({cmd for cmd in ALLOWED_INTENTS.values() if cmd})
    | frozenset({
        "penjualan", "pengiriman", "produksi", "piutang", "riject", "reject",
        "cctv", "komisi", "pembayaran", "audit",
        "kelola", "hapus", "laporan",
        "help", "greeting",
    })
)


# ============================================================================
# Synonym map: frasa bebas → command string.
# ============================================================================
_INTENT_SYNONYM_MAP: dict[str, str] = {
    "penjualan": "laporan penjualan",
    "sales": "laporan penjualan",
    "transaksi": "laporan penjualan",
    "pengiriman": "laporan pengiriman",
    "delivery": "laporan pengiriman",
    "produksi": "laporan produksi",
    "production": "laporan produksi",
    "piutang": "laporan piutang",
    "receivable": "laporan piutang",
    "riject": "laporan riject",
    "reject": "laporan riject",
    "retur": "laporan riject",
    "cctv": "laporan cctv",
    "komisi": "laporan komisi",
    "commission": "laporan komisi",
    "pembayaran": "laporan pembayaran",
    "payment": "laporan pembayaran",
    "invoice": "invoice jatuh tempo",
    "faktur": "invoice jatuh tempo",
    "tempo": "invoice jatuh tempo",
    "jatuh tempo": "invoice jatuh tempo",
    "unpaid": "list belum pembayaran",
    "belum bayar": "list belum pembayaran",
    "belum lunas": "list belum pembayaran",
    "penerimaan": "laporan piutang",
    "pendapatan": "laporan piutang",
    "terima": "laporan piutang",
    "diterima": "laporan piutang",
    "daya terima": "laporan piutang",
    "pembuatan invoice": "input invoice",
    "penerbitan invoice": "input invoice",
    "terbitkan invoice": "input invoice",
    "buat invoice": "input invoice",
    "pencairan komisi": "input komisi",
    "cairkan komisi": "input komisi",
    "audit": "laporan audit",
    "audit log": "laporan audit",
    "log audit": "laporan audit",
    "kelola": "kelola",
    "kelola data": "kelola",
    "hapus": "hapus",
    "hapus data": "hapus",
}


# ============================================================================
# Entity mapping: command string → entity canonical.
# ============================================================================
_INTENT_ENTITY: dict[str, str] = {
    "laporan penjualan": "penjualan",
    "laporan pengiriman": "pengiriman",
    "laporan produksi": "produksi",
    "laporan piutang": "piutang",
    "laporan riject": "riject",
    "laporan cctv": "cctv",
    "laporan komisi": "komisi",
    "laporan pembayaran": "pembayaran",
    "laporan audit": "audit_log",
    "invoice jatuh tempo": "invoice",
    "list belum pembayaran": "piutang",
    "input produksi": "produksi",
    "input pengiriman": "pengiriman",
    "input penjualan": "penjualan",
    "input cctv": "cctv",
    "input riject": "riject",
    "input invoice": "invoice",
    "input pembayaran": "pembayaran",
    "input komisi": "komisi",
    "read": None,
    "create": None,
    "update": None,
    "delete": None,
    "kelola": None,
    "hapus": None,
    "help": None,
    "laporan": None,
    "greeting": None,
}


# Sentinel: string yang TIDAK boleh dianggap sebagai intent valid.
# [FIX-NONE-INTENT-LEAK] Guard defensif di `_canonical_intent`.
_INVALID_INTENT_TOKENS: frozenset[str] = frozenset({
    "unknown", "none", "",
})


def _canonical_intent(intent: str | None) -> str | None:
    """..."""
    if not intent:
        return None
    raw = str(intent).strip()
    if not raw:
        return None

    # [FIX-INTENT-SYNONYM] DB synonym-first (before static map).
    # Bila ada baris di `security.intent_synonym` untuk phrase ini,
    # gunakan hasil DB. Tambah sinonim baru cukup INSERT → reload.
    try:
        from src.services.synonym_registry import get_registry as _get_syn
        _db_intent = _get_syn().resolve_intent(raw)
    except Exception:  # noqa: BLE001
        _db_intent = None
    if _db_intent:
        return _db_intent

    # Normalisasi lookup berantai (fallback static — TIDAK diubah).
    if raw in _INTENT_CANONICAL:
        result = _INTENT_CANONICAL[raw]
    elif raw.lower() in _CANONICAL_LOWER:
        result = raw.lower()
    elif raw.upper() in _INTENT_CANONICAL:
        result = _INTENT_CANONICAL[raw.upper()]
    elif raw.lower() in _INTENT_SYNONYM_MAP:
        result = _INTENT_SYNONYM_MAP[raw.lower()]
    else:
        return None

    # Guard defensif — jangan pernah meneruskan nilai "unknown"/"none"
    # sebagai intent (mencegah bug pre-existing terulang).
    if result is None:
        return None
    if str(result).strip().lower() in _INVALID_INTENT_TOKENS:
        return None
    return result


def _entity_for(intent: str | None) -> str | None:
    if not intent:
        return None
    low = str(intent).strip().lower()
    if not low:
        return None
    if low in _INTENT_ENTITY:
        return _INTENT_ENTITY[low]
    if "penjualan" in low or "sales" in low:
        return "penjualan"
    if "pengiriman" in low or "delivery" in low:
        return "pengiriman"
    if "produksi" in low or "production" in low:
        return "produksi"
    if "piutang" in low or "receivable" in low or "unpaid" in low:
        return "piutang"
    if "invoice" in low or "faktur" in low or "tempo" in low:
        return "invoice"
    if "riject" in low or "reject" in low or "retur" in low:
        return "riject"
    if "cctv" in low:
        return "cctv"
    if "komisi" in low or "commission" in low:
        return "komisi"
    if "pembayaran" in low or "payment" in low:
        return "pembayaran"
    if "audit" in low:
        return "audit_log"
    return None


__all__ = ["NLUPipeline", "NLUResult"]
"""Replace broken _resolve_single/_resolve_single_async in pipeline.py.

Strategi:
  1. Backup file .py ke .py.bak
  2. Cari marker:
       START = "    def _resolve_single(\n"
       END   = "    # ------\n    # Helpers\n    # ------\n"
  3. Replace [START .. END) dengan NEW_SECTION (sync + async yang valid)
  4. Validate via compile() SEBELUM dan SESUDAH — tidak menulis bila gagal

Idempotent: bila file sudah valid + marker 'claude_custom_intent' ada,
             script men-skip.

Jalankan: python -m scripts.fix_pipeline_request01
"""
from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TARGET = ROOT / "src" / "ai" / "nlu" / "pipeline.py"
CLAUDE_NLU = ROOT / "src" / "ai" / "nlu" / "claude_nlu.py"

_SYNC_START = "    def _resolve_single(\n"
_HELPERS_MARKER = (
    "    # ------------------------------------------------------------------\n"
    "    # Helpers\n"
    "    # ------------------------------------------------------------------\n"
)

NEW_SECTION = '''    # ------------------------------------------------------------------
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

'''


def _validate(src: str, path: Path) -> tuple[bool, str]:
    try:
        compile(src, str(path), "exec")
        return True, ""
    except SyntaxError as e:
        return False, f"SyntaxError: {e.msg} @ line {e.lineno}"


def _patch_pipeline() -> int:
    src = TARGET.read_text(encoding="utf-8")
    ok, err = _validate(src, TARGET)
    already_marked = "claude_custom_intent" in src
    if ok and already_marked:
        print(f"[OK  ] {TARGET.name}: sudah valid + sudah dipatch")
        return 0

    if not ok:
        print(f"[DIAG] {TARGET.name}: {err}")

    start = src.find(_SYNC_START)
    if start < 0:
        print(f"[FAIL] Marker {_SYNC_START!r} tidak ditemukan di {TARGET}")
        return 2
    end = src.find(_HELPERS_MARKER, start)
    if end < 0:
        print("[FAIL] Marker Helpers tidak ditemukan setelah _resolve_single")
        return 2

    new_src = src[:start] + NEW_SECTION.rstrip() + "\n\n" + src[end:]
    ok2, err2 = _validate(new_src, TARGET)
    if not ok2:
        print(f"[FAIL] Hasil replacement masih invalid: {err2}")
        return 3

    backup = TARGET.with_suffix(".py.bak")
    shutil.copy2(TARGET, backup)
    print(f"[BACKUP] {backup}")

    TARGET.write_text(new_src, encoding="utf-8")
    print(f"[FIXED]  {TARGET}")

    # B.2: pastikan default claude_min_confidence 0.45
    if "claude_min_confidence: float = 0.70," in new_src:
        new_src = new_src.replace(
            "claude_min_confidence: float = 0.70,",
            "claude_min_confidence: float = 0.45,"
            "  # [FIX-REQUEST01-B2]",
            1,
        )
        TARGET.write_text(new_src, encoding="utf-8")
        print("[PATCH]  claude_min_confidence 0.70 → 0.45")
    elif "claude_min_confidence: float = 0.45" in new_src:
        print("[OK  ]  claude_min_confidence sudah 0.45")
    else:
        print("[WARN]  claude_min_confidence default tidak terdeteksi — cek manual")

    return 0


def _patch_claude_nlu() -> int:
    if not CLAUDE_NLU.exists():
        print(f"[SKIP]  {CLAUDE_NLU} tidak ada")
        return 0
    src = CLAUDE_NLU.read_text(encoding="utf-8")
    if "_MIN_CONFIDENCE = 0.45" in src:
        print("[OK  ]  claude_nlu._MIN_CONFIDENCE sudah 0.45")
        return 0
    if "_MIN_CONFIDENCE = 0.50" in src:
        new = src.replace("_MIN_CONFIDENCE = 0.50", "_MIN_CONFIDENCE = 0.45", 1)
        ok, err = _validate(new, CLAUDE_NLU)
        if not ok:
            print(f"[FAIL]  claude_nlu replacement invalid: {err}")
            return 3
        shutil.copy2(CLAUDE_NLU, CLAUDE_NLU.with_suffix(".py.bak"))
        CLAUDE_NLU.write_text(new, encoding="utf-8")
        print("[PATCH]  claude_nlu._MIN_CONFIDENCE 0.50 → 0.45")
        return 0
    print("[WARN]  claude_nlu._MIN_CONFIDENCE tidak terdeteksi — cek manual")
    return 0


def main() -> int:
    rc = _patch_pipeline()
    if rc != 0:
        return rc
    rc = _patch_claude_nlu()
    if rc != 0:
        return rc

    print("\n[VERIFY] import src.ai.nlu.pipeline ...")
    r = subprocess.run(
        [sys.executable, "-c",
         "from src.ai.nlu import pipeline; "
         "print('IMPORT OK:', pipeline._canonical_intent('CUSTOM'))"],
        capture_output=True, text=True, cwd=str(ROOT),
    )
    if r.returncode == 0:
        print(r.stdout.strip())
        return 0
    print(r.stderr.strip()[-800:])
    return 4


if __name__ == "__main__":
    sys.exit(main())
# /home/nitesane98/Documents/Sistadim-ERP/src/ai/nlu/metrics.py
"""Metrik NLU — L4 = Claude.

Field dan method publik:
  - record_claude_call(latency_ms, cache_hit)
  - Layer "claude" (bagian dari _LAYERS)
  - Snapshot key "claude"
"""
from __future__ import annotations

import threading
import time
from collections import Counter, deque
from dataclasses import dataclass, field
from typing import Any


_LAYERS: tuple[str, ...] = (
    "normalizer", "fuzzy", "pattern", "slot_filler", "claude", "clarify", "unknown",
)


@dataclass
class _State:
    counters: Counter = field(default_factory=Counter)
    unknown_phrases: Counter = field(default_factory=Counter)
    intent_counter: Counter = field(default_factory=Counter)
    confidence: deque = field(default_factory=lambda: deque(maxlen=512))
    latencies: dict[str, deque] = field(default_factory=dict)
    claude_latencies: deque = field(default_factory=lambda: deque(maxlen=512))
    claude_cache_hits: int = 0
    claude_cache_misses: int = 0
    discard_reasons: Counter = field(default_factory=Counter)
    pattern_hits: Counter = field(default_factory=Counter)


class NLUMetrics:
    """Singleton collector (thread-safe)."""

    _lock = threading.Lock()
    _state = _State()

    @classmethod
    def record_resolution(
        cls,
        *,
        layer: str,
        intent: str | None,
        confidence: float,
        latency_ms: float,
        raw_text: str = "",
    ) -> None:
        layer = str(layer or "unknown").lower()
        if layer not in _LAYERS:
            layer = "unknown"
        with cls._lock:
            cls._state.counters[f"resolved_by_{layer}"] += 1
            cls._state.counters["total"] += 1
            if layer == "unknown":
                phrase = " ".join(str(raw_text or "").split())[:160]
                if phrase:
                    cls._state.unknown_phrases[phrase] += 1
            if intent:
                cls._state.intent_counter[intent] += 1
            try:
                cls._state.confidence.append(float(confidence))
            except (TypeError, ValueError):
                pass
            bucket = cls._state.latencies.setdefault(layer, deque(maxlen=256))
            bucket.append(float(latency_ms))

    @classmethod
    def record_claude_call(cls, latency_ms: float | None, cache_hit: bool) -> None:
        with cls._lock:
            if latency_ms is not None:
                cls._state.claude_latencies.append(float(latency_ms))
            if cache_hit:
                cls._state.claude_cache_hits += 1
            else:
                cls._state.claude_cache_misses += 1

    @classmethod
    def snapshot(cls) -> dict[str, Any]:
        with cls._lock:
            counters = dict(cls._state.counters)
            unknown = cls._state.unknown_phrases.most_common(20)
            intents = cls._state.intent_counter.most_common(20)
            conf = list(cls._state.confidence)
            claude_lat = list(cls._state.claude_latencies)
            hits = cls._state.claude_cache_hits
            misses = cls._state.claude_cache_misses
            per_layer = {
                layer: _latency_summary(list(cls._state.latencies.get(layer, [])))
                for layer in _LAYERS
            }
            discard_top = cls._state.discard_reasons.most_common(20)
            pattern_top = cls._state.pattern_hits.most_common(20)
        total = counters.get("total", 0)
        unknown_count = counters.get("resolved_by_unknown", 0)
        return {
            "total": total,
            "resolved": total - unknown_count,
            "unknown": unknown_count,
            "resolution_rate": round((total - unknown_count) / total, 4) if total else 0.0,
            "by_layer": {layer: counters.get(f"resolved_by_{layer}", 0) for layer in _LAYERS},
            "unknown_top_phrases": [
                {"phrase": phrase, "count": n} for phrase, n in unknown
            ],
            "intent_top": [
                {"intent": intent, "count": n} for intent, n in intents
            ],
            "confidence": _distribution(conf),
            "claude": {
                "calls": hits + misses,
                "cache_hits": hits,
                "cache_misses": misses,
                "cache_hit_ratio": round(hits / (hits + misses), 4) if (hits + misses) else 0.0,
                "latency_ms": _latency_summary(claude_lat),
            },
            "latency_ms_per_layer": per_layer,
            "discard_top_reasons": [
                {"reason": r, "count": n} for r, n in discard_top
            ],
            "pattern_hits_top": [
                {"source": s, "count": n} for s, n in pattern_top
            ],
            "generated_at": time.time(),
        }

    @classmethod
    def record_discard(cls, *, reason: str, source: str = "unknown") -> None:
        with cls._lock:
            cls._state.counters[f"discarded_{source}"] += 1
            key = " ".join(str(reason or "").split())[:120]
            if key:
                cls._state.discard_reasons[key] += 1

    @classmethod
    def record_pattern_hit(cls, *, intent: str, source: str) -> None:
        with cls._lock:
            cls._state.counters[f"pattern_hit_{source}"] += 1
            src = str(source or "unknown")[:60]
            cls._state.pattern_hits[src] += 1

    @classmethod
    def reset(cls) -> None:
        with cls._lock:
            cls._state = _State()


def _latency_summary(values: list[float]) -> dict[str, float]:
    if not values:
        return {"count": 0, "min": 0.0, "p50": 0.0, "p95": 0.0, "max": 0.0}
    ordered = sorted(values)
    n = len(ordered)
    return {
        "count": n,
        "min": round(ordered[0], 2),
        "p50": round(ordered[min(n - 1, int(n * 0.5))], 2),
        "p95": round(ordered[min(n - 1, int(n * 0.95))], 2),
        "max": round(ordered[-1], 2),
    }


def _distribution(values: list[float]) -> dict[str, float]:
    if not values:
        return {"count": 0, "avg": 0.0, "min": 0.0, "max": 0.0}
    return {
        "count": len(values),
        "avg": round(sum(values) / len(values), 4),
        "min": round(min(values), 4),
        "max": round(max(values), 4),
    }


nlu_metrics = NLUMetrics

__all__ = ["NLUMetrics", "nlu_metrics"]
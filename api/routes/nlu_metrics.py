# /home/nitesane98/Documents/Sistadim-ERP/api/routes/nlu_metrics.py
"""Endpoint observability NLU SISTADIM.

Additive: tidak mengubah route/modul lain. Aman dimount tanpa mempengaruhi
sistem existing.

Endpoints:
    GET  /nlu/metrics  → snapshot metrics NLU (agregat, top-20 frase unknown)
    GET  /nlu/health   → status pipeline NLU
    POST /nlu/reset    → reset metrics NLU (permission: audit_log.create)

Keamanan:
    - Middleware global AuthenticationSecurityMiddleware sudah menuntut
      session/JWT valid untuk semua path di sini (kecuali `/health`,
      `/auth/login|signup|registration-options`, `/whatsapp/webhook`,
      `/dashboard/*`).
    - Untuk /nlu/reset ditambah dependency require_permission("audit_log.create")
      agar hanya role dengan kewenangan audit yang dapat mereset metrics.

Constraint:
    - Tidak mengeksekusi transaksi.
    - Tidak menyentuh Google Sheets / Apps Script.
    - Hanya membaca metrics in-memory dan (opsional) config.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException

from src.ai.nlu.metrics import nlu_metrics
from src.auth.dependencies import require_permission
from src.auth.session import Session
from src.config.settings import settings


router = APIRouter(prefix="/nlu", tags=["NLU"])


# ============================================================
# GET /nlu/metrics
# ============================================================

@router.get("/metrics")
def get_nlu_metrics() -> dict:
    """Snapshot metrics NLU.

    Bentuk respons mengikuti kontrak kanonik:
        {"ok": true, "message": "ok", "data": {...}}

    Data berisi:
      - total, resolved, unknown, resolution_rate
      - by_layer: {normalizer, fuzzy, pattern, slot_filler, claude, clarify, unknown}
      - unknown_top_phrases: [{"phrase": ..., "count": ...}, ...]
      - intent_top: [{"intent": ..., "count": ...}, ...]
      - confidence: {count, avg, min, max}
      - claude: {calls, cache_hits, cache_misses, cache_hit_ratio, latency_ms}
      - latency_ms_per_layer: {layer: {count, min, p50, p95, max}}
      - generated_at: unix epoch (float)
    """
    try:
        snapshot = nlu_metrics.snapshot()
    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail=f"Gagal membaca metrics NLU: {exc}",
        ) from exc
    return {"ok": True, "message": "ok", "data": snapshot}


# ============================================================
# GET /nlu/health
# ============================================================

@router.get("/health")
def nlu_health() -> dict:
    """Status ringkas pipeline NLU (tidak memanggil Claude API)."""
    claude_configured = bool(
        str(getattr(settings, "claude_api_key", "") or "").strip()
    )
    openclaw_primary_nlu = bool(
        getattr(settings, "openclaw_primary_nlu_enabled", False)
    )
    structured_actions_enabled = bool(
        getattr(settings, "openclaw_structured_actions_enabled", True)
    )

    try:
        snap = nlu_metrics.snapshot()
        total = int(snap.get("total") or 0)
        unknown = int(snap.get("unknown") or 0)
        resolution_rate = float(snap.get("resolution_rate") or 0.0)
    except Exception:
        total = 0
        unknown = 0
        resolution_rate = 0.0

    return {
        "ok": True,
        "message": "ok",
        "data": {
            "pipeline": "L1-L4",
            "l4_provider": "claude",
            "claude_configured": claude_configured,
            "openclaw_structured_actions_enabled": structured_actions_enabled,
            "openclaw_primary_nlu_enabled": openclaw_primary_nlu,
            "totals": {
                "total": total,
                "unknown": unknown,
                "resolution_rate": round(resolution_rate, 4),
            },
        },
    }


# ============================================================
# POST /nlu/reset
# ============================================================

@router.post("/reset")
def reset_nlu_metrics(
    session: Session = Depends(require_permission("audit_log.create")),
) -> dict:
    """Reset metrics NLU.

    Dilindungi permission `audit_log.create` — hanya role dengan
    kewenangan audit yang boleh mereset counter observability.

    Identitas aktor selalu diambil dari session tervalidasi
    (X-User-ID tidak dipercaya sebagai credential).
    """
    try:
        nlu_metrics.reset()
    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail=f"Gagal mereset metrics NLU: {exc}",
        ) from exc
    return {
        "ok": True,
        "message": "Metrics NLU direset.",
        "data": {
            "actor_user_id": session.user_id,
            "actor_username": session.username,
        },
    }


__all__ = ["router"]
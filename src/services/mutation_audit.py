# /home/nitesane98/Documents/Sistadim-ERP/src/services/mutation_audit.py
from __future__ import annotations

from typing import Any, Callable
from uuid import uuid4

from src.services.audit_service import AuditService


class MutationAuditError(RuntimeError):
    pass


def run_mutation_with_audit(
    mutation: Callable[[], Any],
    *,
    user_id: str,
    entity_type: str,
    entity_id: str,
    action: str,
    before_data: dict[str, Any] | None = None,
    reason: str | None = None,
    request_id: str | None = None,
) -> Any:
    """Jalankan mutation lalu audit secara sinkron dan fail-closed.

    Google Sheets tidak menyediakan transaksi lintas worksheet dari Python.
    Karena itu helper ini menjamin audit wajib dieksekusi dalam call mutation
    yang sama dan request dianggap gagal bila audit gagal. Rollback lintas-sheet
    tetap memerlukan atomic operation di Apps Script.
    """
    result = mutation()
    after = result if isinstance(result, dict) else {"result": result}
    rid = request_id or f"REQ-{uuid4().hex}"
    try:
        AuditService().record(
            request_id=rid,
            user_id=user_id,
            entity_type=entity_type,
            entity_id=entity_id,
            action=action,
            before_data=before_data or {},
            after_data=after,
            reason=reason,
        )
    except Exception as exc:
        raise MutationAuditError(
            "Mutasi berhasil tetapi audit_log gagal dicatat; transaksi harus "
            "ditandai untuk recovery sebelum dianggap selesai."
        ) from exc
    return result

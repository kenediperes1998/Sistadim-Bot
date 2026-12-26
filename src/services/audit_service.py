# /home/nitesane98/Documents/Sistadim-ERP/src/services/audit_service.py
from __future__ import annotations
import json
from datetime import datetime, timezone
from uuid import uuid4
from src.repositories.factory import repo


class AuditService:
    """Service pencatatan audit trail.

    [FIX C-02] before_data/after_data diserialisasi ke JSON string
    sebelum ditulis ke kolom TEXT (security.audit_log). Sebelumnya
    dict dikirim langsung sehingga PostgreSQL gagal menyimpan.
    """

    def __init__(self):
        self.repository = repo("audit")

    @staticmethod
    def _to_json_text(value) -> str:
        """Serialisasi nilai apa pun menjadi JSON text kanonik."""
        if value is None:
            return ""
        if isinstance(value, str):
            return value
        try:
            return json.dumps(value, ensure_ascii=False, default=str)
        except (TypeError, ValueError):
            return str(value)

    def record(self, *, request_id, user_id, entity_type, entity_id,
               action, before_data=None, after_data=None, reason=None):
        payload = {
            "audit_id": f"AUD-{uuid4().hex}",
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "request_id": request_id,
            "user_id": user_id,
            "entity_type": entity_type,
            "entity_id": entity_id,
            "action": action,
            # [FIX C-02] Kolom TEXT → JSON string.
            "before_data": self._to_json_text(before_data if before_data is not None else {}),
            "after_data": self._to_json_text(after_data if after_data is not None else {}),
            "reason": reason or "",
        }
        return self.repository.create(payload)

    def list(self, limit: int = 100):
        rows = self.repository.all() or []
        if limit and limit > 0:
            return rows[-int(limit):]
        return rows

    def get(self, audit_id: str):
        return self.repository.get(audit_id)

    def by_user(self, user_id: str, limit: int = 50):
        rows = self.repository.find({"user_id": user_id}) or []
        if limit and limit > 0:
            return rows[-int(limit):]
        return rows
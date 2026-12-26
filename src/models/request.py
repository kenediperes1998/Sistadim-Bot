# /home/nitesane98/Documents/Sistadim-ERP/src/models/request.py
"""[FIX-AUDIT-11] Model domain Request.

[FIX-DC-05] Kelas `AuditLog` duplikat dihapus dari file ini. Definisi
canonical ada di `src/models/audit_log.py`. Import dari sana:

    from src.models.audit_log import AuditLog
"""
from __future__ import annotations
from dataclasses import dataclass


@dataclass
class Request:
    """Domain model untuk dB_request."""
    request_id: str
    timestamp: str
    user_id: str
    nomor_whatsapp: str
    request_type: str
    module: str
    action: str
    payload: str
    status: str
    response_id: str
    error_message: str
    created_at: str
    updated_at: str


__all__ = ["Request"]
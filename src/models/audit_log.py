# /home/nitesane98/Documents/Sistadim-ERP/src/models/audit_log.py

from __future__ import annotations
from dataclasses import dataclass


@dataclass
class AuditLog:
    """Domain model untuk dB_audit_log."""

    audit_id: str
    timestamp: str
    request_id: str
    user_id: str
    entity_type: str
    entity_id: str
    action: str
    before_data: str
    after_data: str
    reason: str
    ip_address: str
    user_agent: str
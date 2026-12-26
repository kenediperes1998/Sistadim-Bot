# /home/nitesane98/Documents/Sistadim-ERP/src/audit/audit_event.py
from __future__ import annotations
from dataclasses import dataclass, asdict
from datetime import datetime, timezone
from typing import Any
@dataclass
class AuditEvent:
    event_type: str
    actor_id: str = ""
    action: str = ""
    resource: str = ""
    status: str = "SUCCESS"
    metadata: dict[str, Any] | None = None
    timestamp: str = ""
    def __post_init__(self):
        if not self.timestamp: self.timestamp=datetime.now(timezone.utc).isoformat()
    def to_dict(self): return asdict(self)

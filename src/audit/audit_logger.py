# /home/nitesane98/Documents/Sistadim-ERP/src/audit/audit_logger.py
from __future__ import annotations
from .audit_event import AuditEvent
class AuditLogger:
    def __init__(self, sink=None): self.sink=sink
    def log(self, event: AuditEvent):
        data=event.to_dict()
        if self.sink is not None: self.sink(data)
        return data

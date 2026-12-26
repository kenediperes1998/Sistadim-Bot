# /home/nitesane98/Documents/Sistadim-ERP/src/services/request_service.py
from __future__ import annotations
from src.repositories.factory import repo
from src.core.exceptions import ValidationError

class RequestService:
    def __init__(self):
        self.repository = repo("permintaan")

    def get_existing(self, request_id: str):
        rows = self.repository.find({"request_id": request_id})
        return rows[0] if rows else None

    def ensure_idempotent(self, request_id: str):
        existing = self.get_existing(request_id)
        if existing and existing.get("status") == "SUCCESS":
            return existing
        return None

    def record(self, data):
        return self.repository.create(data)

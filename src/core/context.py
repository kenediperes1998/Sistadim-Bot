# /home/nitesane98/Documents/Sistadim-ERP/src/core/context.py
from __future__ import annotations
from typing import Dict, Any, Optional
from datetime import datetime, timedelta

class ContextManager:
    """
    Manajemen context percakapan per user.
    Menyimpan state untuk proses step-by-step (produksi, penjualan, pengiriman, validasi).
    """

    def __init__(self, expiry_minutes: int = 30):
        self._contexts: Dict[str, Dict[str, Any]] = {}
        self._expiry_minutes = expiry_minutes

    def set(self, user_id: str, data: Dict[str, Any]) -> None:
        data['_expires_at'] = datetime.now() + timedelta(minutes=self._expiry_minutes)
        self._contexts[user_id] = data

    def get(self, user_id: str) -> Optional[Dict[str, Any]]:
        context = self._contexts.get(user_id)
        if not context:
            return None
        if datetime.now() > context.get('_expires_at', datetime.now()):
            del self._contexts[user_id]
            return None
        return context

    def clear(self, user_id: str) -> None:
        if user_id in self._contexts:
            del self._contexts[user_id]

    def is_active(self, user_id: str) -> bool:
        return self.get(user_id) is not None
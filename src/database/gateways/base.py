# /home/nitesane98/Documents/Sistadim-ERP/src/database/gateways/base.py
"""Interface gateway abstrak — dipatuhi Primary (Sheets API) & Fallback (GAS)."""
from __future__ import annotations
from typing import Any


class UnsupportedOperationError(Exception):
    """Operasi tidak didukung gateway ini; HaGateway akan mencoba fallback."""


class BaseGateway:
    name: str = "base"

    def request(
        self,
        operation: str,
        entity: str = "",
        *,
        source: str | None = None,
        spreadsheet_id: str | None = None,
        worksheet: str | None = None,
        request_id: str | None = None,
        is_logging: bool = False,
        **kwargs: Any,
    ) -> Any:
        raise NotImplementedError

    # Opsional — dipakai HaGateway untuk routing cerdas.
    def supports(self, operation: str) -> bool:
        return True

    # Dipakai tests/diagnostics.
    def health(self) -> dict[str, Any]:
        return self.request("HEALTH")

    def get_stats(self) -> dict[str, Any]:
        return {}

    def is_open(self) -> bool:
        return False

    def circuit_state(self) -> str:
        return "closed"
# /home/nitesane98/Documents/Sistadim-ERP/src/models/permission.py

from __future__ import annotations

from dataclasses import dataclass


@dataclass
class Permission:
    """Domain model untuk dB_permission."""

    permission_id: str
    module: str
    action: str
    permission_code: str
    description: str
    status: str
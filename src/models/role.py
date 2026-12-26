# /home/nitesane98/Documents/Sistadim-ERP/src/models/role.py

from __future__ import annotations

from dataclasses import dataclass


@dataclass
class Role:
    """Domain model untuk dB_role."""

    role_id: str
    role_code: str
    role_name: str
    description: str
    status: str
    created_at: str
    updated_at: str
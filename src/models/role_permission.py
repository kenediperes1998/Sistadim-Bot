# /home/nitesane98/Documents/Sistadim-ERP/src/models/role_permission.py
from dataclasses import dataclass
@dataclass
class RolePermission:
    role_id: str
    permission_id: str
    status: str = ""

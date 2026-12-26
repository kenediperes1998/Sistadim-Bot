# /home/nitesane98/Documents/Sistadim-ERP/src/models/user_role.py
from dataclasses import dataclass
@dataclass
class UserRole:
    user_id: str
    role_id: str
    status: str = ""

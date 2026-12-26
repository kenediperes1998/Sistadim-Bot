# /home/nitesane98/Documents/Sistadim-ERP/src/models/user_scope.py
from dataclasses import dataclass
@dataclass
class UserScope:
    user_id: str
    scope_key: str
    scope_value: str
    status: str = ""

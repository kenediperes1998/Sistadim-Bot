# /home/nitesane98/Documents/Sistadim-ERP/src/models/chat_log.py
from dataclasses import dataclass
@dataclass
class ChatLog:
    chat_log_id: str
    user_id: str = ""
    message: str = ""
    response: str = ""
    timestamp: str = ""

# /home/nitesane98/Documents/Sistadim-ERP/src/repositories/chat_log_repository.py
from src.database.repository import GoogleSheetsRepository
class ChatLogRepository:
    WORKSHEET_NAME="dB_chat_log"; ID_COLUMN="chat_log_id"
    def __init__(self, repository=None): self.repository=repository or GoogleSheetsRepository(self.WORKSHEET_NAME)
    def headers(self): return self.repository.headers()
    def all(self): return self.repository.all()
    def get_by_id(self,id): return self.repository.get_by_id(self.ID_COLUMN,id)
    def create(self,data): return self.repository.insert(data)

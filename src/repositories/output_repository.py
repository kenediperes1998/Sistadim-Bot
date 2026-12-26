# /home/nitesane98/Documents/Sistadim-ERP/src/repositories/output_repository.py
from src.database.repository import GoogleSheetsRepository
class OutputRepository:
    WORKSHEET_NAME="dB_output"; ID_COLUMN="output_id"
    def __init__(self, repository=None): self.repository=repository or GoogleSheetsRepository(self.WORKSHEET_NAME)
    def headers(self): return self.repository.headers()
    def all(self): return self.repository.all()
    def get_by_id(self,id): return self.repository.get_by_id(self.ID_COLUMN,id)
    def create(self,data): return self.repository.insert(data)
    def update(self,id,data): return self.repository.update_by_id(self.ID_COLUMN,id,data)
    def delete(self,id): return self.repository.delete_by_id(self.ID_COLUMN,id)

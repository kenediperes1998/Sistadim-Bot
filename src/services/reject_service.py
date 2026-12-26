# /home/nitesane98/Documents/Sistadim-ERP/src/services/reject_service.py
from __future__ import annotations
from src.repositories.reject_repository import RejectRepository
class RejectService:
    def __init__(self, repository=None): self.repository = repository or RejectRepository()
    def list_rejects(self): return self.repository.all()
    def get_reject(self, reject_id): return self.repository.get_by_id(reject_id)
    def by_production(self, production_id): return self.repository.get_by_production(production_id)
    def by_product(self, product_id): return self.repository.get_by_product(product_id)
    def create_reject(self, data): return self.repository.create(data)
    def update_reject(self, reject_id, data): return self.repository.update(reject_id, data)
    def delete_reject(self, reject_id): return self.repository.delete(reject_id)

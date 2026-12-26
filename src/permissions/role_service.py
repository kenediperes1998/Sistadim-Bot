# /home/nitesane98/Documents/Sistadim-ERP/src/permissions/role_service.py
from src.repositories.role_repository import RoleRepository
class RoleService:
    def __init__(self, repository=None): self.repository = repository or RoleRepository()
    def list(self): return self.repository.all()
    def get(self, role_id): return self.repository.get_by_id(role_id)
    def create(self, data): return self.repository.create(data)
    def update(self, role_id, data): return self.repository.update(role_id, data)
    def delete(self, role_id): return self.repository.delete(role_id)

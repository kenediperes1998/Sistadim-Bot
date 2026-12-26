# /home/nitesane98/Documents/Sistadim-ERP/src/permissions/permission_service.py
from src.repositories.permission_repository import PermissionRepository
class PermissionService:
    def __init__(self, repository=None): self.repository = repository or PermissionRepository()
    def list(self): return self.repository.all()
    def get(self, permission_id): return self.repository.get_by_id(permission_id)
    def by_code(self, code): return self.repository.get_by_code(code)
    def create(self, data): return self.repository.create(data)
    def update(self, permission_id, data): return self.repository.update(permission_id, data)
    def delete(self, permission_id): return self.repository.delete(permission_id)

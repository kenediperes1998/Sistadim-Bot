# /home/nitesane98/Documents/Sistadim-ERP/src/services/unit_service.py
from src.cache.decorators import cache_invalidate
from src.repositories.unit_repository import UnitRepository

class UnitService:
    def __init__(self, repository=None): self.repository = repository

    def _repo(self):
        if self.repository is None: self.repository = UnitRepository()
        return self.repository

    def list_units(self): return self._repo().all()

    def list_active_units(self): return self._repo().by_status("AKTIF")

    def list_inactive_units(self): return self._repo().by_status("NONAKTIF")

    def get_unit(self, id): return self._repo().get_by_id(id)

    def get_unit_by_name(self, name): return self._repo().get_by_name(name)

    @cache_invalidate(domain="units", namespace=True)
    def create_unit(self, data): return self._repo().create(data)

    @cache_invalidate(domain="units", namespace=True)
    def update_unit(self, id, data): return self._repo().update(id, data)

    @cache_invalidate(domain="units", namespace=True)
    def delete_unit(self, id): return self._repo().delete(id)
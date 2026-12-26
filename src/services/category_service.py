# /home/nitesane98/Documents/Sistadim-ERP/src/services/category_service.py
from src.cache.decorators import cache_invalidate
from src.repositories.category_repository import CategoryRepository

class CategoryService:
    def __init__(self, repository=None): self.repository = repository

    def _repo(self):
        if self.repository is None: self.repository = CategoryRepository()
        return self.repository

    def list_categories(self): return self._repo().all()

    def list_active_categories(self): return self._repo().by_status("AKTIF")

    def list_inactive_categories(self): return self._repo().by_status("NONAKTIF")

    def get_category(self, id): return self._repo().get_by_id(id)

    def get_category_by_name(self, name): return self._repo().get_by_name(name)

    @cache_invalidate(domain="categories", namespace=True)
    def create_category(self, data): return self._repo().create(data)

    @cache_invalidate(domain="categories", namespace=True)
    def update_category(self, id, data): return self._repo().update(id, data)

    @cache_invalidate(domain="categories", namespace=True)
    def delete_category(self, id): return self._repo().delete(id)
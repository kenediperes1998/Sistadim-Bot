# /home/nitesane98/Documents/Sistadim-ERP/src/repositories/unit_repository.py
from __future__ import annotations
import os
from src.cache.decorators import cached, cache_invalidate
from src.database.repository import GoogleSheetsRepository
from src.database.query import DatabaseQuery

class UnitRepository:
    WORKSHEET_NAME = os.getenv("CHATBOT_UNIT_WORKSHEET", "")
    ID_COLUMN = "unit_id"
    NAME_COLUMN = "nama_satuan"
    STATUS_COLUMN = "status"

    def __init__(self, repository=None, query=None):
        if repository is None and not self.WORKSHEET_NAME:
            raise RuntimeError("Worksheet unit belum ditetapkan oleh database source.")
        self.repository = repository or GoogleSheetsRepository(self.WORKSHEET_NAME)
        self.query = query or DatabaseQuery(self.WORKSHEET_NAME)

    def headers(self): return self.repository.headers()

    @cached(domain="units", ttl=3600, key=lambda self: "list:all")
    def all(self): return self.repository.all()

    @cached(domain="units", ttl=3600, key=lambda self, id: f"get:id:{id}")
    def get_by_id(self, id): return self.repository.get_by_id(self.ID_COLUMN, id)

    @cached(domain="units", ttl=3600, key=lambda self, name: f"get:name:{name}")
    def get_by_name(self, name): return self.query.find_first(self.NAME_COLUMN, name)

    @cached(domain="units", ttl=3600, key=lambda self, status: f"list:status:{status}")
    def by_status(self, status): return self.query.find(self.STATUS_COLUMN, status)

    @cache_invalidate(domain="units", namespace=True)
    def create(self, data): return self.repository.insert(data)

    @cache_invalidate(domain="units", namespace=True)
    def update(self, id, data): return self.repository.update_by_id(self.ID_COLUMN, id, data)

    @cache_invalidate(domain="units", namespace=True)
    def delete(self, id): return self.repository.delete_by_id(self.ID_COLUMN, id)
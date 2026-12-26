# /home/nitesane98/Documents/Sistadim-ERP/src/repositories/audit_repository.py
from __future__ import annotations
from typing import Any
from src.database.exceptions import DatabaseValidationError
from src.database.query import DatabaseQuery
from src.database.repository import GoogleSheetsRepository

class AuditRepository:
    """Repository sesuai schema aktual dB_audit_log pada Spreadsheet A."""
    WORKSHEET_NAME='dB_audit_log'; ID_COLUMN='audit_id'
    def __init__(self,repository=None,query=None): self.repository=repository or GoogleSheetsRepository(self.WORKSHEET_NAME,id_column=self.ID_COLUMN,source='A'); self.query=query or DatabaseQuery(self.WORKSHEET_NAME,source='A')
    def headers(self): return self.repository.headers()
    def all(self): return self.repository.all()
    def get_by_id(self,audit_id):
        if not str(audit_id or '').strip(): raise DatabaseValidationError('audit_id wajib diisi.')
        return self.repository.get_by_id(self.ID_COLUMN,str(audit_id).strip())
    def get_by_user_id(self,user_id): return self.query.find('user_id',str(user_id).strip())
    def get_by_module(self,module): return self.query.find('entity_type',str(module).strip())
    def get_by_action(self,action): return self.query.find('action',str(action).strip())
    def get_by_record(self,entity_type,entity_id): return [r for r in self.query.find('entity_type',str(entity_type).strip()) if str(r.get('entity_id','')).strip()==str(entity_id).strip()]
    def create(self,data):
        if not isinstance(data,dict) or not data: raise DatabaseValidationError('Data audit tidak boleh kosong.')
        return self.repository.insert(data)

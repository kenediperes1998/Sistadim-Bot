# /home/nitesane98/Documents/Sistadim-ERP/src/chatbot/crud_service.py
from __future__ import annotations
from typing import Any
from src.whatsapp.crud import CrudCommand, WhatsAppCrud


class CrudService:
    """Compatibility facade; seluruh CRUD mengikuti router A/B/C yang sama dengan WhatsApp.

    ENTITY_SPECS diselaraskan dengan `WhatsAppCrud.MENU_ENTITIES` +
    `WhatsAppCrud.CRUD_ENTITIES`. Tambahan setelah audit:
      - CATEGORIES  → service/create/update/delete (CategoryService)
      - UNITS       → service/create/update/delete (UnitService)
    """

    ENTITY_SPECS = {
        # --- Security / RBAC (schema security.*) ---
        'USERS':       ('user',        'user_id'),
        'ROLES':       ('role',        'role_id'),
        'PERMISSIONS': ('permission',  'permission_id'),
        'USER_ROLES':  ('user_role',   'user_role_id'),
        'USER_SCOPES': ('user_scope',  'scope_id'),
        # --- Master data (kategori/satuan) ---
        'CATEGORIES':  ('category',    'category_id'),
        'UNITS':       ('unit',        'unit_id'),
        # --- Master data turunan (B/C) ---
        'CUSTOMERS':   ('customer',    'customer_id'),
        'PRODUCTS':    ('product',     'product_id'),
        # --- Transaksi (schema transaksi.*) ---
        'PENJUALAN':   ('penjualan',   'penjualan_id'),
        'INVOICES':    ('invoice',     'invoice_id'),
        'PAYMENTS':    ('payment',     'pembayaran_id'),
        'RECEIVABLES': ('penerimaan',  'piutang_id'),
        'COMMISSIONS': ('commission',  'komisi_id'),
        # --- Operasional (schema operasional.*) ---
        'DELIVERIES':  ('delivery',    'delivery_id'),
        'REJECTS':     ('reject',      'reject_id'),
        'PRODUCTIONS': ('production',  'production_id'),
        # --- Audit / log ---
        'REQUESTS':    ('request',     'request_id'),
        'OUTPUTS':     ('output',      'output_id'),
    }

    def __init__(self, access_manager=None):
        self.crud = WhatsAppCrud(access_manager=access_manager)

    def entities(self):
        return list(self.ENTITY_SPECS)

    def read(self, user_id, entity, record_id=None):
        return self.crud.execute(
            CrudCommand('READ', self.ENTITY_SPECS[entity.upper()][0],
                        record_id=record_id),
            user_id=user_id,
        )

    def create(self, user_id, entity, data):
        return self.crud.execute(
            CrudCommand('CREATE', self.ENTITY_SPECS[entity.upper()][0],
                        data=data),
            user_id=user_id,
        )

    def update(self, user_id, entity, record_id, data):
        return self.crud.execute(
            CrudCommand('UPDATE', self.ENTITY_SPECS[entity.upper()][0],
                        record_id=record_id, data=data),
            user_id=user_id,
        )

    def delete(self, user_id, entity, record_id):
        return self.crud.execute(
            CrudCommand('DELETE', self.ENTITY_SPECS[entity.upper()][0],
                        record_id=record_id, confirmed=True),
            user_id=user_id,
        )
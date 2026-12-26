# /home/nitesane98/Documents/Sistadim-ERP/src/whatsapp/crud.py
"""CRUD command handler WhatsApp.

Menu CRUD diperluas agar menjangkau SELURUH
service/repository dengan operasi CRUD yang sudah tersedia:

  - `CategoryService`        → category   (categories.read/create/update/delete)
  - `UnitService`            → unit       (units.*)
  - `RoleRepository`         → role       (roles.*)
  - `PermissionRepository`   → permission (permissions.*)
  - `UserRoleRepository`     → user_role  (user_roles.*)
  - `UserScopeRepository`    → user_scope (user_scopes.*)
  - `RequestRepository`      → request    (requests.*)
  - `OutputRepository`       → output     (outputs.*)

`MENU_ENTITIES` diperluas menjadi 16 item; `CRUD_ENTITIES`,
`PERMISSION_MODULE_MAP`, dan `DELETE_PERMISSION_ACTION` diselaraskan.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

from src.auth.access import AccessManager
from src.database.connection import get_database_client as get_client
from src.services.user_service import UserService
from src.repositories.customer_repository import CustomerRepository
from src.repositories.produk_repository import ProductRepository
from src.repositories.penjualan_repository import PenjualanRepository
from src.repositories.postgresql_crud import PostgreSQLCrud
from src.repositories.audit_repository import AuditRepository
from src.repositories.category_repository import CategoryRepository
from src.repositories.unit_repository import UnitRepository
from src.repositories.role_repository import RoleRepository
from src.repositories.permission_repository import PermissionRepository
from src.repositories.user_role_repository import UserRoleRepository
from src.repositories.user_scope_repository import UserScopeRepository
from src.repositories.request_repository import RequestRepository
from src.repositories.output_repository import OutputRepository

from src.whatsapp.ui import WhatsAppUI
from src.ui import templates


@dataclass(frozen=True)
class CrudCommand:
    operation: str
    entity: str = 'USER'
    record_id: str | None = None
    data: dict[str, Any] | None = None
    confirmed: bool = False
    filters: dict[str, Any] | None = None


class _PgCrudAdapter:

    def __init__(self, entity: str):
        self.entity = str(entity).strip().lower()
        self._crud = PostgreSQLCrud()
        self.worksheet_name = None

    def headers(self) -> list[str]:
        try:
            schema, table, _id = self._crud.table_of(self.entity)
            return list(self._crud._exposed_columns(schema, table))
        except Exception:
            return []

    def read_all(self) -> list[dict[str, Any]]:
        return self._crud.read_all(self.entity)

    def read_one(self, rid) -> dict[str, Any] | None:
        return self._crud.read_one(self.entity, rid)

    def create(self, data: dict[str, Any]) -> dict[str, Any]:
        return self._crud.create(self.entity, dict(data or {}))

    def update(self, rid, data: dict[str, Any]) -> dict[str, Any]:
        result = self._crud.update(self.entity, rid, dict(data or {}))
        return result or {}

    def delete(self, rid) -> int:
        return self._crud.delete(self.entity, rid)


_PG_ENTITY_MAP: dict[str, str] = {
    'invoice':    'invoice',
    'payment':    'pembayaran',
    'penerimaan': 'piutang',
    'commission': 'komisi',
    'delivery':   'pengiriman',
    'production': 'produksi',
    'reject':     'riject',
    'riject':     'riject',
    'cctv':       'cctv',
}


class WhatsAppCrud:
    MENU_ENTITIES = (
        ('1',  'customer',    'Customer'),
        ('2',  'product',     'Produk'),
        ('3',  'penjualan',   'Penjualan'),
        ('4',  'invoice',     'Invoice'),
        ('5',  'payment',     'Pembayaran'),
        ('6',  'delivery',    'Pengiriman'),
        ('7',  'production',  'Produksi'),
        ('8',  'penerimaan',  'Penerimaan'),
        ('9',  'commission',  'Komisi'),
        ('10', 'reject',      'Reject'),
        ('11', 'category',    'Kategori'),
        ('12', 'unit',        'Satuan'),
        ('13', 'role',        'Role'),
        ('14', 'permission',  'Permission'),
        ('15', 'user_role',   'User Role'),
        ('16', 'user_scope',  'User Scope'),
    )

    CRUD_ENTITIES = frozenset({
        "user", "customer", "product", "penjualan", "invoice", "payment",
        "penerimaan", "commission", "delivery", "production",
        "reject", "riject", "cctv",
        "category", "unit", "role", "permission",
        "user_role", "user_scope",
        "request", "output",
    })

    A_ENTITY_CONFIG = {'user': ('dB_users', 'user_id')}

    MUTABLE_ENTITIES = frozenset({
        "user", "customer", "product", "penjualan", "invoice", "payment",
        "penerimaan", "commission", "delivery", "production",
        "reject", "riject", "cctv",
        "category", "unit", "role", "permission",
        "user_role", "user_scope",
        "request", "output",
    })

    PERMISSION_MODULE_MAP = {
        'user': 'users',
        'customer': 'customer',
        'product': 'produk',
        'penjualan': 'penjualan',
        'invoice': 'invoice',
        'payment': 'pembayaran',
        'delivery': 'pengiriman',
        'production': 'produksi',
        'penerimaan': 'invoice',
        'commission': 'komisi',
        'reject': 'riject',
        'riject': 'riject',
        'cctv': 'pengiriman',
        'category': 'categories',
        'unit': 'units',
        'role': 'roles',
        'permission': 'permissions',
        'user_role': 'user_roles',
        'user_scope': 'user_scopes',
        'request': 'requests',
        'output': 'outputs',
    }

    DELETE_PERMISSION_ACTION = {
        'user': 'disable',
        'customer': 'disable',
        'product': 'disable',
        'penjualan': 'cancel',
        'invoice': 'void',
        'payment': 'cancel',
        'delivery': 'cancel',
        'production': 'delete',
        'commission': 'cancel',
        'reject': 'cancel',
        'riject': 'cancel',
        'penerimaan': 'void',
        'cctv': 'cancel',
        'category': 'delete',
        'unit': 'delete',
        'role': 'delete',
        'permission': 'delete',
        'user_role': 'delete',
        'user_scope': 'delete',
        'request': 'delete',
        'output': 'delete',
    }

    def __init__(self, user_service=None, access_manager=None, services=None):
        self.user_service = user_service or UserService()
        self.access_manager = access_manager or AccessManager()
        self._services = dict(services or {})
        self.audit = AuditRepository()

    @classmethod
    def menu(cls):
        return WhatsAppUI.crud_menu()

    @classmethod
    def entity_menu(cls):
        return templates.entity_menu(
            [(n, label) for n, _k, label in cls.MENU_ENTITIES]
        )

    @classmethod
    def resolve_entity(cls, value):
        n = ' '.join(str(value or '').strip().lower().split())
        aliases = {
            "user": "user", "users": "user", "pengguna": "user",
            "customer": "customer", "pelanggan": "customer",
            "product": "product", "produk": "product",
            "penjualan": "penjualan",
            "invoice": "invoice",
            "payment": "payment", "pembayaran": "payment",
            "delivery": "delivery", "pengiriman": "delivery",
            "production": "production", "produksi": "production",
            "penerimaan": "penerimaan", "piutang": "penerimaan",
            "commission": "commission", "komisi": "commission",
            "reject": "reject", "riject": "reject",
            "cctv": "cctv",
            # [AUDIT-ACTIVATE-CRUD]
            "category": "category", "categories": "category",
            "kategori": "category",
            "unit": "unit", "units": "unit", "satuan": "unit",
            "role": "role", "roles": "role",
            "permission": "permission", "permissions": "permission",
            "hak_akses": "permission",
            "user_role": "user_role", "user_roles": "user_role",
            "userrole": "user_role",
            "user_scope": "user_scope", "user_scopes": "user_scope",
            "userscope": "user_scope",
            "request": "request", "requests": "request",
            "permintaan": "request",
            "output": "output", "outputs": "output",
            "keluaran": "output",
        }
        for number, key, _ in cls.MENU_ENTITIES:
            if n == number:
                return key
        return aliases.get(n)

    @classmethod
    def resolve_action(cls, value):
        n = ' '.join(str(value or '').strip().lower().split())
        return {
            '1': 'CREATE', 'create': 'CREATE', 'tambah': 'CREATE', 'add': 'CREATE',
            '2': 'READ', 'read': 'READ', 'lihat': 'READ', 'cari': 'READ', 'view': 'READ',
            '3': 'UPDATE', 'update': 'UPDATE', 'ubah': 'UPDATE', 'edit': 'UPDATE',
            '4': 'DELETE', 'delete': 'DELETE', 'hapus': 'DELETE', 'remove': 'DELETE',
            '5': 'LOGOUT', 'logout': 'LOGOUT', 'keluar': 'LOGOUT',
            'menu': 'MENU', 'crud': 'MENU', 'help': 'HELP',
        }.get(n)

    def _service(self, entity):
        if entity in self._services:
            return self._services[entity]

        # Factory map — HANYA dieksekusi saat entity diminta.
        factories: dict[str, Any] = {
            'user':       lambda: _UserServiceAdapter(self.user_service),
            'customer':   lambda: _RepositoryAdapter(CustomerRepository()),
            'product':    lambda: _RepositoryAdapter(
                ProductRepository(client=get_client())
            ),
            'penjualan':  lambda: _RepositoryAdapter(PenjualanRepository()),
            # [AUDIT-ACTIVATE-CRUD] Repository dengan full CRUD:
            'category':   lambda: _RepositoryAdapter(CategoryRepository()),
            'unit':       lambda: _RepositoryAdapter(UnitRepository()),
            'role':       lambda: _RepositoryAdapter(RoleRepository()),
            'permission': lambda: _RepositoryAdapter(PermissionRepository()),
            'user_role':  lambda: _RepositoryAdapter(UserRoleRepository()),
            'user_scope': lambda: _RepositoryAdapter(UserScopeRepository()),
            'request':    lambda: _RepositoryAdapter(RequestRepository()),
            'output':     lambda: _RepositoryAdapter(OutputRepository()),
        }

        if entity in factories:
            self._services[entity] = factories[entity]()
        elif entity in _PG_ENTITY_MAP:
            self._services[entity] = _PgCrudAdapter(_PG_ENTITY_MAP[entity])
        else:
            raise ValueError(f'Entity CRUD tidak dikenali: {entity}')

        return self._services[entity]

    def execute(self, command: CrudCommand, *, user_id: str):
        action = (
            self.resolve_action(command.operation)
            or str(command.operation).upper()
        )
        entity = (
            self.resolve_entity(command.entity)
            or str(command.entity).lower()
        )

        if action in {'HELP', 'MENU'}:
            return {
                'status': action,
                'message': self.menu() + '\n\n' + self.entity_menu(),
                'flow': [action],
            }
        if action not in {'CREATE', 'READ', 'UPDATE', 'DELETE'}:
            raise ValueError('Operasi CRUD tidak valid.')
        if entity not in self.CRUD_ENTITIES:
            raise ValueError(f'Jenis data CRUD tidak dikenali: {entity}')

        scope = self._scope_from_command(command)
        self._authorize(user_id, entity, action, scope=scope)

        service = self._service(entity)

        if action == 'DELETE' and not command.confirmed:
            raise ValueError(
                'Konfirmasi penghapusan diperlukan. Gunakan ID + YA.'
            )

        before = None
        if action in {'UPDATE', 'DELETE'} and command.record_id:
            try:
                before = service.read_one(command.record_id)
            except Exception:
                before = None

        if action == 'CREATE':
            result = service.create(dict(command.data or {}))
            record_id = self._extract_record_id(result)
        elif action == 'READ':
            result = (
                service.read_one(command.record_id)
                if command.record_id
                else service.read_all()
            )
            record_id = command.record_id or ''
        elif action == 'UPDATE':
            result = service.update(
                command.record_id or '',
                dict(command.data or {}),
            )
            record_id = command.record_id or ''
        else:  # DELETE
            result = service.delete(command.record_id or '')
            record_id = command.record_id or ''

        if action in {'CREATE', 'UPDATE', 'DELETE'}:
            self._audit(user_id, entity, record_id, action, before, result)

        return {
            'status': 'SUCCESS',
            'operation': action,
            'entity': entity,
            'worksheet': getattr(service, 'worksheet_name', None),
            'data': self._safe(result),
            'flow': [
                'AUTHENTICATED', 'AUTHORIZATION', 'PERMISSION + SCOPE',
                'SERVICE', 'POSTGRES GATEWAY', 'POSTGRESQL',
                'AUDIT LOG', 'RESPONSE WHATSAPP',
            ],
        }

    @staticmethod
    def _extract_record_id(result: Any) -> str:
        if not isinstance(result, dict):
            return ''
        for key in (
            'record_id', 'id_penjualan', 'user_id', 'customer_id',
            'product_id', 'invoice_id', 'payment_id', 'commission_id',
            'delivery_id', 'production_id', 'reject_id', 'riject_id',
            'cctv_validation_id', 'receivable_id', '_row_id',
            'category_id', 'unit_id', 'role_id', 'permission_id',
            'user_role_id', 'scope_id', 'request_id', 'output_id',
        ):
            value = result.get(key)
            if value not in (None, ''):
                return str(value)
        return ''

    def _audit(self, user_id, entity, record_id, action, before, after):
        rows = self.audit.all()
        highest = 0
        for row in rows:
            v = str(row.get('audit_id', ''))
            tail = v[3:] if v.upper().startswith('AUD') else ''
            if tail.isdigit():
                highest = max(highest, int(tail))
        now = datetime.now(timezone.utc).isoformat()
        self.audit.create({
            'audit_id': f'AUD{highest + 1:08d}',
            'timestamp': now,
            'request_id': '',
            'user_id': user_id,
            'entity_type': entity,
            'entity_id': record_id,
            'action': action,
            'before_data': json.dumps(
                self._safe(before), ensure_ascii=False, default=str
            ),
            'after_data': json.dumps(
                self._safe(after), ensure_ascii=False, default=str
            ),
            'reason': 'WhatsApp CRUD',
            'ip_address': '',
            'user_agent': 'WhatsApp',
        })

    @staticmethod
    def _scope_from_command(command: CrudCommand) -> dict[str, str] | None:
        values = dict(command.data or {})
        source = (
            values.get("scope")
            if isinstance(values.get("scope"), dict)
            else values
        )
        scope = {
            key: str(source.get(key) or "").strip()
            for key in ("scope_type", "scope_key", "scope_value")
        }
        if not any(scope.values()):
            return None
        if not all(scope.values()):
            raise PermissionError(
                "ACCESS DENIED: scope_type, scope_key, dan scope_value "
                "harus diisi lengkap."
            )
        return scope

    def _authorize(self, user_id, entity, action, *, scope=None):
        if not str(user_id or "").strip():
            raise PermissionError(
                "ACCESS DENIED: session user_id tidak tersedia."
            )
        perm_entity = self.PERMISSION_MODULE_MAP.get(entity, entity)
        permission_action = (
            self.DELETE_PERMISSION_ACTION.get(entity, action.lower())
            if action == "DELETE"
            else action.lower()
        )
        permission_code = f"{perm_entity}.{permission_action}"
        authorization = getattr(self.access_manager, "authorization", None)
        if authorization is None:
            raise PermissionError(
                "ACCESS DENIED: authorization canonical tidak tersedia."
            )
        try:
            authorization.check(
                user_id=user_id,
                permission_code=permission_code,
                scope=scope,
            )
        except PermissionError:
            raise
        except Exception as exc:
            raise PermissionError(
                f"ACCESS DENIED: authorization gagal: {exc}"
            ) from exc

    @staticmethod
    def parse(text):
        raw = ' '.join(str(text or '').strip().split())
        parts = raw.split(maxsplit=3)
        if not parts:
            return None
        action = WhatsAppCrud.resolve_action(parts[0])
        if action in {'MENU', 'LOGOUT', 'HELP'} and len(parts) == 1:
            return CrudCommand(action)
        if action not in {'CREATE', 'READ', 'UPDATE', 'DELETE'}:
            return None
        if len(parts) < 2:
            return CrudCommand(action)
        entity = WhatsAppCrud.resolve_entity(parts[1])
        if not entity:
            raise ValueError('Jenis data CRUD tidak dikenali.')
        if len(parts) < 3:
            return CrudCommand(action, entity)
        tail = ' '.join(parts[2:])
        if action == 'CREATE':
            try:
                payload = json.loads(tail)
            except json.JSONDecodeError as exc:
                raise ValueError(
                    "Format CREATE tidak valid. Gunakan format JSON, "
                    "misalnya: {\"field\":\"value\"}."
                ) from exc
            if not isinstance(payload, dict):
                raise ValueError("Data CREATE harus berupa object JSON.")
            return CrudCommand(action, entity, data=payload)
        if action == 'READ':
            return CrudCommand(action, entity, record_id=tail)
        if action == 'UPDATE':
            if '|' in tail:
                rid, payload = tail.split('|', 1)
                try:
                    data = json.loads(payload)
                except json.JSONDecodeError as exc:
                    raise ValueError(
                        "Format UPDATE tidak valid. Gunakan JSON setelah ID."
                    ) from exc
                if not isinstance(data, dict):
                    raise ValueError("Data UPDATE harus berupa object JSON.")
                return CrudCommand(
                    action, entity, record_id=rid.strip(), data=data
                )
            rid, payload = tail.split(maxsplit=1)
            try:
                data = json.loads(payload)
            except json.JSONDecodeError as exc:
                raise ValueError(
                    "Format UPDATE tidak valid. Gunakan JSON setelah ID."
                ) from exc
            if not isinstance(data, dict):
                raise ValueError("Data UPDATE harus berupa object JSON.")
            return CrudCommand(action, entity, record_id=rid, data=data)
        tokens = tail.split()
        return CrudCommand(
            action,
            entity,
            record_id=tokens[0],
            confirmed=len(tokens) > 1 and tokens[1].upper() == 'YA',
        )

    @staticmethod
    def _safe(value):
        if isinstance(value, dict):
            return {
                k: (
                    '***'
                    if 'password' in str(k).lower()
                    else WhatsAppCrud._safe(v)
                )
                for k, v in value.items()
            }
        if isinstance(value, list):
            return [WhatsAppCrud._safe(v) for v in value]
        return value


class _UserServiceAdapter:
    def __init__(self, service):
        self.service = service
        self.worksheet_name = 'dB_users'

    def headers(self):
        return self.service.repository.headers()

    def read_all(self):
        return self.service.list_users()

    def read_one(self, rid):
        return self.service.get_user(rid)

    def create(self, data):
        return self.service.create_user(data)

    def update(self, rid, data):
        return self.service.update_user(rid, data)

    def delete(self, rid):
        return self.service.delete_user(rid)


class _RepositoryAdapter:

    _ROUTING_ONLY_FIELDS: frozenset[str] = frozenset({
        "worksheet_name",
        "sheet_name",
    })

    def __init__(self, repo):
        self.repo = repo
        self.worksheet_name = getattr(repo, 'WORKSHEET_NAME', None)

    def headers(self):
        return self.repo.headers()

    def read_all(self):
        return self.repo.all()

    def read_one(self, rid):
        return self.repo.get_by_id(rid)

    def _strip_routing(self, data):
        """[FIX A.3-04] Normalisasi alias + drop routing-only fields."""
        if not isinstance(data, dict):
            return {}
        payload = {
            k: v for k, v in data.items()
            if k not in self._ROUTING_ONLY_FIELDS
        }
        if isinstance(self.repo, PenjualanRepository):
            if "AGEN" in payload and "nama_agen" not in payload:
                payload["nama_agen"] = payload.pop("AGEN")
            if "agen" in payload and "nama_agen" not in payload:
                payload["nama_agen"] = payload.pop("agen")
        if isinstance(self.repo, RoleRepository):
            if "name" in payload and "role_name" not in payload:
                payload["role_name"] = payload.pop("name")
        if isinstance(self.repo, PermissionRepository):
            if "code" in payload and "permission_code" not in payload:
                payload["permission_code"] = payload.pop("code")
        return payload

    def create(self, data):
        if (
            isinstance(self.repo, PenjualanRepository)
            and not self.repo.worksheet_name
        ):
            sheet = (
                data.get("sheet_name")
                or data.get("worksheet_name")
                or data.get("nama_agen")
                or data.get("agen")
                or data.get("AGEN")
            )
            self.repo.select_worksheet(str(sheet or "").strip())
        return self.repo.create(self._strip_routing(data))

    def update(self, rid, data):
        return self.repo.update(rid, self._strip_routing(data))

    def delete(self, rid):
        return self.repo.delete(rid)
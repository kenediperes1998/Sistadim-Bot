# /home/nitesane98/Documents/Sistadim-ERP/src/auth/authorization.py
"""[FIX-ROLE-FULL-ACCESS] Role dengan `full_access=TRUE` tidak dibatasi scope.

Perubahan pada iterasi ini:
  - `active()` menerima `"Y"` (konsisten dengan `user_service._ACTIVE_FLAGS`
    dan `rbac._ACTIVE_FLAGS`; `src/config/constants.py::DEFAULT_REGISTRATION_ROLES`
    memakai `"full_access": "1"` dan role_service memakai `"Y"` di berbagai
    jalur input).
  - `_has_permission()` memakai helper `_is_full_access_role()` yang
    memeriksa: kolom `full_access` + `role_id` + `role_code` + `role_name`.
    Identifier privileged diambil dari
    `src.config.constants.DEFAULT_REGISTRATION_ROLES`
    (ROLE001=OWNER, ROLE005=Developer (IT)) — bukan asumsi.
  - `has_full_access_role()` memakai helper yang sama.

Tidak ada perubahan pada routing scope B/C di `api/dependencies/scope.py`;
modul itu otomatis ikut memperoleh perbaikan ini lewat
`Authorization.has_full_access_role()`.
"""
from __future__ import annotations

import logging
import os
import threading
import time
from datetime import date, datetime
from typing import Any

from src.database.repository import GoogleSheetsRepository


logger = logging.getLogger(__name__)

# [FIX-ROLE-FULL-ACCESS] Sertakan "Y" (dipakai user_service & rbac).
_ACTIVE_FLAGS = {"AKTIF", "ACTIVE", "1", "TRUE", "YA", "YES", "Y"}

# [FIX-ROLE-FULL-ACCESS] Identifier privileged dari
# src.config.constants.DEFAULT_REGISTRATION_ROLES — TIDAK dikarang.
_FULL_ACCESS_ROLE_IDS: frozenset[str] = frozenset({"ROLE001", "ROLE005"})
_FULL_ACCESS_ROLE_CODES: frozenset[str] = frozenset({
    "OWNER", "DEVELOPER", "DEVELOPER (IT)", "IT",
})

_READ_CACHE_TTL_SECONDS = int(
    os.getenv("AUTHORIZATION_CACHE_TTL_SECONDS", "120")
)
_READ_CACHE_MAX = 4096


def active(value: Any) -> bool:
    return str(value or "").strip().upper() in _ACTIVE_FLAGS


def _is_full_access_role(role: Any) -> bool:
    """[FIX-ROLE-FULL-ACCESS] True bila role ber-hak penuh.

    Prioritas:
      1. Kolom `full_access` (TRUE/AKTIF/1/Y/…)
      2. `role_id` ∈ {ROLE001, ROLE005} — dari DEFAULT_REGISTRATION_ROLES
      3. `role_code` ∈ {OWNER, DEVELOPER, DEVELOPER (IT), IT}
      4. `role_name` (uppercase) ∈ himpunan yang sama dengan role_code
    """
    if not isinstance(role, dict):
        return False
    if active(role.get("full_access")):
        return True
    role_id = str(role.get("role_id") or "").strip().upper()
    if role_id in _FULL_ACCESS_ROLE_IDS:
        return True
    role_code = str(role.get("role_code") or "").strip().upper()
    if role_code in _FULL_ACCESS_ROLE_CODES:
        return True
    role_name = str(role.get("role_name") or "").strip().upper()
    if role_name in _FULL_ACCESS_ROLE_CODES:
        return True
    return False


def in_window(start: Any, end: Any) -> bool:
    today = date.today()

    def d(value: Any):
        if not value:
            return None
        if isinstance(value, datetime):
            return value.date()
        if isinstance(value, date):
            return value
        text = str(value).strip()
        for fmt in (
            "%Y-%m-%d",
            "%Y-%m-%dT%H:%M:%S",
            "%Y-%m-%dT%H:%M:%S%z",
            "%Y-%m-%d %H:%M:%S",
        ):
            try:
                return datetime.strptime(text, fmt).date()
            except ValueError:
                continue
        try:
            return datetime.fromisoformat(text.replace("Z", "+00:00")).date()
        except ValueError:
            return None

    start_date, end_date = d(start), d(end)
    return (start_date is None or today >= start_date) and (
        end_date is None or today <= end_date
    )


class Authorization:
    """Authorization evaluator berbasis Spreadsheet A.

    Alur:
        user -> dB_user_role -> dB_role -> dB_role_permission -> dB_permission
        (+ dB_user_scope untuk scope opsional)
    """

    def __init__(self):
        self.users = GoogleSheetsRepository("dB_users", source="A")
        self.role_repository = GoogleSheetsRepository("dB_role", source="A")
        self.permissions = GoogleSheetsRepository("dB_permission", source="A")
        self.user_roles = GoogleSheetsRepository("dB_user_role", source="A")
        self.role_permissions = GoogleSheetsRepository(
            "dB_role_permission", source="A"
        )
        self.scopes = GoogleSheetsRepository("dB_user_scope", source="A")
        self._read_lock = threading.Lock()
        self._read_cache: dict[str, tuple[float, list[dict[str, Any]]]] = {}
        self._user_keys: dict[str, set[str]] = {}

    # ------------------------------------------------------------------ #
    # Read-through cache
    # ------------------------------------------------------------------ #
    def _find_cached(
        self,
        table: str,
        repo: GoogleSheetsRepository,
        filters: dict[str, Any],
        *,
        user_key: str | None = None,
    ) -> list[dict[str, Any]]:
        key = (
            f"{table}|"
            f"{sorted((str(k), str(v)) for k, v in (filters or {}).items())!r}"
        )
        now = time.monotonic()
        with self._read_lock:
            entry = self._read_cache.get(key)
            if entry and (now - entry[0]) < _READ_CACHE_TTL_SECONDS:
                return [dict(r) for r in entry[1]]
        rows = [dict(r) for r in (repo.find(filters) or [])]
        with self._read_lock:
            if len(self._read_cache) >= _READ_CACHE_MAX:
                self._read_cache.clear()
                self._user_keys.clear()
            self._read_cache[key] = (time.monotonic(), [dict(r) for r in rows])
            if user_key is not None:
                self._user_keys.setdefault(str(user_key).strip(), set()).add(key)
        return [dict(r) for r in rows]

    def invalidate(self, user_id: str | None = None):
        with self._read_lock:
            if user_id is None:
                self._read_cache.clear()
                self._user_keys.clear()
                return
            keys = self._user_keys.pop(str(user_id).strip(), set())
            for key in keys:
                self._read_cache.pop(key, None)

    # ------------------------------------------------------------------ #
    # Internal
    # ------------------------------------------------------------------ #
    def _user(self, user_id: str):
        rows = self._find_cached(
            "users", self.users, {"user_id": str(user_id).strip()},
            user_key=user_id,
        )
        return rows[0] if rows else None

    def _permission_exists(self, permission_code: str):
        rows = self._find_cached(
            "permissions", self.permissions,
            {"permission_code": str(permission_code).strip()},
        )
        return rows[0] if rows and active(rows[0].get("status")) else None

    def _has_permission(
        self, user_id: str, permission_code: str
    ) -> tuple[bool, bool]:
        """Return (granted, scope_required).

        [FIX-REQUEST01-RBAC]
        1. Role full_access diperiksa SEBELUM `_permission_exists` agar
           user full_access tidak ditolak saat baris `dB_permission` untuk
           kode tertentu belum di-seed.
        2. Fallback primary role (`dB_users.role_id`) agar full_access
           tetap dikenali meski `dB_user_role` hilang / belum dipetakan.
        3. Error "scope wajib…" tidak lagi muncul untuk kegagalan
           "permission tidak diberikan" (lihat `check()`).
        """
        user = self._user(user_id)
        if (
            not user
            or not active(user.get("status"))
            or not in_window(
                user.get("tanggal_masuk"),
                user.get("tanggal_keluar"),
            )
        ):
            return False, False

        has_scope_required = str(
            user.get("scope_required") or ""
        ).strip().upper() in _ACTIVE_FLAGS

        # ---- (1) Primary role dari dB_users.role_id ----
        primary_role_id = str(user.get("role_id") or "").strip()
        if primary_role_id:
            primary_rows = self._find_cached(
                "roles", self.role_repository,
                {"role_id": primary_role_id},
            )
            if primary_rows and active(primary_rows[0].get("status")):
                if _is_full_access_role(primary_rows[0]):
                    return True, False

        # ---- (2) Full-access lewat dB_user_role ----
        for assignment in self._find_cached(
            "user_roles", self.user_roles,
            {"user_id": str(user_id).strip()},
            user_key=user_id,
        ):
            if not active(assignment.get("status")) or not in_window(
                assignment.get("start_date"),
                assignment.get("end_date"),
            ):
                continue
            role_id = assignment.get("role_id")
            role_rows = self._find_cached(
                "roles", self.role_repository, {"role_id": role_id}
            )
            if not role_rows or not active(role_rows[0].get("status")):
                continue
            if _is_full_access_role(role_rows[0]):
                return True, False

        # ---- (3) Permission existence gate untuk non-full-access ----
        permission = self._permission_exists(permission_code)
        if not permission:
            return False, has_scope_required

        permission_id = str(permission.get("permission_id") or "").strip()

        for assignment in self._find_cached(
            "user_roles", self.user_roles,
            {"user_id": str(user_id).strip()},
            user_key=user_id,
        ):
            if not active(assignment.get("status")) or not in_window(
                assignment.get("start_date"),
                assignment.get("end_date"),
            ):
                continue
            role_id = assignment.get("role_id")
            role_rows = self._find_cached(
                "roles", self.role_repository, {"role_id": role_id}
            )
            if not role_rows or not active(role_rows[0].get("status")):
                continue
            for rp in self._find_cached(
                "role_permissions", self.role_permissions,
                {"role_id": role_id},
            ):
                if (
                    active(rp.get("status"))
                    and str(rp.get("permission_id") or "").strip()
                    == permission_id
                ):
                    return True, has_scope_required

        return False, has_scope_required

    def _scope_match(
        self,
        user_id: str,
        scope_type: str,
        scope_key: str,
        scope_value: str,
    ) -> bool:
        rows = self.scopes.find({
            "user_id": str(user_id).strip(),
            "scope_type": str(scope_type).strip(),
            "scope_key": str(scope_key).strip(),
            "scope_value": str(scope_value).strip(),
        })
        return any(active(row.get("status")) for row in rows)

    # ------------------------------------------------------------------ #
    # Public API
    # ------------------------------------------------------------------ #
    def has_full_access_role(self, user_id: str) -> bool:
        """[FIX-ROLE-FULL-ACCESS] True bila user punya role ber-hak penuh.

        Dipakai oleh `api/dependencies/scope.py::_user_scope_required()`
        agar ROLE001/ROLE005 tidak dibatasi scope meski kolom
        `dB_users.scope_required` bernilai TRUE.
        """
        if not str(user_id or "").strip():
            return False
        try:
            for role in self.roles(user_id):
                if _is_full_access_role(role):
                    return True
        except Exception:
            logger.warning(
                "has_full_access_role gagal user=%s", user_id, exc_info=True,
            )
            return False
        return False

    def can(
        self,
        user_id: str,
        permission_code: str,
        *,
        scope: dict[str, str] | None = None,
    ) -> bool:
        if not user_id or not permission_code:
            return False

        granted, scope_required = self._has_permission(
            user_id, permission_code
        )
        if not granted:
            return False

        if not scope_required:
            return True

        if not scope or not all(
            str(scope.get(k) or "").strip()
            for k in ("scope_type", "scope_key", "scope_value")
        ):
            return False

        return self._scope_match(
            user_id,
            scope["scope_type"],
            scope["scope_key"],
            scope["scope_value"],
        )

    def check(
        self,
        user_id: str,
        permission_code: str,
        *,
        scope: dict[str, str] | None = None,
    ) -> None:
        """[FIX-REQUEST01-RBAC] Pesan error membedakan 3 kasus kegagalan."""
        granted, scope_required = self._has_permission(
            user_id, permission_code,
        )

        if not granted:
            raise PermissionError(
                f"Akses ditolak: {permission_code}; "
                f"permission tidak diberikan untuk user "
                f"'{user_id}'."
            )

        if not scope_required:
            return

        if not scope or not all(
            str(scope.get(k) or "").strip()
            for k in ("scope_type", "scope_key", "scope_value")
        ):
            raise PermissionError(
                f"Akses ditolak: {permission_code}; "
                f"scope wajib tetapi target scope tidak diberikan."
            )

        if not self._scope_match(
            user_id,
            scope["scope_type"],
            scope["scope_key"],
            scope["scope_value"],
        ):
            raise PermissionError(
                f"Akses ditolak: {permission_code}; "
                f"scope {scope['scope_type']}={scope['scope_key']}:"
                f"{scope['scope_value']} tidak cocok."
            )

    def permissions_for(self, user_id: str):
        rows = self._find_cached(
            "permissions_all", self.permissions, {},
        )
        return [
            row
            for row in rows
            if self.can(user_id, str(row.get("permission_code") or ""))
        ]

    def permission_codes(self, user_id: str):
        return [
            row.get("permission_code")
            for row in self.permissions_for(user_id)
            if row.get("permission_code")
        ]

    def roles_for(self, user_id: str):
        return [
            row
            for row in self._find_cached(
                "user_roles", self.user_roles, {"user_id": user_id},
                user_key=user_id,
            )
            if active(row.get("status"))
            and in_window(row.get("start_date"), row.get("end_date"))
        ]

    def roles(self, user_id: str):
        output = []
        for relation in self.roles_for(user_id):
            role_id = str(relation.get("role_id") or "").strip()
            if not role_id:
                continue
            rows = self._find_cached(
                "roles", self.role_repository, {"role_id": role_id}
            )
            if rows and active(rows[0].get("status")):
                output.append(rows[0])
        return output
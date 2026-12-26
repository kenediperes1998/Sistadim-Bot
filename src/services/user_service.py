# /home/nitesane98/Documents/Sistadim-ERP/src/services/user_service.py

from __future__ import annotations

import threading
import time
from typing import Any
from datetime import datetime, timezone

from src.database.exceptions import (
    DatabaseValidationError,
    DuplicateRecordError,
)
from src.repositories.user_repository import UserRepository
from src.repositories.role_repository import RoleRepository
from src.repositories.user_role_repository import UserRoleRepository
from src.auth.password import PasswordHasher
from src.config.settings import settings
from src.core.phone import normalize_whatsapp_phone

def _invalidate_shared_identity(
    user_id: str | None = None,
    phone: str | None = None,
) -> None:
    """Buang entry cache bersama untuk user/role/permission."""
    try:
        from src.auth.runtime import (
            invalidate_identity,
            invalidate_identity_by_phone,
        )
    except Exception:  # noqa: BLE001
        return
    if user_id:
        try:
            invalidate_identity(str(user_id).strip())
        except Exception:  # noqa: BLE001
            pass
    if phone:
        try:
            invalidate_identity_by_phone(str(phone).strip())
        except Exception:  # noqa: BLE001
            pass


_PROTECTED_FIELDS = {
    "password_hash",
    "password",
    "confirm_password",
    "failed_login_count",
    "locked_until",
    "user_id",
    "created_at",
}

# Role yang TIDAK boleh dipilih melalui registrasi mandiri (self-registration).
# Hanya admin yang dapat memberikan role ini setelah verifikasi.
_SELF_REGISTER_BLOCKED_ROLE_IDS = {
    "ROLE001",  # OWNER
    "ROLE005",  # Developer (IT)
}
_SELF_REGISTER_BLOCKED_ROLE_CODES = {"OWNER", "DEVELOPER", "IT"}
_SELF_REGISTER_BLOCKED_ROLE_NAMES = {
    "OWNER",
    "DEVELOPER (IT)",
    "DEVELOPER",
}
_ACTIVE_FLAGS = {"AKTIF", "ACTIVE", "1", "TRUE", "YA", "YES", "Y"}


def _is_privileged_role(role: dict[str, Any] | None) -> bool:
    """Role dengan full_access atau role admin tidak boleh self-register."""
    if not isinstance(role, dict):
        return False
    role_id = str(role.get("role_id") or "").strip().upper()
    role_code = str(role.get("role_code") or "").strip().upper()
    role_name = str(role.get("role_name") or "").strip().upper()
    full_access = str(role.get("full_access") or "").strip().upper()
    if role_id in _SELF_REGISTER_BLOCKED_ROLE_IDS:
        return True
    if role_code in _SELF_REGISTER_BLOCKED_ROLE_CODES:
        return True
    if role_name in _SELF_REGISTER_BLOCKED_ROLE_NAMES:
        return True
    return full_access in _ACTIVE_FLAGS


class UserService:
    """
    Business service untuk pengelolaan user.
    """

    _WHATSAPP_CACHE_TTL_SECONDS = 60
    _WHATSAPP_CACHE_MAX = 2048
    _USER_CACHE_TTL_SECONDS = 60
    _USER_CACHE_MAX = 2048

    def __init__(
        self,
        user_repository=None,
        role_repository=None,
        user_role_repository=None,
    ):
        self._repository = user_repository
        self._role_repository = role_repository
        self._user_role_repository = user_role_repository

        self._wa_cache: dict[str, tuple[float, Any]] = {}
        self._wa_lock = threading.RLock()

        self._user_cache: dict[str, tuple[float, Any]] = {}
        self._user_inflight: dict[str, threading.Event] = {}
        self._user_cache_lock = threading.Lock()

    # ------------------------------------------------------------------ #
    # Repository properties
    # ------------------------------------------------------------------ #

    @property
    def repository(self):
        if self._repository is None:
            self._repository = UserRepository()
        return self._repository

    @repository.setter
    def repository(self, value):
        self._repository = value

    @property
    def role_repository(self):
        if self._role_repository is None:
            self._role_repository = RoleRepository()
        return self._role_repository

    @property
    def user_role_repository(self):
        if self._user_role_repository is None:
            self._user_role_repository = UserRoleRepository()
        return self._user_role_repository

    # ------------------------------------------------------------------ #
    # WhatsApp cache
    # ------------------------------------------------------------------ #

    def _cache_get(self, key: str):
        now = time.monotonic()
        with self._wa_lock:
            entry = self._wa_cache.get(key)
            if entry and (now - entry[0]) < self._WHATSAPP_CACHE_TTL_SECONDS:
                return entry[1]
            if entry:
                self._wa_cache.pop(key, None)
        return None

    def _cache_set(self, key: str, value) -> None:
        with self._wa_lock:
            if len(self._wa_cache) >= self._WHATSAPP_CACHE_MAX:
                drop = len(self._wa_cache) - (self._WHATSAPP_CACHE_MAX // 2)
                for _ in range(drop):
                    try:
                        self._wa_cache.pop(next(iter(self._wa_cache)))
                    except (StopIteration, KeyError):
                        break
            self._wa_cache[key] = (time.monotonic(), value)

    def invalidate_whatsapp_cache(self, nomor_whatsapp: str | None = None):
        with self._wa_lock:
            if nomor_whatsapp is None:
                self._wa_cache.clear()
                return
            key = normalize_whatsapp_phone(nomor_whatsapp)
            if key:
                self._wa_cache.pop(key, None)

    def invalidate_user_cache(self, user_id: str | None = None):
        """Buang cache get_user; user_id None = buang semua (bulk update)."""
        with self._user_cache_lock:
            if user_id is None:
                self._user_cache.clear()
                return
            self._user_cache.pop(str(user_id).strip(), None)

    # ------------------------------------------------------------------ #
    # Registration
    # ------------------------------------------------------------------ #

    # ------------------------------------------------------------------
    # [FIX-PRIVILEGED-CLI] `include_privileged` ditambahkan agar mode
    # direct/CLI (`scripts/register_user.py`) dapat menampilkan SELURUH
    # role aktif, termasuk `OWNER` dan `Developer (IT)`.
    #
    # Default `False` mempertahankan perilaku lama: endpoint HTTP
    # `/auth/registration-options` hanya menampilkan role non-privilege.
    # ------------------------------------------------------------------
    def registration_roles(
        self,
        limit: int = 10,
        *,
        include_privileged: bool = False,
    ) -> list[dict[str, Any]]:
        # Hanya perlihatkan role yang boleh di-self-register (non-privilege),
        # konsisten dengan _is_privileged_role yang menolak di register_user.
        # Mencegah daftar pilihan menampilkan role yang pasti ditolak sistem.
        #
        # [FIX-PRIVILEGED-CLI] Bila `include_privileged=True` (dipakai CLI
        # mode direct), seluruh role aktif ditampilkan tanpa filter.
        roles = self.role_repository.active()
        if not include_privileged:
            roles = [r for r in roles if not _is_privileged_role(r)]
        return list(roles[:limit])

    # ------------------------------------------------------------------
    # [FIX-REGISTRASI-AKUN]
    # Helper normalisasi respons `create()` dari gateway.
    #
    # PostgresGateway._create mengembalikan envelope:
    #     {"ok": True, "inserted": N, "row": {<kolom>: <nilai>, ...}}
    #
    # Sebelumnya `register_user()` memakai envelope ini langsung sebagai
    # `user`, sehingga:
    #   - `user["user_id"]` KeyError di SessionManager.create → sesi gagal,
    #     user melihat "Akun berhasil dibuat, tetapi sesi gagal dibuat."
    #   - `/auth/signup` membaca `user.get("status")` → kosong → pesan API
    #     menyesatkan meski akun sudah AKTIF.
    #
    # Helper ini mengembalikan `.row` bila ada, atau `fallback` bila tidak.
    # ------------------------------------------------------------------
    @staticmethod
    def _unwrap_created(
        response: Any,
        fallback: dict[str, Any],
    ) -> dict[str, Any]:
        if isinstance(response, dict):
            row = response.get("row")
            if isinstance(row, dict) and row:
                return dict(row)
        return dict(fallback)

    # ------------------------------------------------------------------
    # [FIX-PRIVILEGED-CLI] `allow_privileged` ditambahkan agar mode
    # direct/CLI (`scripts/register_user.py`) dapat mendaftarkan user
    # dengan role `OWNER` atau `Developer (IT)`.
    #
    # Default `False` mempertahankan perilaku lama: endpoint HTTP
    # `/auth/signup` tetap MENOLAK role privileged.
    #
    # Guard `_is_privileged_role()` TIDAK dihapus — hanya dikondisikan
    # pada flag ini, sehingga self-registration publik tetap tertutup.
    # ------------------------------------------------------------------
    def register_user(
        self,
        *,
        nama: str,
        jabatan: str,
        username: str,
        password: str,
        confirm_password: str,
        nomor_whatsapp: str,
        allow_privileged: bool = False,
    ) -> dict[str, Any]:
        values = {
            "nama": str(nama or "").strip(),
            "jabatan": str(jabatan or "").strip(),
            "username": str(username or "").strip(),
            "password": password if isinstance(password, str) else "",
            "confirm_password": confirm_password if isinstance(confirm_password, str) else "",
            "nomor_whatsapp": normalize_whatsapp_phone(nomor_whatsapp) or "",
        }

        for field in (
            "nama", "jabatan", "username", "password",
            "confirm_password", "nomor_whatsapp",
        ):
            if not values[field]:
                raise DatabaseValidationError(f"{field} wajib diisi.")

        PasswordHasher.validate_strength(values["password"])

        if values["password"] != values["confirm_password"]:
            raise DatabaseValidationError("Konfirmasi password tidak sesuai.")

        if self.repository.exists_by_username(values["username"]):
            raise DuplicateRecordError(
                f"username '{values['username']}' sudah digunakan."
            )

        if self.repository.exists_by_whatsapp(values["nomor_whatsapp"]):
            raise DuplicateRecordError(
                f"nomor_whatsapp '{values['nomor_whatsapp']}' sudah digunakan."
            )

        role = self.role_repository.get_by_name(values["jabatan"])
        if role is None:
            raise DatabaseValidationError(
                f"ROLE untuk Jabatan '{values['jabatan']}' tidak ditemukan."
            )
        if str(role.get("status", "AKTIF")).strip().upper() != "AKTIF":
            raise DatabaseValidationError(
                f"ROLE untuk Jabatan '{values['jabatan']}' tidak aktif."
            )

        # [FIX-PRIVILEGED-CLI] Guard privileged role hanya berlaku bila
        # `allow_privileged=False` (self-registration / HTTP).
        if not allow_privileged and _is_privileged_role(role):
            raise DatabaseValidationError(
                f"Jabatan '{values['jabatan']}' tidak diizinkan untuk "
                "registrasi mandiri. Silakan hubungi administrator."
            )

        role_id = str(role.get("role_id") or "").strip()
        if not role_id:
            raise DatabaseValidationError("role_id ROLE terpilih tidak tersedia.")

        password_hash = PasswordHasher.hash_password(values["password"])
        user_id = self._next_id("USR", self.repository.all(), "user_id")
        now = datetime.now(timezone.utc).isoformat()

        user_data = {
            "user_id": user_id,
            "username": values["username"],
            "nama": values["nama"],
            "jabatan": values["jabatan"],
            "nomor_whatsapp": values["nomor_whatsapp"],
            "role_id": role_id,
            # Persetujuan admin: saat flag hidup, user baru PENDING hingga
            # admin menyetujui (POST /users/{user_id}/approve). Default false
            # menjaga perilaku live = langsung AKTIF.
            "status": (
                "PENDING"
                if settings.self_register_requires_approval
                else "AKTIF"
            ),
            "password_hash": password_hash,
            "created_at": now,
            "updated_at": now,
        }

        # [FIX-REGISTRASI-AKUN] Buka envelope → user dict datar.
        created_user = self._unwrap_created(
            self.repository.create(user_data),
            user_data,
        )

        try:
            user_role_id = self._next_id(
                "USRROLE",
                self.user_role_repository.all(),
                "user_role_id",
            )
            relation = self._unwrap_created(
                self.user_role_repository.create({
                    "user_role_id": user_role_id,
                    "user_id": user_id,
                    "role_id": role_id,
                    "is_primary": True,
                    "status": "AKTIF",
                    "start_date": datetime.now(timezone.utc).date().isoformat(),
                    "created_by": "SYSTEM",
                    "created_at": now,
                    "updated_at": now,
                }),
                {"user_role_id": user_role_id},
            )
        except Exception:
            try:
                self.repository.delete(user_id)
            except Exception:
                pass
            raise

        # Invalidate cache internal + cache bersama.
        self.invalidate_whatsapp_cache(values["nomor_whatsapp"])
        self.invalidate_user_cache(user_id)
        _invalidate_shared_identity(user_id=user_id, phone=values["nomor_whatsapp"])

        result = dict(created_user or user_data)
        result["user_role_id"] = str(
            relation.get("user_role_id") or user_role_id
        )
        result["role_id"] = role_id
        return result

    @staticmethod
    def _next_id(
        prefix: str, rows: list[dict[str, Any]], column: str
    ) -> str:
        highest = 0
        for row in rows or []:
            value = str(row.get(column, "")).strip()
            if value.upper().startswith(prefix.upper()):
                suffix = value[len(prefix):]
                if suffix.isdigit():
                    highest = max(highest, int(suffix))
        return f"{prefix}{highest + 1:04d}"

    # ------------------------------------------------------------------ #
    # Read
    # ------------------------------------------------------------------ #

    def list_users(self) -> list[dict[str, Any]]:
        return self.repository.all()

    def list_active_users(self) -> list[dict[str, Any]]:
        return self.repository.get_by_status("AKTIF")

    def list_inactive_users(self) -> list[dict[str, Any]]:
        return self.repository.get_by_status("NONAKTIF")

    def list_pending_users(self) -> list[dict[str, Any]]:
        """User hasil registrasi mandiri yang menunggu persetujuan admin."""
        return self.repository.get_by_status("PENDING")

    def approve_user(self, user_id: str, *, actor_user_id: str | None = None) -> dict[str, Any]:
        """Menyetujui registrasi user PENDING -> AKTIF."""
        if not user_id or not str(user_id).strip():
            raise DatabaseValidationError("user_id wajib diisi.")
        self.invalidate_user_cache(user_id)
        _invalidate_shared_identity(user_id=user_id)
        user = self.get_user(user_id)
        if not user:
            raise DuplicateRecordError(f"User tidak ditemukan: {user_id}")
        status = str(user.get("status") or "").strip().upper()
        if status == "AKTIF":
            self.invalidate_whatsapp_cache(user.get("nomor_whatsapp"))
            result = dict(user)
            result["already_active"] = True
            return result
        if status != "PENDING":
            raise DatabaseValidationError(
                f"Hanya user PENDING yang dapat disetujui. Status saat ini: {status}."
            )
        now = datetime.now(timezone.utc).isoformat()
        approved_by = str(actor_user_id or "").strip() or "SYSTEM"
        updated = self.repository.update(
            user_id,
            {
                "status": "AKTIF",
                "updated_at": now,
            },
        )

        self.invalidate_whatsapp_cache(user.get("nomor_whatsapp"))
        self.invalidate_user_cache(user_id)
        _invalidate_shared_identity(
            user_id=user_id,
            phone=user.get("nomor_whatsapp"),
        )
        result = dict(updated or user)
        result["status"] = "AKTIF"
        result["approved_by"] = approved_by
        result["approved_at"] = now
        return result

    def get_user(self, user_id: str) -> dict[str, Any]:
        if not user_id or not str(user_id).strip():
            raise DatabaseValidationError("user_id wajib diisi.")
        key = str(user_id).strip()

        while True:
            is_leader = False
            done = None
            with self._user_cache_lock:
                entry = self._user_cache.get(key)
                if entry and (time.monotonic() - entry[0]) < self._USER_CACHE_TTL_SECONDS:
                    value = entry[1]
                    return dict(value) if isinstance(value, dict) else value
                done = self._user_inflight.get(key)
                if done is None:
                    done = threading.Event()
                    self._user_inflight[key] = done
                    is_leader = True
            if not is_leader:
                done.wait(timeout=30)
                continue
            try:
                value = self.repository.get_by_id(user_id)
                stored = dict(value) if isinstance(value, dict) else value
                with self._user_cache_lock:
                    if len(self._user_cache) >= self._USER_CACHE_MAX:
                        self._user_cache.clear()
                    self._user_cache[key] = (time.monotonic(), stored)
                return dict(stored) if isinstance(stored, dict) else stored
            finally:
                with self._user_cache_lock:
                    self._user_inflight.pop(key, None)
                done.set()

    def get_user_by_id(self, user_id: str) -> dict[str, Any] | None:
        try:
            return self.get_user(user_id)
        except Exception:
            return None

    def get_user_by_username(self, username: str) -> dict[str, Any] | None:
        if not username or not str(username).strip():
            raise DatabaseValidationError("username wajib diisi.")
        return self.repository.get_by_username(username)

    def get_user_by_whatsapp(
        self, nomor_whatsapp: str
    ) -> dict[str, Any] | None:
        if not nomor_whatsapp or not str(nomor_whatsapp).strip():
            return None

        normalized = normalize_whatsapp_phone(nomor_whatsapp) or str(
            nomor_whatsapp
        ).strip()

        cached = self._cache_get(normalized)
        if cached is not None:
            return cached if cached else None

        try:
            user = self.repository.get_by_whatsapp(normalized)
        except Exception:
            user = None

        if user is None and normalized != str(nomor_whatsapp).strip():
            try:
                user = self.repository.get_by_whatsapp(
                    str(nomor_whatsapp).strip()
                )
            except Exception:
                user = None

        self._cache_set(normalized, user if user else None)
        return user

    def get_users_by_role(self, role_id: str) -> list[dict[str, Any]]:
        if not role_id or not str(role_id).strip():
            raise DatabaseValidationError("role_id wajib diisi.")
        return self.repository.get_by_role(role_id)

    def has_username(self, username: str) -> bool:
        if not username or not str(username).strip():
            raise DatabaseValidationError("username wajib diisi.")
        return self.repository.exists_by_username(username)

    def has_whatsapp(self, nomor_whatsapp: str) -> bool:
        if not nomor_whatsapp or not str(nomor_whatsapp).strip():
            raise DatabaseValidationError("nomor_whatsapp wajib diisi.")
        return self.repository.exists_by_whatsapp(nomor_whatsapp)

    # ------------------------------------------------------------------ #
    # Write
    # ------------------------------------------------------------------ #

    def create_user(self, data: dict[str, Any]) -> dict[str, Any]:
        if not isinstance(data, dict) or not data:
            raise DatabaseValidationError("Data user tidak boleh kosong.")

        raw_password = data.get("password")
        payload = {
            k: v for k, v in data.items() if k not in _PROTECTED_FIELDS
        }

        if raw_password is not None:
            if not isinstance(raw_password, str) or not raw_password:
                raise DatabaseValidationError("password wajib diisi.")
            PasswordHasher.validate_strength(raw_password)
            payload["password_hash"] = PasswordHasher.hash_password(raw_password)

        self._validate_user_data(payload, require_id=True)

        username = str(payload.get("username", "")).strip()
        nomor_whatsapp = normalize_whatsapp_phone(
            payload.get("nomor_whatsapp", "")
        ) or str(payload.get("nomor_whatsapp", "")).strip()
        payload["nomor_whatsapp"] = nomor_whatsapp

        if self.repository.exists_by_username(username):
            raise DuplicateRecordError(
                f"username '{username}' sudah digunakan."
            )
        if self.repository.exists_by_whatsapp(nomor_whatsapp):
            raise DuplicateRecordError(
                f"nomor_whatsapp '{nomor_whatsapp}' sudah digunakan."
            )

        created = self.repository.create(payload)
        self.invalidate_whatsapp_cache(nomor_whatsapp)
        self.invalidate_user_cache(str(payload.get("user_id") or "").strip())
        _invalidate_shared_identity(
            user_id=payload.get("user_id"),
            phone=nomor_whatsapp,
        )
        return created

    def update_user(
        self,
        user_id: str,
        data: dict[str, Any],
    ) -> dict[str, Any]:
        if not user_id or not str(user_id).strip():
            raise DatabaseValidationError("user_id wajib diisi.")

        if not isinstance(data, dict) or not data:
            raise DatabaseValidationError("Data user tidak boleh kosong.")

        payload = {
            k: v for k, v in data.items() if k not in _PROTECTED_FIELDS
        }

        if not payload:
            raise DatabaseValidationError(
                "Tidak ada field yang dapat diperbarui."
            )

        self._validate_user_data(
            payload, require_id=False, require_all_fields=False,
        )

        if "nomor_whatsapp" in payload:
            payload["nomor_whatsapp"] = normalize_whatsapp_phone(
                payload["nomor_whatsapp"]
            ) or str(payload["nomor_whatsapp"]).strip()

        username = payload.get("username")
        if username is not None:
            username = str(username).strip()
            existing = self.repository.get_by_username(username)
            if existing and str(existing.get("user_id", "")) != str(user_id):
                raise DuplicateRecordError(
                    f"username '{username}' sudah digunakan."
                )

        nomor_whatsapp = payload.get("nomor_whatsapp")
        if nomor_whatsapp is not None:
            existing = self.repository.get_by_whatsapp(nomor_whatsapp)
            if existing and str(existing.get("user_id", "")) != str(user_id):
                raise DuplicateRecordError(
                    f"nomor_whatsapp '{nomor_whatsapp}' sudah digunakan."
                )

        updated = self.repository.update(user_id=user_id, data=payload)

        if nomor_whatsapp is not None:
            self.invalidate_whatsapp_cache(nomor_whatsapp)
        self.invalidate_user_cache(user_id)
        _invalidate_shared_identity(user_id=user_id, phone=nomor_whatsapp)

        return updated

    def delete_user(self, user_id: str) -> dict[str, Any]:
        if not user_id or not str(user_id).strip():
            raise DatabaseValidationError("user_id wajib diisi.")
        updated = self.repository.update(
            user_id=user_id,
            data={
                "status": "NONAKTIF",
                "updated_at": datetime.now(timezone.utc).isoformat(),
            },
        )
        user = self.repository.get_by_id(user_id)
        self.invalidate_whatsapp_cache(
            (user or {}).get("nomor_whatsapp", "")
        )
        self.invalidate_user_cache(user_id)
        _invalidate_shared_identity(
            user_id=user_id,
            phone=(user or {}).get("nomor_whatsapp"),
        )
        return updated or {"user_id": user_id, "status": "NONAKTIF"}

    # ------------------------------------------------------------------ #
    # Validation
    # ------------------------------------------------------------------ #

    @staticmethod
    def _validate_user_data(
        data: dict[str, Any],
        require_id: bool = True,
        require_all_fields: bool = True,
    ) -> None:
        if not isinstance(data, dict):
            raise DatabaseValidationError(
                "Data user harus berupa dictionary."
            )
        if not data:
            raise DatabaseValidationError("Data user tidak boleh kosong.")

        if require_id:
            if not str(data.get("user_id", "")).strip():
                raise DatabaseValidationError("user_id wajib diisi.")

        required_fields = (
            "username", "nama", "jabatan",
            "nomor_whatsapp", "role_id",
        )

        if require_all_fields:
            for field in required_fields:
                if not str(data.get(field, "")).strip():
                    raise DatabaseValidationError(f"{field} wajib diisi.")
        else:
            for field in required_fields:
                if field in data and not str(data.get(field, "")).strip():
                    raise DatabaseValidationError(
                        f"{field} tidak boleh kosong."
                    )

        status = data.get("status")
        if status is not None:
            status = str(status).strip()
            if status and status.upper() not in {"AKTIF", "NONAKTIF"}:
                raise DatabaseValidationError(
                    "status user harus AKTIF atau NONAKTIF."
                )
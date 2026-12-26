# /home/nitesane98/Documents/Sistadim-ERP/src/auth/authentication.py
from __future__ import annotations

from datetime import datetime, timezone, timedelta
from typing import Any

from src.auth.password import PasswordHasher
from src.auth.settings_loader import security_settings
from src.core.phone import normalize_whatsapp_phone
from src.database.repository import GoogleSheetsRepository


_ACTIVE_STATUSES = {"AKTIF", "ACTIVE"}
_BLOCKED_STATUSES = {"NONAKTIF", "INACTIVE", "LOCKED", "SUSPENDED", "BANNED"}

_DUMMY_PASSWORD_HASH = (
    "pbkdf2_sha256$310000$"
    + ("00" * 32)
    + "$"
    + ("00" * 32)
)


class Authentication:
    """
    Authenticator user terhadap dB_users (Spreadsheet A).
    """

    def __init__(self, user_repository=None, settings=None):
        self.repository = user_repository or GoogleSheetsRepository(
            "dB_users",
            id_column="user_id",
            source="A",
        )
        self.settings = settings or security_settings

    # ------------------------------------------------------------------ #
    # Helper
    # ------------------------------------------------------------------ #

    @staticmethod
    def _active(value: Any) -> bool:
        return str(value or "").strip().upper() in _ACTIVE_STATUSES

    @staticmethod
    def _blocked_status(value: Any) -> bool:
        return str(value or "").strip().upper() in _BLOCKED_STATUSES

    @staticmethod
    def _to_int(value: Any, default: int = 0) -> int:
        if value is None:
            return default
        try:
            return int(float(str(value).strip() or 0))
        except (TypeError, ValueError):
            return default

    @staticmethod
    def _locked(user: dict) -> bool:
        raw = user.get("locked_until")
        if raw is None:
            return False
        text = str(raw).strip()
        if not text:
            return False
        try:
            dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
        except ValueError:
            return False
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return datetime.now(timezone.utc) < dt

    # ------------------------------------------------------------------ #
    # Username/Password authentication
    # ------------------------------------------------------------------ #

    def authenticate(
        self,
        username: str,
        password: str,
    ) -> dict | None:
        if not isinstance(username, str) or not isinstance(password, str):
            return None

        username = username.strip()
        if not username or not password:
            return None

        try:
            rows = self.repository.find({"username": username})
        except Exception:
            return None

        if not rows:
            PasswordHasher.verify_password(
                password, _DUMMY_PASSWORD_HASH
            )
            return None

        user = rows[0]

        if not self._active(user.get("status")):
            PasswordHasher.verify_password(
                password, _DUMMY_PASSWORD_HASH
            )
            return None

        if self._locked(user):
            PasswordHasher.verify_password(
                password, _DUMMY_PASSWORD_HASH
            )
            return None

        stored_hash = str(user.get("password_hash") or "")

        if not PasswordHasher.verify_password(password, stored_hash):
            self._register_failed_attempt(user)
            return None

        update_data: dict[str, Any] = {
            "failed_login_count": 0,
            "locked_until": None,
            "last_login_at": (
                datetime.now(timezone.utc)
                .replace(microsecond=0)
                .isoformat()
            ),
        }

        if PasswordHasher.needs_rehash(stored_hash):
            try:
                update_data["password_hash"] = (
                    PasswordHasher.hash_password(password)
                )
            except (ValueError, TypeError):
                pass

        try:
            self.repository.update(user.get("user_id"), update_data)
        except Exception as exc:
            raise RuntimeError("Status login tidak dapat disimpan.") from exc

        user = dict(user)
        user["failed_login_count"] = 0
        user["locked_until"] = None
        return user

    # ------------------------------------------------------------------ #
    # WhatsApp auto-login (trusted factor)
    # ------------------------------------------------------------------ #

    def authenticate_by_whatsapp(
        self,
        nomor_whatsapp: str,
    ) -> dict | None:
        """
        Auto-login via nomor WhatsApp yang sudah terverifikasi OpenWA.

        Trust model:
            Nomor WhatsApp adalah faktor identitas yang sudah
            diverifikasi oleh WhatsApp (E2E). Karena sender webhook
            sudah melalui verifikasi webhook-secret OpenWA, kita
            dapat memperlakukan nomor ini sebagai identitas yang valid.

        Return user dict bila:
            - nomor_whatsapp terdaftar di dB_users
            - status = AKTIF
            - tidak locked

        Return None bila nomor tidak valid / tidak aktif.
        """
        normalized = normalize_whatsapp_phone(nomor_whatsapp)
        if not normalized:
            return None

        try:
            rows = self.repository.find(
                {"nomor_whatsapp": normalized}
            )
        except Exception as exc:
            # Transport/database failure MUST NOT be interpreted as
            # "nomor tidak terdaftar" because that would incorrectly fall
            # through to password onboarding. Fail closed and let the
            # webhook return a temporary verification error.
            raise RuntimeError(
                "Database user tidak dapat diakses untuk verifikasi WhatsApp."
            ) from exc

        # Nomor harus sudah dinormalisasi. Tidak ada fallback ke input mentah
        # karena format alternatif dapat membuka ambiguitas identitas.
        if len(rows) != 1:
            return None

        user = rows[0]

        if not self._active(user.get("status")):
            return None

        if self._blocked_status(user.get("status")):
            return None

        if self._locked(user):
            return None

        # Update last_login_at saja, jangan sentuh password.
        try:
            self.repository.update(
                user.get("user_id"),
                {
                    "last_login_at": (
                        datetime.now(timezone.utc)
                        .replace(microsecond=0)
                        .isoformat()
                    ),
                },
            )
        except Exception as exc:
            raise RuntimeError("Status login WhatsApp tidak dapat disimpan.") from exc

        user = dict(user)
        user["auto_login_via"] = "whatsapp"
        return user

    # ------------------------------------------------------------------ #
    # Or raise
    # ------------------------------------------------------------------ #

    def authenticate_or_raise(
        self,
        username: str,
        password: str,
    ) -> dict:
        user = self.authenticate(username, password)
        if user is None:
            raise PermissionError(
                "Username/password tidak valid atau "
                "akun terkunci/tidak aktif."
            )
        return user

    def authenticate_by_whatsapp_or_raise(
        self,
        nomor_whatsapp: str,
    ) -> dict:
        user = self.authenticate_by_whatsapp(nomor_whatsapp)
        if user is None:
            raise PermissionError(
                "Nomor WhatsApp tidak terdaftar atau akun tidak aktif."
            )
        return user

    # ------------------------------------------------------------------ #
    # Get
    # ------------------------------------------------------------------ #

    def get_user(self, user_id: str) -> dict | None:
        if not user_id or not str(user_id).strip():
            return None
        try:
            return self.repository.get(user_id)
        except Exception:
            return None

    # ------------------------------------------------------------------ #
    # Internal
    # ------------------------------------------------------------------ #

    def _register_failed_attempt(self, user: dict) -> None:
        failed = self._to_int(user.get("failed_login_count"), 0) + 1
        data: dict[str, Any] = {"failed_login_count": failed}

        try:
            max_failed = self.settings.max_login_failed()
        except Exception:
            max_failed = 5

        try:
            lock_minutes = self.settings.lock_duration_minutes()
        except Exception:
            lock_minutes = 15

        if failed >= max_failed:
            data["locked_until"] = (
                datetime.now(timezone.utc)
                + timedelta(minutes=lock_minutes)
            ).replace(microsecond=0).isoformat()

        try:
            self.repository.update(user.get("user_id"), data)
        except Exception:
            pass
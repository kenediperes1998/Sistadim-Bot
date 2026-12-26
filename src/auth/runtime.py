# /home/nitesane98/Documents/Sistadim-ERP/src/auth/runtime.py
from __future__ import annotations

from src.auth.access import AccessManager
from src.auth.authentication import Authentication
from src.auth.authorization import Authorization
from src.auth.auth_service import AuthService
from src.auth.identity_cache import IdentityCache, RedisIdentityCache
from src.auth.session import SessionManager
from src.config.settings import settings


# ============================================================
# AUTHENTICATION CORE — SINGLETON RUNTIME
# ============================================================

authentication = Authentication()

session_manager = SessionManager(
    ttl_seconds=settings.jwt_expire_minutes * 60,
)

auth_service = AuthService(
    authentication=authentication,
    sessions=session_manager,
)

authorization = Authorization()

access_manager = AccessManager(
    authorization=authorization,
)

# ============================================================
# IDENTITY CACHE — kurangi READ Sheets API (kuota 60 req/menit)
# ============================================================

identity_cache = RedisIdentityCache()


# ============================================================
# CONVENIENCE HELPERS (dipakai caller whatsapp/dashboard)
# ============================================================
# Masalah: KR-04 — versi sinkron dilarang dipanggil dari dalam
# event loop FastAPI (deadlock via run_coroutine_threadsafe.result).
# Perubahan: tambahkan varian async yang aman dipanggil dari loop.
# Versi sinkron tetap ada untuk background worker WhatsApp.

def cached_identity(user_id: str):
    """Ambil identity dari cache (None kalau miss).

    HANYA boleh dipanggil dari thread NON-loop (mis. background
    worker WhatsApp). Untuk konteks async, gunakan
    `await cached_identity_async(user_id)`.
    """
    return identity_cache.get("identity", user_id)


def set_identity(user_id: str, identity) -> None:
    """Simpan identity ke cache.

    HANYA boleh dipanggil dari thread NON-loop. Untuk konteks
    async, gunakan `await set_identity_async(user_id, identity)`.
    """
    identity_cache.set("identity", user_id, value=identity)


def invalidate_identity(user_id: str) -> None:
    """Hapus semua cache terkait user (dipanggil setelah update user/role).

    HANYA boleh dipanggil dari thread NON-loop. Untuk konteks
    async, gunakan `await invalidate_identity_async(user_id)`.
    """
    identity_cache.invalidate("identity", user_id)
    identity_cache.invalidate("permission", user_id)
    identity_cache.invalidate("role", user_id)
    try:
        authorization.invalidate(user_id)
    except Exception:  # noqa: BLE001
        pass


def invalidate_identity_by_phone(phone: str) -> None:
    """Hapus mapping phone → user (dipanggil setelah ganti nomor)."""
    identity_cache.invalidate("user_by_phone", phone)


# --- Varian async (aman dipanggil dari loop utama FastAPI) ---

async def cached_identity_async(user_id: str):
    return await identity_cache.get_async("identity", user_id)


async def set_identity_async(user_id: str, identity) -> None:
    await identity_cache.set_async("identity", user_id, value=identity)


async def invalidate_identity_async(user_id: str) -> None:
    await identity_cache.invalidate_async("identity", user_id)
    await identity_cache.invalidate_async("permission", user_id)
    await identity_cache.invalidate_async("role", user_id)
    try:
        authorization.invalidate(user_id)
    except Exception:  # noqa: BLE001
        pass
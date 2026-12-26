# /home/nitesane98/Documents/Sistadim-ERP/src/auth/identity_cache.py
"""Cache in-memory untuk identity/role/permission.

Mengurangi traffic READ ke Google Sheets API (kuota 300 req/menit/service account).
TTL pendek (default 5 menit) + invalidation eksplisit saat user/role/permission
berubah. Untuk single-instance FastAPI (deployment saat ini) aman; multi-instance
perlu Redis/pubsub (di luar scope).
"""
from __future__ import annotations

import logging
import os
import threading
import time
from typing import Any, Callable, TypeVar

logger = logging.getLogger(__name__)

T = TypeVar("T")

_DEFAULT_TTL = int(os.getenv("IDENTITY_CACHE_TTL_SECONDS", "300"))


class IdentityCache:
    """Thread-safe TTL cache untuk data identity/RBAC.

    Setiap entry punya timestamp; dibaca kalau belum kadaluarsa.
    Invalidation eksplisit tersedia per-key atau seluruh cache.
    """

    def __init__(self, ttl_seconds: int = _DEFAULT_TTL):
        self._ttl = max(int(ttl_seconds), 0)
        self._data: dict[str, tuple[float, Any]] = {}
        self._lock = threading.Lock()
        self._stats = {"hits": 0, "misses": 0, "invalidations": 0}

    @property
    def ttl_seconds(self) -> int:
        return self._ttl

    def enabled(self) -> bool:
        return self._ttl > 0

    def _key(self, namespace: str, *parts: Any) -> str:
        joined = "|".join(str(p or "").strip() for p in parts)
        return f"{namespace}:{joined}"

    def get(self, namespace: str, *parts: Any) -> Any | None:
        if not self.enabled():
            return None
        key = self._key(namespace, *parts)
        with self._lock:
            entry = self._data.get(key)
            if not entry:
                self._stats["misses"] += 1
                return None
            stored_at, value = entry
            if (time.time() - stored_at) >= self._ttl:
                self._data.pop(key, None)
                self._stats["misses"] += 1
                return None
            self._stats["hits"] += 1
            return value

    def set(self, namespace: str, *parts: Any, value: Any) -> None:
        if not self.enabled():
            return
        key = self._key(namespace, *parts)
        with self._lock:
            self._data[key] = (time.time(), value)

    def get_or_set(
        self,
        namespace: str,
        *parts: Any,
        factory: Callable[[], T],
    ) -> T:
        cached = self.get(namespace, *parts)
        if cached is not None:
            return cached
        value = factory()
        if value is not None:
            self.set(namespace, *parts, value=value)
        return value

    def invalidate(self, namespace: str, *parts: Any) -> None:
        key = self._key(namespace, *parts)
        with self._lock:
            if self._data.pop(key, None) is not None:
                self._stats["invalidations"] += 1

    def invalidate_namespace(self, namespace: str) -> int:
        prefix = f"{namespace}:"
        with self._lock:
            keys = [k for k in self._data if k.startswith(prefix)]
            for k in keys:
                self._data.pop(k, None)
            self._stats["invalidations"] += len(keys)
        return len(keys)

    def clear(self) -> None:
        with self._lock:
            n = len(self._data)
            self._data.clear()
            self._stats["invalidations"] += n

    def stats(self) -> dict[str, Any]:
        with self._lock:
            return {
                **self._stats,
                "size": len(self._data),
                "ttl_seconds": self._ttl,
            }


NS_IDENTITY = "identity"
NS_PERMISSION = "permission"
NS_ROLE = "role"
NS_USER_BY_PHONE = "user_by_phone"


class RedisIdentityCache:
    """Adapter Redis untuk IdentityCache interface.

    Fallback ke IdentityCache in-memory bila Redis unavailable.

    Catatan loop: method di sini SINCRON dan dipanggil dari berbagai
    konteks (FastAPI request async, background worker WhatsApp sync,
    startup). Untuk menghindari cross-loop Redis binding error, semua
    operasi Redis dirutekan melalui ``RedisCacheClient.*_sync`` yang
    mengirim coroutine ke loop pemilik client (main FastAPI loop).
    TIDAK boleh memakai ``asyncio.run`` di sini.

    Masalah: KR-04 (deadlock bila dipanggil dari loop utama).
    Perubahan: tambah varian async `get_async` / `set_async` /
    `invalidate_async` yang memanggil client async langsung.
    """

    def __init__(self, ttl_seconds: int = 300):
        self._ttl = max(int(ttl_seconds), 0)
        self._local_cache = IdentityCache(ttl_seconds)
        self._client = None

    def _get_client(self):
        if self._client is None:
            from src.cache import get_cache_client
            self._client = get_cache_client()
        return self._client

    def enabled(self) -> bool:
        client = self._get_client()
        return client.enabled() or self._local_cache.enabled()

    def _key(self, namespace: str, *parts: Any) -> str:
        joined = "|".join(str(p or "").strip() for p in parts)
        # Masalah: P1-1 — key canonical harus memuat prefix agar cocok
        # dengan key yang dibangun oleh RedisCacheClient.
        # Perubahan: gunakan prefix settings secara eksplisit.
        from src.config.settings import settings
        return f"{settings.redis_key_prefix}:auth:{namespace}:{joined}"

    # ---------------- Versi sinkron (untuk worker thread) ----------------

    def get(self, namespace: str, *parts: Any) -> Any | None:
        key = self._key(namespace, *parts)
        client = self._get_client()
        if client.enabled():
            val = client.get_sync(key)
            if val is not None:
                # Masalah: P2-6 (L1 tidak di-repopulate saat Redis hit).
                # Perubahan: tulis nilai ke local cache.
                self._local_cache.set(namespace, *parts, value=val)
                return val
        return self._local_cache.get(namespace, *parts)

    def set(self, namespace: str, *parts: Any, value: Any) -> None:
        key = self._key(namespace, *parts)
        client = self._get_client()
        if client.enabled():
            client.set_sync(key, value, self._ttl)
        self._local_cache.set(namespace, *parts, value=value)

    def get_or_set(
        self,
        namespace: str,
        *parts: Any,
        factory: Callable[[], T],
    ) -> T:
        cached = self.get(namespace, *parts)
        if cached is not None:
            return cached
        value = factory()
        if value is not None:
            self.set(namespace, *parts, value=value)
        return value

    def invalidate(self, namespace: str, *parts: Any) -> None:
        key = self._key(namespace, *parts)
        client = self._get_client()
        if client.enabled():
            client.delete_sync(key)
        self._local_cache.invalidate(namespace, *parts)

    def invalidate_namespace(self, namespace: str) -> int:
        client = self._get_client()
        count = 0
        if client.enabled():
            count = client.invalidate_domain_sync(f"auth:{namespace}") or 0
        count += self._local_cache.invalidate_namespace(namespace)
        return count

    def clear(self) -> None:
        client = self._get_client()
        if client.enabled():
            client.invalidate_domain_sync("auth")
        self._local_cache.clear()

    # ---------------- Versi async (untuk loop utama FastAPI) ----------------

    async def get_async(self, namespace: str, *parts: Any) -> Any | None:
        key = self._key(namespace, *parts)
        client = self._get_client()
        if client.enabled():
            val = await client.get(key)
            if val is not None:
                self._local_cache.set(namespace, *parts, value=val)
                return val
        return self._local_cache.get(namespace, *parts)

    async def set_async(self, namespace: str, *parts: Any, value: Any) -> None:
        key = self._key(namespace, *parts)
        client = self._get_client()
        if client.enabled():
            await client.set(key, value, self._ttl)
        self._local_cache.set(namespace, *parts, value=value)

    async def invalidate_async(self, namespace: str, *parts: Any) -> None:
        key = self._key(namespace, *parts)
        client = self._get_client()
        if client.enabled():
            await client.delete(key)
        self._local_cache.invalidate(namespace, *parts)

    def stats(self) -> dict[str, Any]:
        local = self._local_cache.stats()
        client = self._get_client()
        redis_stats = client.metrics.get_stats() if client.enabled() else {}
        return {"local": local, "redis": redis_stats}
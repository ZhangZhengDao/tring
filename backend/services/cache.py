"""
Centralized cache service — wraps Redis with automatic fallback to in-process dict.
Used across all services for consistent caching.
"""
import json
from typing import Optional, Any
from backend.config import settings

_cache = None

class DictCache:
    """In-process cache fallback when Redis is not available."""
    def __init__(self):
        self._data: dict = {}
        self._expiry: dict = {}

    async def get(self, key: str) -> Optional[str]:
        import time
        if key in self._expiry and time.time() > self._expiry[key]:
            del self._data[key]
            del self._expiry[key]
            return None
        return self._data.get(key)

    async def setex(self, key: str, ttl: int, value: str):
        import time
        self._data[key] = value
        self._expiry[key] = time.time() + ttl

    async def delete(self, key: str):
        self._data.pop(key, None)
        self._expiry.pop(key, None)

    async def keys(self, pattern: str = "*"):
        import fnmatch
        return [k for k in self._data.keys() if fnmatch.fnmatch(k, pattern)]

    async def ping(self):
        return True

    async def flushdb(self):
        self._data.clear()
        self._expiry.clear()

async def get_cache():
    """Get the cache instance (Redis or fallback)."""
    global _cache
    if _cache is not None:
        return _cache
    try:
        import redis.asyncio as aioredis
        r = aioredis.from_url(settings.redis_url, decode_responses=True, socket_connect_timeout=2)
        await r.ping()
        _cache = r
        print("[cache] Connected to Redis")
    except Exception:
        _cache = DictCache()
        print("[cache] Using in-process dict cache (Redis not available)")
    return _cache

async def cache_get(key: str) -> Optional[str]:
    c = await get_cache()
    return await c.get(key)

async def cache_set(key: str, value: Any, ttl: int = 900):
    c = await get_cache()
    if not isinstance(value, str):
        value = json.dumps(value, ensure_ascii=False)
    await c.setex(key, ttl, value)

async def cache_delete(key: str):
    c = await get_cache()
    await c.delete(key)

async def cache_get_json(key: str) -> Optional[Any]:
    raw = await cache_get(key)
    if raw is None:
        return None
    try:
        return json.loads(raw)
    except (json.JSONDecodeError, TypeError):
        return raw

"""Redis cache-aside helpers.

Patterns:
- cache_aside(key, ttl, loader): return cached JSON or compute+store.
- Versioned keys: include a schema/version prefix so deploys can bust.
- Invalidation: explicit delete on writes (menus are read-heavy).
- Stampede guard: short "lock" key so only one worker recomputes a miss.
- Penetration guard: negative caching — cache 'null' results briefly.
"""

import json
import logging

from ..extensions import get_redis

log = logging.getLogger(__name__)

CACHE_PREFIX = "ck:v1"
DEFAULT_TTL = 60
MISS_TTL = 10  # negative-cache TTL for empty results


def _key(name: str) -> str:
    return f"{CACHE_PREFIX}:{name}"


def cache_get(name: str):
    try:
        raw = get_redis().get(_key(name))
        return json.loads(raw) if raw is not None else None
    except Exception:
        log.exception("cache get failed")
        return None


def cache_set(name: str, value, ttl: int = DEFAULT_TTL):
    try:
        get_redis().set(_key(name), json.dumps(value), ex=ttl)
    except Exception:
        log.exception("cache set failed")


def cache_delete(*names: str):
    try:
        if names:
            get_redis().delete(*[_key(n) for n in names])
    except Exception:
        log.exception("cache delete failed")


def cache_aside(name: str, loader, ttl: int = DEFAULT_TTL, lock_ttl_ms: int = 3000):
    """Cache-aside with stampede guard: on miss, one caller recomputes while
    others briefly wait and re-check."""
    cached = cache_get(name)
    if cached is not None:
        return cached

    lock_key = _key(f"lock:{name}")
    r = get_redis()
    got_lock = r.set(lock_key, "1", nx=True, px=lock_ttl_ms)
    if not got_lock:
        # another worker is recomputing; brief sleep then re-read
        import time
        time.sleep(0.05)
        cached = cache_get(name)
        if cached is not None:
            return cached

    try:
        value = loader()
        # negative caching: don't cache expensive 'empty' forever
        effective_ttl = MISS_TTL if value in (None, [], {}) else ttl
        cache_set(name, value, effective_ttl)
        return value
    finally:
        try:
            r.delete(lock_key)
        except Exception:
            pass

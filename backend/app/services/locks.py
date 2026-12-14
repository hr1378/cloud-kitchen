"""Redis distributed locks: lease + ownership token + safe release.

Pattern: SET key token NX PX ttl; release via Lua compare-and-delete so a
lock that expired and was re-acquired by someone else is never deleted by
the stale owner. Used for short critical sections (stock reservation,
delivery claim fallback, DLQ replay).
"""

import logging
import uuid

from ..extensions import get_redis

log = logging.getLogger(__name__)

_RELEASE_LUA = """
if redis.call('get', KEYS[1]) == ARGV[1] then
    return redis.call('del', KEYS[1])
else
    return 0
end
"""


class Lock:
    def __init__(self, key: str, token: str, redis_client):
        self.key = key
        self.token = token
        self._redis = redis_client
        self.acquired = False

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.release()

    def acquire(self, ttl_ms: int = 10_000) -> bool:
        self.acquired = bool(
            self._redis.set(self.key, self.token, nx=True, px=ttl_ms)
        )
        return self.acquired

    def release(self):
        if not self.acquired:
            return
        try:
            self._redis.eval(_RELEASE_LUA, 1, self.key, self.token)
        except Exception:
            log.exception("lock release failed for %s", self.key)
        finally:
            self.acquired = False


def acquire_lock(key: str, ttl_ms: int = 10_000) -> Lock:
    """Returns a Lock; check .acquired after acquire() (done inside)."""
    lock = Lock(key, uuid.uuid4().hex, get_redis())
    lock.acquire(ttl_ms)
    return lock


class redis_lock:
    """Context manager: `with redis_lock('k', ttl) as lock:` — lock.acquired tells you."""

    def __init__(self, key: str, ttl_ms: int = 10_000):
        self.key = key
        self.ttl_ms = ttl_ms

    def __enter__(self) -> Lock:
        self._lock = Lock(self.key, uuid.uuid4().hex, get_redis())
        self._lock.acquire(self.ttl_ms)
        return self._lock

    def __exit__(self, *exc):
        self._lock.release()

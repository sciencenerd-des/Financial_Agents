from __future__ import annotations

import time


class InMemoryIdempotencyStore:
    def __init__(self) -> None:
        self._keys: dict[str, float] = {}

    def seen(self, key: str, ttl_seconds: int = 300) -> bool:
        now = time.time()
        expiry = self._keys.get(key)
        if expiry and expiry > now:
            return True
        self._keys[key] = now + ttl_seconds
        return False

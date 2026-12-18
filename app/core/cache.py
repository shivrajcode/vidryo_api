"""Tiny async-safe in-process TTL cache.

Used for small, rarely-changing lookups (tool registry, permissions, model
prices, per-school masking terms) so the gateway does not hit the database
on every request. Each process has its own cache; entries expire after
`ttl_seconds`, so admin changes show up within that window.
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import Awaitable, Callable, Hashable
from typing import Generic, TypeVar

T = TypeVar("T")


class TTLCache(Generic[T]):
    def __init__(self, ttl_seconds: float, max_entries: int = 1024) -> None:
        if ttl_seconds <= 0:
            raise ValueError("ttl_seconds must be positive")
        self._ttl = ttl_seconds
        self._max = max_entries
        self._data: dict[Hashable, tuple[float, T]] = {}
        self._locks: dict[Hashable, asyncio.Lock] = {}

    async def get_or_load(self, key: Hashable, loader: Callable[[], Awaitable[T]]) -> T:
        hit = self._data.get(key)
        if hit and hit[0] > time.monotonic():
            return hit[1]

        lock = self._locks.setdefault(key, asyncio.Lock())
        async with lock:
            # another coroutine may have loaded it while we waited
            hit = self._data.get(key)
            if hit and hit[0] > time.monotonic():
                return hit[1]
            value = await loader()
            if len(self._data) >= self._max:
                self._evict()
            self._data[key] = (time.monotonic() + self._ttl, value)
            return value

    def invalidate(self, key: Hashable | None = None) -> None:
        if key is None:
            self._data.clear()
        else:
            self._data.pop(key, None)

    def _evict(self) -> None:
        now = time.monotonic()
        for k in [k for k, (exp, _) in self._data.items() if exp <= now]:
            self._data.pop(k, None)
        while len(self._data) >= self._max:
            self._data.pop(next(iter(self._data)))

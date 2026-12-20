"""Small cache interface for public market data (in-memory best-effort + optional Upstash Redis)."""

import json
import os
import threading
import time
from abc import ABC, abstractmethod
from collections import OrderedDict
from typing import Any

import httpx


class CacheBackend(ABC):
    @abstractmethod
    def get(self, key: str) -> Any | None: ...

    @abstractmethod
    def set(self, key: str, value: Any, ttl_seconds: int = 60) -> None: ...


class InMemoryTTLCache(CacheBackend):
    """Bounded thread-safe in-process TTL cache (best-effort only on serverless)."""

    def __init__(self, max_entries: int = 256):
        self._max_entries = max_entries
        self._store: OrderedDict[str, tuple[float, Any]] = OrderedDict()
        self._lock = threading.Lock()

    def get(self, key: str) -> Any | None:
        now = time.monotonic()
        with self._lock:
            item = self._store.get(key)
            if item is None:
                return None
            expires_at, val = item
            if now >= expires_at:
                self._store.pop(key, None)
                return None
            self._store.move_to_end(key)
            return val

    def set(self, key: str, value: Any, ttl_seconds: int = 60) -> None:
        expires_at = time.monotonic() + max(1, ttl_seconds)
        with self._lock:
            self._store[key] = (expires_at, value)
            self._store.move_to_end(key)
            while len(self._store) > self._max_entries:
                self._store.popitem(last=False)


class UpstashRedisCache(CacheBackend):
    """Optional shared cache via Upstash Redis REST API; gracefully degrades to fallback."""

    def __init__(self, url: str, token: str, fallback: CacheBackend):
        self._url = url.rstrip("/")
        self._token = token
        self._fallback = fallback

    def get(self, key: str) -> Any | None:
        try:
            r = httpx.get(
                f"{self._url}/get/{key}",
                headers={"Authorization": f"Bearer {self._token}"},
                timeout=2.0,
            )
            if r.status_code == 200:
                raw = r.json().get("result")
                if raw is not None:
                    return json.loads(raw)
        except Exception:
            pass
        return self._fallback.get(key)

    def set(self, key: str, value: Any, ttl_seconds: int = 60) -> None:
        self._fallback.set(key, value, ttl_seconds=ttl_seconds)
        try:
            payload = json.dumps(value)
            httpx.post(
                f"{self._url}/set/{key}",
                headers={"Authorization": f"Bearer {self._token}"},
                params={"EX": max(1, ttl_seconds)},
                content=payload.encode("utf-8"),
                timeout=2.0,
            )
        except Exception:
            pass


def build_market_cache() -> CacheBackend:
    mem = InMemoryTTLCache(max_entries=256)
    url = (os.getenv("UPSTASH_REDIS_REST_URL") or "").strip()
    token = (os.getenv("UPSTASH_REDIS_REST_TOKEN") or "").strip()
    if url and token:
        return UpstashRedisCache(url=url, token=token, fallback=mem)
    return mem

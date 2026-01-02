"""General caching utilities."""

from __future__ import annotations

import hashlib
import json
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Generic, TypeVar

from dbt_autodoc.utils.logging import get_logger

logger = get_logger("utils.cache")

T = TypeVar("T")


@dataclass
class CacheItem(Generic[T]):
    """A cached item with metadata."""

    key: str
    value: T
    created_at: float = field(default_factory=time.time)
    expires_at: float | None = None

    def is_expired(self) -> bool:
        """Check if the item has expired."""
        if self.expires_at is None:
            return False
        return time.time() > self.expires_at


class FileCache(Generic[T]):
    """Simple file-based cache for JSON-serializable data."""

    def __init__(
        self,
        cache_dir: Path | str,
        namespace: str = "default",
        default_ttl: int | None = None,
    ):
        """
        Initialize the file cache.

        Args:
            cache_dir: Directory for cache files.
            namespace: Namespace for this cache (subdirectory).
            default_ttl: Default time-to-live in seconds.
        """
        self.cache_dir = Path(cache_dir) / namespace
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.default_ttl = default_ttl

    def _key_to_filename(self, key: str) -> Path:
        """Convert a cache key to a filename."""
        # Hash the key to avoid filesystem issues
        key_hash = hashlib.sha256(key.encode()).hexdigest()[:32]
        return self.cache_dir / f"{key_hash}.json"

    def get(self, key: str) -> T | None:
        """
        Get an item from the cache.

        Args:
            key: Cache key.

        Returns:
            Cached value or None if not found/expired.
        """
        path = self._key_to_filename(key)

        if not path.exists():
            return None

        try:
            with open(path, "r") as f:
                data = json.load(f)

            item = CacheItem(**data)

            if item.is_expired():
                path.unlink()
                return None

            return item.value

        except Exception as e:
            logger.debug(f"Cache read error for {key}: {e}")
            return None

    def set(
        self,
        key: str,
        value: T,
        ttl: int | None = None,
    ) -> None:
        """
        Store an item in the cache.

        Args:
            key: Cache key.
            value: Value to cache.
            ttl: Time-to-live in seconds (overrides default).
        """
        path = self._key_to_filename(key)

        ttl = ttl if ttl is not None else self.default_ttl
        expires_at = time.time() + ttl if ttl else None

        item = CacheItem(
            key=key,
            value=value,
            created_at=time.time(),
            expires_at=expires_at,
        )

        try:
            with open(path, "w") as f:
                json.dump({
                    "key": item.key,
                    "value": item.value,
                    "created_at": item.created_at,
                    "expires_at": item.expires_at,
                }, f)
        except Exception as e:
            logger.debug(f"Cache write error for {key}: {e}")

    def delete(self, key: str) -> bool:
        """
        Delete an item from the cache.

        Args:
            key: Cache key.

        Returns:
            True if item was deleted, False if not found.
        """
        path = self._key_to_filename(key)

        if path.exists():
            path.unlink()
            return True
        return False

    def exists(self, key: str) -> bool:
        """
        Check if a key exists in the cache.

        Args:
            key: Cache key.

        Returns:
            True if key exists and is not expired.
        """
        return self.get(key) is not None

    def clear(self) -> int:
        """
        Clear all items from the cache.

        Returns:
            Number of items cleared.
        """
        count = 0
        for path in self.cache_dir.glob("*.json"):
            path.unlink()
            count += 1
        return count

    def clear_expired(self) -> int:
        """
        Clear only expired items.

        Returns:
            Number of items cleared.
        """
        count = 0
        for path in self.cache_dir.glob("*.json"):
            try:
                with open(path, "r") as f:
                    data = json.load(f)
                item = CacheItem(**data)
                if item.is_expired():
                    path.unlink()
                    count += 1
            except Exception:
                pass
        return count

    def get_stats(self) -> dict[str, Any]:
        """Get cache statistics."""
        total_items = 0
        total_size = 0
        expired_items = 0

        for path in self.cache_dir.glob("*.json"):
            total_items += 1
            total_size += path.stat().st_size

            try:
                with open(path, "r") as f:
                    data = json.load(f)
                item = CacheItem(**data)
                if item.is_expired():
                    expired_items += 1
            except Exception:
                pass

        return {
            "total_items": total_items,
            "expired_items": expired_items,
            "active_items": total_items - expired_items,
            "total_size_kb": total_size / 1024,
        }


class MemoryCache(Generic[T]):
    """Simple in-memory cache with TTL support."""

    def __init__(self, default_ttl: int | None = None, max_size: int = 1000):
        """
        Initialize the memory cache.

        Args:
            default_ttl: Default time-to-live in seconds.
            max_size: Maximum number of items to cache.
        """
        self.default_ttl = default_ttl
        self.max_size = max_size
        self._cache: dict[str, CacheItem[T]] = {}

    def get(self, key: str) -> T | None:
        """Get an item from the cache."""
        item = self._cache.get(key)

        if item is None:
            return None

        if item.is_expired():
            del self._cache[key]
            return None

        return item.value

    def set(self, key: str, value: T, ttl: int | None = None) -> None:
        """Store an item in the cache."""
        # Evict oldest items if at capacity
        while len(self._cache) >= self.max_size:
            oldest_key = min(self._cache.keys(), key=lambda k: self._cache[k].created_at)
            del self._cache[oldest_key]

        ttl = ttl if ttl is not None else self.default_ttl
        expires_at = time.time() + ttl if ttl else None

        self._cache[key] = CacheItem(
            key=key,
            value=value,
            created_at=time.time(),
            expires_at=expires_at,
        )

    def delete(self, key: str) -> bool:
        """Delete an item from the cache."""
        if key in self._cache:
            del self._cache[key]
            return True
        return False

    def clear(self) -> int:
        """Clear all items."""
        count = len(self._cache)
        self._cache.clear()
        return count

    def __len__(self) -> int:
        """Get number of items in cache."""
        return len(self._cache)

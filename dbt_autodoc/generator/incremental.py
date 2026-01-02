"""Incremental processing with change detection."""

from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any

from dbt_autodoc.utils.logging import get_logger

if TYPE_CHECKING:
    from dbt_autodoc.adapters.base import TableProfile
    from dbt_autodoc.dbt.models import DbtModel

logger = get_logger("generator.incremental")


@dataclass
class ModelHash:
    """Hash information for a model to detect changes."""

    model_id: str
    sql_hash: str
    columns_hash: str
    upstream_hash: str
    profile_hash: str | None = None
    combined_hash: str = ""

    def __post_init__(self):
        """Compute combined hash."""
        self.combined_hash = self._compute_combined_hash()

    def _compute_combined_hash(self) -> str:
        """Compute a combined hash from all components."""
        components = [
            self.sql_hash,
            self.columns_hash,
            self.upstream_hash,
        ]
        if self.profile_hash:
            components.append(self.profile_hash)

        combined = ":".join(components)
        return hashlib.sha256(combined.encode()).hexdigest()[:16]


@dataclass
class CacheEntry:
    """A cached documentation entry."""

    model_id: str
    model_hash: str
    documentation: dict[str, Any]
    profile: dict[str, Any] | None = None
    timestamp: float = 0.0


class IncrementalProcessor:
    """Manages incremental processing with change detection."""

    def __init__(self, cache_dir: Path | str):
        """
        Initialize the incremental processor.

        Args:
            cache_dir: Directory for caching.
        """
        self.cache_dir = Path(cache_dir)
        self.cache_dir.mkdir(parents=True, exist_ok=True)

        self._hashes_file = self.cache_dir / "hashes.json"
        self._cache_file = self.cache_dir / "cache.json"

        self._hashes: dict[str, str] = {}
        self._cache: dict[str, CacheEntry] = {}

        self._load_state()

    def _load_state(self) -> None:
        """Load cached state from disk."""
        if self._hashes_file.exists():
            try:
                with open(self._hashes_file, "r") as f:
                    self._hashes = json.load(f)
            except Exception as e:
                logger.warning(f"Failed to load hashes: {e}")
                self._hashes = {}

        if self._cache_file.exists():
            try:
                with open(self._cache_file, "r") as f:
                    data = json.load(f)
                    for model_id, entry_data in data.items():
                        self._cache[model_id] = CacheEntry(**entry_data)
            except Exception as e:
                logger.warning(f"Failed to load cache: {e}")
                self._cache = {}

    def _save_state(self) -> None:
        """Save state to disk."""
        try:
            with open(self._hashes_file, "w") as f:
                json.dump(self._hashes, f, indent=2)

            cache_data = {}
            for model_id, entry in self._cache.items():
                cache_data[model_id] = {
                    "model_id": entry.model_id,
                    "model_hash": entry.model_hash,
                    "documentation": entry.documentation,
                    "profile": entry.profile,
                    "timestamp": entry.timestamp,
                }

            with open(self._cache_file, "w") as f:
                json.dump(cache_data, f, indent=2)

        except Exception as e:
            logger.warning(f"Failed to save state: {e}")

    def compute_model_hash(
        self,
        model: "DbtModel",
        profile: "TableProfile | None" = None,
        upstream_docs: dict[str, str] | None = None,
    ) -> ModelHash:
        """
        Compute a hash for a model to detect changes.

        Args:
            model: DbtModel to hash.
            profile: Optional profile data.
            upstream_docs: Optional dict of upstream model_id -> description.

        Returns:
            ModelHash with component hashes.
        """
        # Hash the SQL
        sql_hash = hashlib.sha256(model.raw_sql.encode()).hexdigest()[:16]

        # Hash column names and types
        columns_data = sorted([
            f"{c.name}:{c.data_type or ''}"
            for c in model.columns
        ])
        columns_hash = hashlib.sha256(
            json.dumps(columns_data).encode()
        ).hexdigest()[:16]

        # Hash upstream documentation
        upstream_docs = upstream_docs or {}
        upstream_data = json.dumps(sorted(upstream_docs.items()), sort_keys=True)
        upstream_hash = hashlib.sha256(upstream_data.encode()).hexdigest()[:16]

        # Hash profile if available
        profile_hash = None
        if profile:
            profile_data = json.dumps(profile.to_dict(), sort_keys=True, default=str)
            profile_hash = hashlib.sha256(profile_data.encode()).hexdigest()[:16]

        return ModelHash(
            model_id=model.unique_id,
            sql_hash=sql_hash,
            columns_hash=columns_hash,
            upstream_hash=upstream_hash,
            profile_hash=profile_hash,
        )

    def has_changed(self, model_hash: ModelHash) -> bool:
        """
        Check if a model has changed since last run.

        Args:
            model_hash: Current hash for the model.

        Returns:
            True if model has changed or is new.
        """
        cached_hash = self._hashes.get(model_hash.model_id)
        return cached_hash != model_hash.combined_hash

    def get_changed_models(
        self,
        model_hashes: dict[str, ModelHash],
    ) -> set[str]:
        """
        Get the set of models that have changed.

        Args:
            model_hashes: Dict of model_id -> ModelHash.

        Returns:
            Set of model IDs that have changed.
        """
        changed = set()

        for model_id, hash_data in model_hashes.items():
            if self.has_changed(hash_data):
                changed.add(model_id)

        return changed

    def get_cached_documentation(
        self,
        model_id: str,
    ) -> dict[str, Any] | None:
        """
        Get cached documentation for a model.

        Args:
            model_id: Model unique ID.

        Returns:
            Cached documentation dict or None.
        """
        entry = self._cache.get(model_id)
        if entry:
            return entry.documentation
        return None

    def get_cached_profile(
        self,
        model_id: str,
    ) -> dict[str, Any] | None:
        """
        Get cached profile for a model.

        Args:
            model_id: Model unique ID.

        Returns:
            Cached profile dict or None.
        """
        entry = self._cache.get(model_id)
        if entry:
            return entry.profile
        return None

    def update_cache(
        self,
        model: "DbtModel",
        model_hash: ModelHash,
        profile: "TableProfile | None" = None,
    ) -> None:
        """
        Update the cache for a model.

        Args:
            model: Documented model.
            model_hash: Hash for the model.
            profile: Optional profile data.
        """
        import time

        self._hashes[model.unique_id] = model_hash.combined_hash

        self._cache[model.unique_id] = CacheEntry(
            model_id=model.unique_id,
            model_hash=model_hash.combined_hash,
            documentation=model.to_yaml(),
            profile=profile.to_dict() if profile else None,
            timestamp=time.time(),
        )

        # Save state periodically
        self._save_state()

    def clear_cache(self) -> None:
        """Clear all cached data."""
        self._hashes = {}
        self._cache = {}

        if self._hashes_file.exists():
            self._hashes_file.unlink()
        if self._cache_file.exists():
            self._cache_file.unlink()

        logger.info("Cache cleared")

    def get_cache_stats(self) -> dict[str, Any]:
        """Get cache statistics."""
        return {
            "model_count": len(self._cache),
            "hash_count": len(self._hashes),
            "cache_size_kb": self._get_cache_size() / 1024,
        }

    def _get_cache_size(self) -> int:
        """Get the total cache size in bytes."""
        total = 0
        if self._hashes_file.exists():
            total += self._hashes_file.stat().st_size
        if self._cache_file.exists():
            total += self._cache_file.stat().st_size
        return total

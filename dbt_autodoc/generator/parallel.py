"""Parallel processing utilities."""

from __future__ import annotations

import asyncio
from typing import Any, Awaitable, Callable, TypeVar

from dbt_autodoc.utils.logging import get_logger

logger = get_logger("generator.parallel")

T = TypeVar("T")
R = TypeVar("R")


class ParallelProcessor:
    """Processes items in parallel with configurable concurrency."""

    def __init__(self, max_workers: int = 4):
        """
        Initialize the parallel processor.

        Args:
            max_workers: Maximum concurrent workers.
        """
        self.max_workers = max_workers
        self._semaphore: asyncio.Semaphore | None = None

    async def run_parallel(
        self,
        items: list[T],
        func: Callable[[T], Awaitable[R]],
        on_complete: Callable[[R], None] | None = None,
    ) -> list[R]:
        """
        Process items in parallel.

        Args:
            items: Items to process.
            func: Async function to apply to each item.
            on_complete: Optional callback after each completion.

        Returns:
            List of results.
        """
        if not items:
            return []

        self._semaphore = asyncio.Semaphore(self.max_workers)

        async def process_one(item: T) -> R:
            async with self._semaphore:
                result = await func(item)
                if on_complete:
                    on_complete(result)
                return result

        tasks = [process_one(item) for item in items]
        results = await asyncio.gather(*tasks, return_exceptions=True)

        # Filter out exceptions and log them
        successful_results = []
        for i, result in enumerate(results):
            if isinstance(result, Exception):
                logger.error(f"Task {i} failed: {result}")
            else:
                successful_results.append(result)

        return successful_results

    async def run_batched(
        self,
        items: list[T],
        func: Callable[[T], Awaitable[R]],
        batch_size: int = 10,
        on_batch_complete: Callable[[list[R]], None] | None = None,
    ) -> list[R]:
        """
        Process items in batches.

        Args:
            items: Items to process.
            func: Async function to apply to each item.
            batch_size: Number of items per batch.
            on_batch_complete: Optional callback after each batch.

        Returns:
            List of results.
        """
        all_results = []

        for i in range(0, len(items), batch_size):
            batch = items[i : i + batch_size]
            batch_results = await self.run_parallel(batch, func)
            all_results.extend(batch_results)

            if on_batch_complete:
                on_batch_complete(batch_results)

        return all_results

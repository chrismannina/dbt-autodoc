"""Progress bar utilities using Rich."""

from __future__ import annotations

from contextlib import contextmanager
from typing import Any, Iterator, Sequence, TypeVar

from rich.progress import (
    BarColumn,
    MofNCompleteColumn,
    Progress,
    SpinnerColumn,
    TaskProgressColumn,
    TextColumn,
    TimeElapsedColumn,
    TimeRemainingColumn,
)

from dbt_autodoc.utils.logging import console

T = TypeVar("T")


def create_progress() -> Progress:
    """Create a standard progress bar for dbt-autodoc."""
    return Progress(
        SpinnerColumn(),
        TextColumn("[bold blue]{task.description}"),
        BarColumn(),
        MofNCompleteColumn(),
        TaskProgressColumn(),
        TimeElapsedColumn(),
        TimeRemainingColumn(),
        console=console,
        transient=False,
    )


@contextmanager
def progress_context(description: str = "Processing") -> Iterator[Progress]:
    """Context manager for progress tracking."""
    with create_progress() as progress:
        yield progress


def track_items(
    items: Sequence[T],
    description: str = "Processing",
    show_item: bool = False,
) -> Iterator[tuple[T, Any]]:
    """
    Track progress over a sequence of items.

    Args:
        items: Sequence of items to process.
        description: Description shown in progress bar.
        show_item: Whether to show current item in description.

    Yields:
        Tuples of (item, task_id) for updating progress.
    """
    with create_progress() as progress:
        task = progress.add_task(description, total=len(items))
        for item in items:
            if show_item:
                progress.update(task, description=f"{description}: {item}")
            yield item, task
            progress.advance(task)


def simple_spinner(description: str = "Working") -> Progress:
    """Create a simple spinner without progress tracking."""
    return Progress(
        SpinnerColumn(),
        TextColumn("[bold blue]{task.description}"),
        TimeElapsedColumn(),
        console=console,
        transient=True,
    )


@contextmanager
def spinner(description: str = "Working") -> Iterator[None]:
    """Context manager for a simple spinner."""
    with simple_spinner(description) as progress:
        progress.add_task(description, total=None)
        yield

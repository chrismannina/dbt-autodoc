"""Logging configuration with Rich output."""

from __future__ import annotations

import logging
import sys
from pathlib import Path
from typing import Literal

from rich.console import Console
from rich.logging import RichHandler
from rich.theme import Theme

# Custom theme for console output
THEME = Theme(
    {
        "info": "cyan",
        "warning": "yellow",
        "error": "red bold",
        "success": "green",
        "model": "magenta",
        "column": "blue",
    }
)

# Global console instance
console = Console(theme=THEME)
error_console = Console(stderr=True, theme=THEME)


def setup_logging(
    level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO",
    log_format: Literal["text", "json"] = "text",
    log_file: Path | None = None,
    verbose: int = 0,
) -> logging.Logger:
    """
    Configure logging for dbt-autodoc.

    Args:
        level: Base log level.
        log_format: Output format (text or json).
        log_file: Optional file path for logging.
        verbose: Verbosity level (0-2). Overrides level if > 0.

    Returns:
        Configured logger instance.
    """
    # Map verbosity to log level
    if verbose >= 2:
        level = "DEBUG"
    elif verbose == 1:
        level = "INFO"

    log_level = getattr(logging, level)

    # Create logger
    logger = logging.getLogger("dbt_autodoc")
    logger.setLevel(log_level)
    logger.handlers.clear()

    if log_format == "text":
        # Rich handler for pretty console output
        handler = RichHandler(
            console=error_console,
            show_time=True,
            show_path=False,
            rich_tracebacks=True,
            tracebacks_show_locals=verbose >= 2,
            markup=True,
        )
        handler.setFormatter(logging.Formatter("%(message)s"))
    else:
        # JSON format for structured logging
        import json

        class JsonFormatter(logging.Formatter):
            def format(self, record: logging.LogRecord) -> str:
                return json.dumps(
                    {
                        "timestamp": self.formatTime(record),
                        "level": record.levelname,
                        "message": record.getMessage(),
                        "logger": record.name,
                    }
                )

        handler = logging.StreamHandler(sys.stderr)
        handler.setFormatter(JsonFormatter())

    handler.setLevel(log_level)
    logger.addHandler(handler)

    # Add file handler if specified
    if log_file:
        log_file.parent.mkdir(parents=True, exist_ok=True)
        file_handler = logging.FileHandler(log_file, encoding="utf-8")
        file_handler.setLevel(log_level)
        file_handler.setFormatter(
            logging.Formatter("%(asctime)s - %(name)s - %(levelname)s - %(message)s")
        )
        logger.addHandler(file_handler)

    return logger


def get_logger(name: str | None = None) -> logging.Logger:
    """Get a logger instance."""
    if name:
        return logging.getLogger(f"dbt_autodoc.{name}")
    return logging.getLogger("dbt_autodoc")

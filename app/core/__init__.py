"""Core components for the Vocabulary Quiz Generator."""

from __future__ import annotations

from .cache import CacheManager, cache_manager
from .exceptions import AppError

__all__ = [
    "AppError",
    "CacheManager",
    "cache_manager",
]

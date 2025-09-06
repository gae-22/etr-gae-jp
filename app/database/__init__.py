"""データベース関連モジュール."""

from __future__ import annotations

from .db import (
    ensure_database,
    get_connection,
    query_max_index,
    query_word_count_in_range,
    query_words_in_range,
)
from .repository import WordRepository
from .scanner import (
    get_default_database_identifier,
    invalidate_database_cache,
    scan_available_databases,
)

__all__ = [
    "WordRepository",
    "ensure_database",
    "get_connection",
    "get_default_database_identifier",
    "invalidate_database_cache",
    "query_max_index",
    "query_word_count_in_range",
    "query_words_in_range",
    "scan_available_databases",
]

"""キャッシュ管理機能."""

from __future__ import annotations

import logging
import time
from collections import OrderedDict
from threading import RLock
from typing import TYPE_CHECKING, Any, TypeVar

if TYPE_CHECKING:
    from ..database.scanner import DatabaseRegistry

T = TypeVar("T")

logger = logging.getLogger(__name__)


class CacheEntry:
    """キャッシュエントリクラス"""

    __slots__ = ("value", "expiry", "access_count", "last_accessed", "size")

    def __init__(self, value: Any, expiry: float) -> None:
        self.value = value
        self.expiry = expiry
        self.access_count = 0
        self.last_accessed = time.time()
        self.size = self._estimate_size(value)

    def _estimate_size(self, value: Any) -> int:
        """値のメモリサイズを概算.

        Args:
            value: サイズを計算する値

        Returns:
            int: 概算メモリサイズ（バイト）
        """
        try:
            if isinstance(value, str):
                return len(value.encode("utf-8"))
            elif isinstance(value, (list, tuple)):
                return sum(self._estimate_size(item) for item in value)
            elif isinstance(value, dict):
                return sum(
                    self._estimate_size(k) + self._estimate_size(v) for k, v in value.items()
                )
            else:
                return len(str(value).encode("utf-8"))
        except Exception:
            return 1024  # デフォルト値

    def is_expired(self) -> bool:
        """エントリが期限切れかどうかを判定.

        Returns:
            bool: 期限切れの場合True
        """
        try:
            return time.time() > self.expiry
        except Exception:
            # 何らかの理由で判定できない場合は安全側で期限切れとみなす
            return True

    def touch(self) -> None:
        """アクセス情報を更新.

        アクセス回数とアクセス時刻を更新する。
        """
        self.access_count += 1
        self.last_accessed = time.time()


class MemoryPressureMonitor:
    """メモリ使用量監視"""

    def __init__(self, max_size: int = 100 * 1024 * 1024) -> None:  # 100MB
        self.max_size = max_size
        self.current_size = 0

    def add(self, size: int) -> None:
        """メモリ使用量を増加.

        Args:
            size: 追加するサイズ（バイト）
        """
        if size <= 0:
            return
        self.current_size += size

    def remove(self, size: int) -> None:
        """メモリ使用量を減少.

        Args:
            size: 減少するサイズ（バイト）
        """
        if size <= 0:
            return
        self.current_size = max(0, self.current_size - size)

    def is_under_pressure(self) -> bool:
        """メモリ圧迫状態かどうかを判定.

        Returns:
            bool: メモリ使用量が閾値（80%）を超えている場合True
        """
        try:
            return self.current_size >= (self.max_size * 0.8)
        except Exception:
            return False


class CacheManager:
    """スレッドセーフな高性能キャッシュマネージャー."""

    def __init__(self, max_entries: int = 1000, max_memory: int = 100 * 1024 * 1024) -> None:
        self._cache: OrderedDict[str, CacheEntry] = OrderedDict()
        self._lock = RLock()
        self._default_ttl = 300.0  # 5分間
        self._max_entries = max_entries
        self._memory_monitor = MemoryPressureMonitor(max_memory)
        self._stats = {
            "hits": 0,
            "misses": 0,
            "evictions": 0,
            "size_evictions": 0,
        }

    def get(self, key: str) -> Any | None:
        """キャッシュから値を取得（LRUアクセス追跡付き）.

        Args:
            key: 取得するキー

        Returns:
            Any | None: キャッシュされた値、存在しない場合や期限切れの場合はNone
        """
        with self._lock:
            if key not in self._cache:
                self._stats["misses"] += 1
                return None

            entry = self._cache[key]

            # 有効期限チェック
            if entry.is_expired():
                self._remove_entry(key, entry)
                self._stats["misses"] += 1
                return None

            # LRU更新とアクセス追跡
            self._cache.move_to_end(key)
            entry.touch()
            self._stats["hits"] += 1

            return entry.value

    def set(self, key: str, value: Any, ttl: float | None = None) -> None:
        """キャッシュに値を設定（自動サイズ管理付き）.

        Args:
            key: 設定するキー
            value: 設定する値
            ttl: 生存時間（秒）。Noneの場合はデフォルト値を使用
        """
        ttl = ttl or self._default_ttl
        expiry = time.time() + ttl

        new_entry = CacheEntry(value, expiry)

        with self._lock:
            # 既存エントリの削除
            if key in self._cache:
                old_entry = self._cache[key]
                self._memory_monitor.remove(old_entry.size)

            # メモリ圧迫対策
            self._evict_if_needed()

            # 新エントリ追加
            self._cache[key] = new_entry
            self._memory_monitor.add(new_entry.size)

            # サイズ制限チェック
            if len(self._cache) > self._max_entries:
                self._evict_lru()

    def _evict_if_needed(self) -> None:
        """メモリ圧迫時の自動削除.

        メモリ圧迫状態の場合、期限切れエントリを優先的に削除し、
        必要に応じてアクセス頻度の低いエントリも削除する。
        """
        if not self._memory_monitor.is_under_pressure():
            return

        # 期限切れエントリを優先削除
        expired_keys = []
        current_time = time.time()

        for key, entry in self._cache.items():
            if current_time > entry.expiry:
                expired_keys.append(key)

        for key in expired_keys:
            entry = self._cache[key]
            self._remove_entry(key, entry)

        # まだ圧迫状態なら、アクセス頻度の低いものを削除
        while self._memory_monitor.is_under_pressure() and self._cache:
            # 最も使用頻度の低いエントリを削除
            lru_key = min(
                self._cache.keys(),
                key=lambda k: (self._cache[k].access_count, self._cache[k].last_accessed),
            )
            entry = self._cache[lru_key]
            self._remove_entry(lru_key, entry)
            self._stats["size_evictions"] += 1

    def _evict_lru(self) -> None:
        """LRU削除.

        最も最近使用されていないエントリを削除する。
        """
        if self._cache:
            _, entry = self._cache.popitem(last=False)
            self._memory_monitor.remove(entry.size)
            self._stats["evictions"] += 1

    def _remove_entry(self, key: str, entry: CacheEntry) -> None:
        """エントリ削除のヘルパー.

        Args:
            key: 削除するキー
            entry: 削除するエントリ
        """
        self._cache.pop(key, None)
        self._memory_monitor.remove(entry.size)

    def delete(self, key: str) -> None:
        """キャッシュから値を削除.

        Args:
            key: 削除するキー
        """
        with self._lock:
            if key in self._cache:
                entry = self._cache[key]
                self._remove_entry(key, entry)

    def clear(self) -> None:
        """キャッシュをクリア.

        全てのキャッシュエントリを削除し、メモリ使用量をリセットする。
        """
        with self._lock:
            self._cache.clear()
            self._memory_monitor.current_size = 0

    def get_stats(self) -> dict[str, Any]:
        """キャッシュ統計情報を取得.

        Returns:
            dict[str, Any]: キャッシュの統計情報（エントリ数、メモリ使用量、ヒット率など）
        """
        with self._lock:
            total_requests = self._stats["hits"] + self._stats["misses"]
            hit_rate = self._stats["hits"] / total_requests if total_requests > 0 else 0

            return {
                "entries": len(self._cache),
                "memory_usage_mb": self._memory_monitor.current_size / (1024 * 1024),
                "hit_rate": hit_rate,
                "total_requests": total_requests,
                **self._stats,
            }

    def cleanup_expired(self) -> int:
        """期限切れエントリを削除（バックグラウンドタスク用）.

        Returns:
            int: 削除されたエントリ数
        """
        with self._lock:
            current_time = time.time()
            expired_keys = [
                key for key, entry in self._cache.items() if current_time > entry.expiry
            ]

            for key in expired_keys:
                entry = self._cache[key]
                self._remove_entry(key, entry)

            return len(expired_keys)

    def get_database_registry(self) -> DatabaseRegistry | None:
        """データベースレジストリを取得.

        Returns:
            DatabaseRegistry | None: キャッシュされたデータベースレジストリ、存在しない場合はNone
        """
        return self.get("database_registry")

    def set_database_registry(self, registry: DatabaseRegistry) -> None:
        """データベースレジストリをキャッシュ.

        Args:
            registry: キャッシュするデータベースレジストリ
        """
        self.set("database_registry", registry)


# グローバルキャッシュマネージャー
cache_manager = CacheManager()

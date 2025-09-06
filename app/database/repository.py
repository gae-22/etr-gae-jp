"""データベース操作のリポジトリパターン実装。

単語データの取得、検索、統計情報の提供を行う。
エラーハンドリングとログ出力を統合し、保守性を向上させる。
"""

from __future__ import annotations

import logging
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from random import sample
from typing import TYPE_CHECKING

from ..core.exceptions import DatabaseError, ErrorContext
from ..models import Word

if TYPE_CHECKING:
    pass

from .db import (
    query_max_index,
    query_random_words_in_range,
    query_word_count_in_range,
    query_words_in_range,
)

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class WordRepository:
    """単語データアクセス用のリポジトリクラス。

    SQLiteデータベースから単語データを取得する機能を提供する。
    エラー処理とログ出力を統合し、フォールバック機能を持つ。
    """

    sqlite_path: Path

    def max_index(self) -> int:
        """データベース内の最大インデックスを取得.

        Returns:
            int: 最大インデックス値（エラー時は0）

        Raises:
            DatabaseError: データベースアクセスに失敗した場合
        """
        with ErrorContext(logger.error, {"operation": "max_index", "path": str(self.sqlite_path)}):
            try:
                return query_max_index(str(self.sqlite_path))
            except Exception as e:
                raise DatabaseError(
                    "Failed to get max index",
                    details={"path": str(self.sqlite_path), "error": str(e)},
                ) from e

    def list_range(self, start: int, end: int) -> list[Word]:
        """指定範囲の単語リストを取得.

        Args:
            start: 開始インデックス（範囲に含まれる）
            end: 終了インデックス（範囲に含まれる）

        Returns:
            list[Word]: 指定範囲の単語リスト

        Raises:
            DatabaseError: データベースアクセスエラー
            ValueError: 無効な範囲指定（start > end）
        """
        if start > end:
            raise ValueError("start must be <= end")

        context = {
            "operation": "list_range",
            "path": str(self.sqlite_path),
            "start": start,
            "end": end,
        }

        with ErrorContext(logger.error, context):
            try:
                rows = query_words_in_range(str(self.sqlite_path), start, end)
                return [Word(*row) for row in rows]
            except Exception as e:
                raise DatabaseError(
                    f"Failed to get word range {start}-{end}", details=context | {"error": str(e)}
                ) from e

    def pick_random(self, words: Sequence[Word], k: int) -> list[Word]:
        """単語リストからランダムにk個選択.

        Args:
            words: 選択対象の単語シーケンス
            k: 選択する個数

        Returns:
            list[Word]: ランダムに選択された単語リスト（フォールバック時は先頭からk個）
        """
        if k <= 0:
            return []

        available_count = len(words)
        if available_count == 0:
            logger.warning("No words available for selection")
            return []

        k = min(k, available_count)

        context = {"operation": "pick_random", "available_count": available_count, "requested": k}

        with ErrorContext(logger.error, context, reraise=False):
            try:
                return sample(list(words), k)  # nosec B311 - Quiz randomization, not cryptographic
            except Exception:
                # フォールバック：先頭からk個
                logger.warning("Random selection failed, using sequential selection")
                return list(words)[:k]

    def list_random_in_range(self, start: int, end: int, limit: int) -> list[Word]:
        """指定範囲からDB側でランダム抽出.

        Args:
            start: 開始インデックス（範囲に含まれる）
            end: 終了インデックス（範囲に含まれる）
            limit: 最大取得件数

        Returns:
            list[Word]: ランダム抽出された単語リスト

        Raises:
            DatabaseError: データベースアクセスエラー
            ValueError: 無効なパラメータ（start > end または limit <= 0）
        """
        if start > end:
            raise ValueError("start must be <= end")
        if limit <= 0:
            raise ValueError("limit must be > 0")

        context = {
            "operation": "list_random_in_range",
            "path": str(self.sqlite_path),
            "start": start,
            "end": end,
            "limit": limit,
        }

        with ErrorContext(logger.error, context):
            try:
                rows = query_random_words_in_range(str(self.sqlite_path), start, end, limit)
                return [Word(*row) for row in rows]
            except Exception as e:
                raise DatabaseError(
                    f"Failed to get random words in range {start}-{end} (limit={limit})",
                    details=context | {"error": str(e)},
                ) from e

    def get_word_count_in_range(self, start: int, end: int) -> int:
        """指定範囲の単語数を効率的に取得.

        Args:
            start: 開始インデックス（範囲に含まれる）
            end: 終了インデックス（範囲に含まれる）

        Returns:
            int: 指定範囲内の単語数

        Raises:
            DatabaseError: データベースアクセスエラー
            ValueError: 無効な範囲指定（start > end）
        """
        if start > end:
            raise ValueError("start must be <= end")

        context = {
            "operation": "get_word_count_in_range",
            "path": str(self.sqlite_path),
            "start": start,
            "end": end,
        }

        with ErrorContext(logger.error, context):
            try:
                return query_word_count_in_range(str(self.sqlite_path), start, end)
            except Exception as e:
                raise DatabaseError(
                    f"Failed to count words in range {start}-{end}",
                    details=context | {"error": str(e)},
                ) from e

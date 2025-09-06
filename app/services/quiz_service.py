"""クイズ生成ビジネスロジック層。

単語データからクイズアイテムの生成、パラメータ検証を行う。
エラーハンドリングを統合し、ログ出力を改善。
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from ..core.exceptions import ErrorContext, ValidationError
from ..database.repository import WordRepository
from ..models import Direction, QuizItem, Word

if TYPE_CHECKING:
    pass

logger = logging.getLogger(__name__)


class QuizService:
    """クイズ生成サービス。

    単語データベースからクイズアイテムを生成し、
    パラメータの検証やメトリクス計算を提供する。
    """

    def __init__(self, repository: WordRepository) -> None:
        """サービスを初期化.

        Args:
            repository: 単語データアクセス用のWordRepositoryインスタンス
        """
        self.repository = repository

    def generate_quiz_items(
        self,
        start: int,
        end: int,
        count: int,
        direction: Direction,
    ) -> list[QuizItem]:
        """クイズアイテムを生成.

        DB側ランダム抽出を優先し、フォールバックでPython側サンプリングを行う。

        Args:
            start: 開始インデックス（範囲に含まれる）
            end: 終了インデックス（範囲に含まれる）
            count: 生成する問題数
            direction: 出題方向（和訳/英訳）

        Returns:
            list[QuizItem]: 生成されたクイズアイテムのリスト

        Raises:
            ValidationError: パラメータが無効な場合
        """
        context = {"start": start, "end": end, "count": count, "direction": direction.value}

        with ErrorContext(logger.error, context):
            if not self.validate_parameters(start, end, count):
                raise ValidationError("Invalid quiz parameters", details=context)

            selected = self._select_words(start, end, count)

            if not selected:
                logger.warning("No words selected for quiz")
                return []

            items = self._build_quiz_items(selected, direction)

            logger.info(f"Generated {len(items)} quiz items for range {start}-{end}")
            return items

    def _select_words(self, start: int, end: int, count: int) -> list[Word]:
        """指定範囲から単語を選択する.

        Args:
            start: 開始インデックス（範囲に含まれる）
            end: 終了インデックス（範囲に含まれる）
            count: 選択する単語数

        Returns:
            list[Word]: 選択された単語のリスト（選択できない場合は空リスト）
        """
        try:
            selected = self.repository.list_random_in_range(start, end, count)

            if selected:
                logger.debug(f"Selected {len(selected)} words via DB-side random sampling")
                return selected

            logger.debug("Fallback to Python-side sampling")
            words = self.repository.list_range(start, end)

            if not words:
                logger.warning(f"No words found in range {start}-{end}")
                return []

            return self.repository.pick_random(words, count)

        except Exception as e:
            logger.error(f"Failed to select words: {e}")
            raise

    def list_all_words_in_range(self, start: int, end: int, direction: Direction) -> list[QuizItem]:
        """指定範囲の全単語を順番にクイズアイテム化して返す（学習モード用）。

        Args:
            start: 開始インデックス
            end: 終了インデックス
            direction: 表示方向

        Returns:
            list[QuizItem]: 範囲内の全単語を番号順に変換したリスト
        """
        context = {"start": start, "end": end, "direction": direction.value}
        with ErrorContext(logger.error, context):
            words = self.repository.list_range(start, end)
            return self._build_quiz_items(words, direction)

    def _build_quiz_items(self, words: list[Word], direction: Direction) -> list[QuizItem]:
        """単語リストからクイズアイテムを構築する.

        Args:
            words: 単語のリスト
            direction: 出題方向（Directionオブジェクト）

        Returns:
            list[QuizItem]: 構築されたクイズアイテムのリスト
        """
        items: list[QuizItem] = []

        total = len(words)
        split_at = (total + 1) // 2  # 前半を優先（奇数時は前半が1多い）
        for i, word in enumerate(words, start=1):
            dir_for_item = direction
            if direction.name == "MIX":
                dir_for_item = Direction.JA if i <= split_at else Direction.EN
            item = self._create_quiz_item(i, word, dir_for_item)
            items.append(item)

        return items

    def _create_quiz_item(self, number: int, word: Word, direction: Direction) -> QuizItem:
        """単語からクイズアイテムを作成する.

        Args:
            number: 問題番号（1から開始）
            word: 単語データ
            direction: 出題方向（Directionオブジェクト）

        Returns:
            QuizItem: 生成されたクイズアイテム
        """
        if direction == Direction.JA:
            prompt = word.word
            answer = word.meaning
        else:
            prompt = word.meaning
            answer = word.word

        meta = word.part_of_speech or None

        return QuizItem(
            number=number,
            prompt=prompt,
            answer_placeholder="",
            meta=meta,
            answer=answer,
            source_idx=word.idx,
        )

    def validate_parameters(self, start: int, end: int, count: int) -> bool:
        """パラメータの妥当性を検証する.

        Args:
            start: 開始インデックス
            end: 終了インデックス
            count: 問題数

        Returns:
            bool: パラメータが有効な場合True、無効な場合False
        """
        with ErrorContext(logger.debug, {"operation": "validate_parameters"}, reraise=False):
            if start <= 0 or end <= 0 or count <= 0:
                return False

            if start > end:
                return False

            range_size = end - start + 1
            if count > range_size:
                return False

            available_count = self.repository.get_word_count_in_range(start, end)
            return available_count > 0

    def get_max_available_count(self, start: int, end: int) -> int:
        """指定範囲で利用可能な最大単語数を取得する.

        Args:
            start: 開始インデックス（範囲に含まれる）
            end: 終了インデックス（範囲に含まれる）

        Returns:
            int: 利用可能な最大単語数（エラー時は0）
        """
        with ErrorContext(logger.error, {"operation": "get_max_available_count"}):
            return self.repository.get_word_count_in_range(start, end)

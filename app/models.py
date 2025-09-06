from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum


class Direction(StrEnum):
    """出題方向を示すEnum"""

    JA = "ja"
    EN = "en"
    MIX = "mix"


class Series(StrEnum):
    """シリーズを表すEnum"""

    T1900 = "1900"
    T1400 = "1400"

    @classmethod
    def from_identifier(cls, identifier: str) -> Series | None:
        """識別子からSeriesを取得する。

        Args:
            identifier: シリーズ識別子

        Returns:
            Series | None: 対応するSeries、存在しない場合はNone
        """
        for series in cls:
            if series.value == identifier:
                return series
        return None


@dataclass(frozen=True)
class Word:
    """単語データを表すデータクラス"""

    idx: int
    word: str
    meaning: str
    part_of_speech: str | None
    pronunciation: str | None


@dataclass(frozen=True)
class QuizRequest:
    """クイズリクエストを表すデータクラス"""

    start: int
    end: int
    count: int
    direction: Direction
    series: Series


@dataclass(frozen=True)
class QuizItem:
    """クイズアイテムを表すデータクラス"""

    number: int
    prompt: str
    answer_placeholder: str
    meta: str | None
    answer: str | None = None
    source_idx: int | None = None

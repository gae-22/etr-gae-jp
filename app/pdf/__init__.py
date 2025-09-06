"""PDF生成関連モジュール。

役割:
- フォント初期化APIの公開
- PDFビルダー（英語=既定/古文デザイン）の統一エクスポート
- デザイン→ビルダー関数のディスパッチャ提供
"""

from __future__ import annotations

from collections.abc import Callable, Mapping

from .common import PDFMetadata
from .font_config import initialize_fonts
from .generator import (
    build_answer_pdf,
    build_quiz_and_answers_pdf,
    build_quiz_items_pdf,
)
from .generator_kobun import (
    build_answer_pdf_kobun,
    build_quiz_and_answers_pdf_kobun,
    build_quiz_items_pdf_kobun,
)
from .practice import build_practice_pdf

# タイプエイリアス: PDFビルダー関数（items, out_path, metadata）
BuilderFn = Callable[[list, object, PDFMetadata], None]


# デザインごとのビルダー表
_DESIGN_BUILDERS: dict[str, dict[str, BuilderFn]] = {
    "default": {
        "answers": build_answer_pdf,
        "quiz": build_quiz_items_pdf,
        "combined": build_quiz_and_answers_pdf,
        "practice": build_practice_pdf,
    },
    "kobun": {
        "answers": build_answer_pdf_kobun,
        "quiz": build_quiz_items_pdf_kobun,
        "combined": build_quiz_and_answers_pdf_kobun,
        "practice": build_practice_pdf,
    },
}


def get_design_builders(design: str) -> Mapping[str, BuilderFn]:
    """デザイン識別子からPDFビルダー表を取得（存在しなければdefault）。"""
    return _DESIGN_BUILDERS.get(design, _DESIGN_BUILDERS["default"])  # type: ignore[return-value]


def get_builder(design: str, pdf_type: str) -> BuilderFn:
    """デザインと種別からビルダー関数を取得（不正typeはcombinedへフォールバック）。"""
    table = get_design_builders(design)
    return table.get(pdf_type) or table["combined"]


__all__ = [
    "PDFMetadata",
    "build_answer_pdf",
    "build_quiz_and_answers_pdf",
    "build_quiz_items_pdf",
    "initialize_fonts",
    "get_design_builders",
    "get_builder",
]

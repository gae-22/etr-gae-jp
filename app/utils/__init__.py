"""ユーティリティ関数"""

from __future__ import annotations

import re

from .paths import resolve_data_path

_ILLEGAL_CHARS = re.compile(r"[\\/:*?\"<>|\r\n\t]+")


def _sanitize_component(name: str) -> str:
    """ファイル名の一部として安全に使えるよう整形する。

    - OS依存で問題になりやすい記号を除去
    - 前後の空白を除去
    - 連続するスペースを単一アンダースコアに統一
    """
    # 許可しない文字をアンダースコアへ
    cleaned = _ILLEGAL_CHARS.sub("_", (name or "").strip())
    # 連続スペース/アンダースコアの縮約
    cleaned = re.sub(r"\s+", "_", cleaned)
    cleaned = re.sub(r"_+", "_", cleaned)
    return cleaned.strip("._ ")


def format_filename(series_label: str, pdf_type: str, start: int, end: int, count: int) -> str:
    """PDFファイル名をフォーマットする.

    Args:
        series_label: シリーズの表示名（例: "ターゲット1900" や "古文単語帳"）
        pdf_type: PDFタイプ（"answers", "quiz", "combined", "practice"）
        start: 開始インデックス
        end: 終了インデックス
        count: 問題数

    Returns:
        str: フォーマットされたファイル名（拡張子.pdf付き）
        形式: 単語帳名_開始番号-終了番号_問題数_出題形式.pdf
    """
    label = _sanitize_component(series_label)

    # 出題形式の日本語表記
    suffix_map = {
        "combined": "問題解答",
        "quiz": "問題",
        "answers": "解答",
        "practice": "学習",
    }
    suffix = suffix_map.get(pdf_type, "問題解答")

    if pdf_type == "practice":
        # 学習モードは出題数の概念なし
        return f"{label}_{start}-{end}番_{suffix}.pdf"

    # 単語帳名_開始番号-終了番号_問題数_出題形式.pdf
    return f"{label}_{start}-{end}番_{count}問_{suffix}.pdf"


def format_pdf_title(series_label: str, pdf_type: str, start: int, end: int, count: int) -> str:
    """PDFのタイトル（メタデータ）をフォーマットする.

    Args:
        series_label: シリーズの表示名（例: "ターゲット1900" や "古文単語帳"）
        pdf_type: PDFタイプ（"answers", "quiz", "combined", "practice"）
        start: 開始インデックス
        end: 終了インデックス
        count: 問題数

    Returns:
        str: フォーマットされたPDFタイトル（拡張子なし）
        形式: 単語帳名_開始番号-終了番号_問題数_出題形式
    """
    label = _sanitize_component(series_label)

    # 出題形式の日本語表記
    suffix_map = {
        "combined": "問題解答",
        "quiz": "問題",
        "answers": "解答",
        "practice": "学習",
    }
    suffix = suffix_map.get(pdf_type, "問題解答")

    if pdf_type == "practice":
        # 学習モードは出題数の概念なし
        return f"{label}_{start}-{end}番_{suffix}"

    # 単語帳名_開始番号-終了番号_問題数_出題形式
    return f"{label}_{start}-{end}番_{count}問_{suffix}"


__all__ = [
    "format_filename",
    "format_pdf_title",
    "resolve_data_path",
]

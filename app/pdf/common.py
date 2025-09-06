"""PDF 共通ユーティリティ/定数。

- 英語版/古文版ジェネレーター間の依存を排除するため、
    共有の定数・型・ヘルパー関数のみをここに集約する。
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from math import ceil
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm

try:  # ReportLab 3.x/early 4.x 互換
    from reportlab.pdfbase import rl_config  # type: ignore
except Exception:  # pragma: no cover
    from reportlab import rl_config  # type: ignore
from reportlab.platypus import BaseDocTemplate, Frame, PageTemplate

from .font_config import get_font_name

# ====== 共有データ型 ======


@dataclass(frozen=True)
class PDFMetadata:
    title: str
    date_str: str
    subtitle: str | None = None
    note: str | None = None


# ====== 共有レイアウト/色 定数 ======

LAYOUT_CONFIG = {
    "margin": 6.0,  # mm に依存しないよう、各モジュールで mm を掛けて使わない設計にする場合は注意
}

# 直接値（pt）で管理（既存の generator と同値を採用）
MARGIN = 6  # mm を使用する実装側が変換するため、ここでは sentinel 的に残すわけにはいかない

# 既存実装は mm で扱っているため、定数は各ジェネレーターで mm を用いて求める。
# ここでは最終値（pt）を共有するよう、既存値を丸ごと移す。
# Layout constants (共通)
HEADER_H = 12 * mm
FOOTER_H = 5 * mm
PADDING_X = 4.0 * mm
# 縦方向の息継ぎを少し増やす（控えめなデザイン調整）
PADDING_Y = 4.0 * mm
GRID_GAP = 3 * mm
# 枠角をわずかにソフトに
CORNER_RADIUS = 0.8 * mm
MARGIN = 6 * mm

# 問題数（1ページあたり）は英語/古文で共通 20
ITEMS_PER_PAGE = 20

# Colors (共通)
LIGHT_BORDER = colors.Color(0.80, 0.80, 0.80)
DIVIDER_COLOR = colors.Color(0.80, 0.80, 0.80)
META_TEXT_COLOR = colors.Color(0.35, 0.4, 0.5)

# Answer area (共通)
ANSWER_LINES = 1
# 行間を微増（詰まり感の緩和）
ANSWER_LINE_SPACING = 6.5 * mm
ANSWER_LINE_MARGIN_TOP = 1.5 * mm
ANSWER_LINE_THICKNESS = 0.9
ANSWER_AREA_MIN_H = 9 * mm


# ====== 共有ヘルパー ======


def paginate_items(items: Sequence, per_page: int) -> list[list[object | None]]:
    """アイテムをページ単位に分割し、不足分を None で埋める。

    Args:
        items: 分割するアイテムのシーケンス
        per_page: 1ページあたりのアイテム数

    Returns:
        ページごとに分割されたアイテムリスト

    Note:
        リスト引数はハッシュ化できないため、@lru_cacheは使用しない。
        ページネーション処理自体は軽量なので直接実行する。
    """
    if per_page <= 0:
        raise ValueError("per_page must be positive")

    total = len(items)
    if total == 0:
        return [[None] * per_page]

    # メモリ効率を考慮した実装
    pages: list[list[object | None]] = []
    num_pages = (total + per_page - 1) // per_page

    for page_idx in range(num_pages):
        start_idx = page_idx * per_page
        end_idx = min(start_idx + per_page, total)

        # 現在のページのアイテムを取得
        page_items: list[object | None] = list(items[start_idx:end_idx])

        # 不足分をNoneで埋める
        page_items.extend([None] * (per_page - len(page_items)))
        pages.append(page_items)

    return pages


def doc_with_header_footer(
    out_path: Path,
    meta: PDFMetadata,
    total_pages: int | None = None,
) -> BaseDocTemplate:
    """ヘッダ/フッタ込みの BaseDocTemplate を作成（A4 縦、改良版）。

    Args:
        out_path: 出力ファイルパス
        meta: PDFメタデータ
        total_pages: 総ページ数（None の場合は動的に決定）

    Returns:
        設定済みのBaseDocumentTemplate
    """
    # ReportLab設定
    rl_config.ttfAsciiReadable = True

    doc = BaseDocTemplate(
        str(out_path),
        pagesize=A4,
        leftMargin=MARGIN,
        rightMargin=MARGIN,
        topMargin=MARGIN + HEADER_H,
        bottomMargin=MARGIN + FOOTER_H,
        title=meta.title,
        author="単語テスト生成ツール",
        creator="QuizApp PDF Generator",
        subject=meta.subtitle or "Quiz PDF",
    )

    width, height = A4

    def on_page(canvas, doc_) -> None:  # noqa: ANN001
        """ページ描画時のコールバック."""
        try:
            draw_header(canvas, width, height, meta)
            draw_footer(canvas, width, height, doc_.page, total_pages)
        except Exception as e:
            # ヘッダ/フッタ描画エラーでもPDF生成は継続
            import logging

            logging.getLogger(__name__).error(f"Error drawing page elements: {e}")

    # フレーム設定
    frame = Frame(
        doc.leftMargin,
        doc.bottomMargin,
        doc.width,
        doc.height,
        showBoundary=0,
        leftPadding=0,
        rightPadding=0,
        topPadding=0,
        bottomPadding=0,
    )
    doc.addPageTemplates([PageTemplate(id="Main", frames=[frame], onPage=on_page)])
    return doc


def draw_header(c, width: float, height: float, meta: PDFMetadata) -> None:  # noqa: ANN001
    """ヘッダを描画（エラーハンドリング強化版）."""
    try:
        # フォント取得と設定
        font_bold = get_font_name("bold")
        font_regular = get_font_name("regular")

        # タイトル描画
        # タイトルをわずかに大きくして視認性を向上
        c.setFont(font_bold, 12.5)
        c.setFillColor(colors.black)
        top = height - MARGIN - (4 * mm)
        c.drawString(MARGIN, top, meta.title or "無題")

        # 右端に範囲（サブタイトル）
        if meta.subtitle:
            c.setFont(font_regular, 9.2)
            c.setFillColor(META_TEXT_COLOR)
            c.drawRightString(width - MARGIN, top - 12 - 1.5, meta.subtitle)
            c.setFillColor(colors.black)

        # ヘッダー内の説明文（任意）
        if meta.note:
            sub_y = top - 12 - 1.5 if meta.subtitle else top - 12
            # 区切り線の少し上に収まるよう配置（必要ならクランプ）
            divider_y = height - (MARGIN + HEADER_H) + 1.2
            note_y = max(divider_y + 2.0, sub_y - 12)
            c.setFont(font_regular, 9.0)
            c.setFillColor(META_TEXT_COLOR)
            c.drawString(MARGIN, note_y, meta.note)
            c.setFillColor(colors.black)

        # 区切り線
        c.setStrokeColor(DIVIDER_COLOR)
        c.setLineWidth(0.45)
        divider_y = height - (MARGIN + HEADER_H) + 1.2
        c.line(MARGIN, divider_y, width - MARGIN, divider_y)
        c.setLineWidth(1)  # デフォルトに戻す

    except Exception as e:
        # ヘッダ描画エラーをログに記録（PDF生成は継続）
        import logging

        logging.getLogger(__name__).warning(f"Header drawing error: {e}")


def draw_footer(c, width: float, height: float, page: int, pages: int | None) -> None:  # noqa: ANN001
    """フッタを描画（エラーハンドリング強化版）."""
    try:
        font_regular = get_font_name("regular")
        c.setFont(font_regular, 8.8)
        c.setFillColor(META_TEXT_COLOR)
        footer_y = MARGIN + (FOOTER_H / 2) - 3

        # ページ番号の安全な表示
        if pages and pages > 0:
            c.drawRightString(width - MARGIN, footer_y, f"{page} / {pages}")
        else:
            c.drawRightString(width - MARGIN, footer_y, f"{page}")

        c.setFillColor(colors.black)  # デフォルトに戻す

    except Exception as e:
        # フッタ描画エラーをログに記録（PDF生成は継続）
        import logging

        logging.getLogger(__name__).warning(f"Footer drawing error: {e}")


def combined_on_page_factory(
    meta: PDFMetadata, items_count: int, items_per_page: int = ITEMS_PER_PAGE
) -> object:
    """問題/解答を同一 PDF に収録する際の on_page 関数ファクトリ（A4 縦、改良版）。

    Args:
        meta: PDFメタデータ
        items_count: 問題数
        items_per_page: 1ページあたりの問題数

    Returns:
        on_page関数
    """
    width, height = A4
    pages_quiz = max(ceil(items_count / items_per_page), 1) if items_count > 0 else 1

    def on_page(canvas, doc_) -> None:  # noqa: ANN001
        """ページ描画コールバック（エラーハンドリング付き）."""
        try:
            current_page = doc_.page

            if current_page <= pages_quiz:
                # 問題部分
                title = meta.title
                display_page = current_page
                total_for_section = pages_quiz
            else:
                # 解答部分
                title = f"{meta.title} 解答"
                display_page = current_page - pages_quiz
                total_for_section = pages_quiz

            # ヘッダ・フッタ描画
            draw_header(
                canvas,
                width,
                height,
                PDFMetadata(
                    title=title,
                    date_str=meta.date_str,
                    subtitle=meta.subtitle,
                    note=meta.note,
                ),
            )
            draw_footer(canvas, width, height, display_page, total_for_section)

        except Exception as e:
            # ページ描画エラーをログに記録
            import logging

            logging.getLogger(__name__).error(f"Combined PDF page drawing error: {e}")

    return on_page


__all__ = [
    "PDFMetadata",
    "HEADER_H",
    "FOOTER_H",
    "PADDING_X",
    "PADDING_Y",
    "GRID_GAP",
    "CORNER_RADIUS",
    "MARGIN",
    "ITEMS_PER_PAGE",
    "LIGHT_BORDER",
    "DIVIDER_COLOR",
    "META_TEXT_COLOR",
    "ANSWER_LINES",
    "ANSWER_LINE_SPACING",
    "ANSWER_LINE_MARGIN_TOP",
    "ANSWER_LINE_THICKNESS",
    "ANSWER_AREA_MIN_H",
    "paginate_items",
    "doc_with_header_footer",
    "draw_header",
    "draw_footer",
    "combined_on_page_factory",
]

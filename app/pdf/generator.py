"""PDF生成器"""

from __future__ import annotations

import html
import re
from collections.abc import Sequence
from functools import lru_cache
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm

try:
    from reportlab.pdfbase import rl_config  # type: ignore
except Exception:  # pragma: no cover
    from reportlab import rl_config  # type: ignore
from reportlab.platypus import (
    BaseDocTemplate,
    Flowable,
    Frame,
    PageBreak,
    PageTemplate,
    Paragraph,
)

from ..models import QuizItem
from .common import (
    ANSWER_AREA_MIN_H,
    ANSWER_LINE_MARGIN_TOP,
    ANSWER_LINE_SPACING,
    ANSWER_LINE_THICKNESS,
    ANSWER_LINES,
    CORNER_RADIUS,
    DIVIDER_COLOR,
    FOOTER_H,
    GRID_GAP,
    HEADER_H,
    ITEMS_PER_PAGE,
    LIGHT_BORDER,
    MARGIN,
    PADDING_X,
    PADDING_Y,
    PDFMetadata,
    combined_on_page_factory,
    doc_with_header_footer as _doc_with_header_footer,
    paginate_items,
)
from .font_config import get_font_name, get_latin_font_name

GRID_COLS = 2
HEADER_TITLE_OFFSET = 4 * mm

INVISIBLE_CHARS = frozenset({"\u200b", "\u200c", "\u200d", "\ufeff"})
NBSP_REPLACEMENT = {"\xa0": " "}
WHITESPACE_PATTERN = re.compile(r"\s{2,}")

FONT_SIZE_SEARCH_ITERATIONS = 8
FONT_LEADING_RATIO = 1.15
MIN_FONT_SIZE = 7.0
MAX_FONT_SIZE = 10.5

SYMBOL_FALLBACK_SET = frozenset("≒≈≤≥≠×÷±∞√∑∈∋⊆⊇⇒⇔→←↔°µ·•—–§¬※♯♪★☆✓✔✗✕†‡''″′…〜『』【】")

FONT_CACHE_SIZE = 256
TEXT_CACHE_SIZE = 512


@lru_cache(maxsize=TEXT_CACHE_SIZE)
def _sanitize_text(s: str) -> str:
    """テキストの不可視文字を除去し正規化する.

    Args:
        s: 処理対象のテキスト

    Returns:
        str: 正規化されたテキスト（不可視文字除去、空白正規化済み）
    """
    if not s:
        return s

    for char in INVISIBLE_CHARS:
        if char in s:
            s = s.replace(char, "")

    for old, new in NBSP_REPLACEMENT.items():
        if old in s:
            s = s.replace(old, new)

    s = WHITESPACE_PATTERN.sub(" ", s)
    return s.strip()


@lru_cache(maxsize=256)
def _apply_mixed_font(text: str, default_font: str, latin_font: str) -> str:
    """テキストのフォントをインラインで調整する.

    Args:
        text: 処理対象のテキスト
        default_font: デフォルトフォント名
        latin_font: ラテン文字用フォント名

    Returns:
        str: フォントタグで修飾されたテキスト（HTMLエスケープ済み）
    """
    if not text:
        return ""

    # ラテンフォントへフォールバックさせたい代表的な記号類（モジュール定数を使用）

    parts: list[str] = []
    buf: list[str] = []
    mode: str | None = None  # 'ascii' | 'default' | None

    def flush() -> None:
        nonlocal buf, mode
        if not buf:
            return
        seg = "".join(buf)
        if mode == "ascii":
            parts.append(f'<font name="{latin_font}">{html.escape(seg)}</font>')
        else:
            parts.append(html.escape(seg))
        buf = []

    for ch in text:
        # 記号フォールバック（非ASCIIでもラテンフォントで出したいもの）
        if ch in SYMBOL_FALLBACK_SET:
            flush()
            parts.append(f'<font name="{latin_font}">{html.escape(ch)}</font>')
            mode = None
            continue

        # ASCII 範囲
        if "\x20" <= ch <= "\x7e":
            if mode != "ascii":
                flush()
                mode = "ascii"
            buf.append(ch)
        else:
            if mode != "default":
                flush()
                mode = "default"
            buf.append(ch)

    flush()
    return "".join(parts)


# ====== セル描画クラス ======


class QuizCell:
    """PDF内でのクイズセル描画を管理する軽量クラス."""

    __slots__ = (
        "item",
        "is_answer",
        "font_regular",
        "latin_font",
        "width",
        "height",
        "_style_cache",
    )

    def __init__(
        self,
        item: QuizItem | None,
        is_answer: bool,
        font_regular: str,
        latin_font: str,
        width: float,
        height: float,
    ) -> None:
        self.item = item
        self.is_answer = is_answer
        self.font_regular = font_regular
        self.latin_font = latin_font
        self.width = width
        self.height = height
        self._style_cache: dict[str, ParagraphStyle] = {}

    def _get_paragraph_style(
        self, style_name: str, font_size: float, contains_non_ascii: bool = True
    ) -> ParagraphStyle:
        """段落スタイルをキャッシュ付きで取得."""
        cache_key = f"{style_name}_{font_size}_{contains_non_ascii}"

        if cache_key not in self._style_cache:
            self._style_cache[cache_key] = ParagraphStyle(
                style_name,
                fontName=self.font_regular,
                fontSize=font_size,
                leading=font_size * FONT_LEADING_RATIO,
                textColor=colors.black if style_name == "Prompt" else colors.HexColor(0x0D0D0D),
                alignment=TA_LEFT,
                wordWrap="CJK" if contains_non_ascii else "LTR",
                splitLongWords=0 if not contains_non_ascii else 1,
            )

        return self._style_cache[cache_key]

    def as_paragraph(self) -> Paragraph:
        """Tableからフックするための空Paragraphを返す."""
        return Paragraph(
            "",
            ParagraphStyle("Empty", fontName=self.font_regular, fontSize=1, leading=1),
        )

    def _draw_cell_border(self, canv, x: float, y: float) -> None:  # noqa: ANN001
        """セルの枠線を描画."""
        inset = GRID_GAP / 2
        cell_x, cell_y = x + inset, y + inset
        cell_w, cell_h = self.width - (inset * 2), self.height - (inset * 2)

        canv.setLineWidth(0.6)
        canv.setStrokeColor(LIGHT_BORDER)

        if CORNER_RADIUS > 0:
            canv.roundRect(cell_x, cell_y, cell_w, cell_h, CORNER_RADIUS, stroke=1, fill=0)
        else:
            canv.rect(cell_x, cell_y, cell_w, cell_h, stroke=1, fill=0)

    def _calculate_text_dimensions(self, x: float, y: float) -> tuple[float, float, float, float]:
        """テキスト描画エリアの寸法を計算."""
        text_x = x + PADDING_X
        # 問題文を 3mm 上に移動
        text_top = y + self.height - PADDING_Y - 4 + 3 * mm
        available_w = (x + self.width - PADDING_X) - text_x

        # 回答欄のための予約高を計算
        reserved_h = 0
        if not self.is_answer:
            line_based_h = (
                ANSWER_LINE_MARGIN_TOP + max(ANSWER_LINES - 1, 0) * ANSWER_LINE_SPACING + 1
            )
            reserved_h = max(ANSWER_AREA_MIN_H, line_based_h)

        text_bottom = y + PADDING_Y + reserved_h
        available_h = max((text_top - text_bottom), 6)

        return text_x, text_top, available_w, available_h

    def draw_cell(self, canv, x: float, y: float) -> None:  # noqa: ANN001
        """セル全体を描画."""
        self._draw_cell_border(canv, x, y)

        if not self.item:
            return

        text_x, text_top, available_w, available_h = self._calculate_text_dimensions(x, y)

        # プロンプト段落の準備と描画
        clean_prompt = _sanitize_text(self.item.prompt)
        pos = (self.item.meta or "").strip()
        pos_suffix = f"  [{pos}]" if pos else ""
        prompt_raw = f"{self.item.number}. {clean_prompt}{pos_suffix}"

        self._draw_prompt_text(canv, prompt_raw, text_x, text_top, available_w, available_h, y)

        # 解答PDFの場合の解答テキスト描画
        if self.is_answer:
            self._draw_answer_text(canv, text_x, available_w, y)
        else:
            self._draw_answer_lines(canv, x, y)

    def _draw_prompt_text(
        self,
        canv,  # noqa: ANN001
        prompt_raw: str,
        text_x: float,
        text_top: float,
        available_w: float,
        available_h: float,
        y: float,
    ) -> float:
        """プロンプトテキストを描画し、使用した高さを返す."""
        contains_non_ascii = bool(re.search(r"[^\x20-\x7E]", prompt_raw))
        prompt = _apply_mixed_font(prompt_raw, self.font_regular, self.latin_font)

        # フォントサイズ調整
        best_size = self._optimize_font_size(
            prompt, "Prompt", available_w, available_h, contains_non_ascii
        )
        style = self._get_paragraph_style("Prompt", best_size, contains_non_ascii)

        para = Paragraph(prompt, style)
        _, h = para.wrap(available_w, available_h)
        draw_y = text_top - h
        para.drawOn(canv, text_x, draw_y)
        return draw_y

    def _draw_answer_text(self, canv, text_x: float, available_w: float, y: float) -> None:  # noqa: ANN001
        """解答テキストを描画."""
        source_idx = getattr(self.item, "source_idx", None)
        idx_prefix = f"[{source_idx}] " if source_idx else ""
        ans_text_raw = f"{idx_prefix}{_sanitize_text(self.item.answer or '')}"
        ans_text = _apply_mixed_font(ans_text_raw, self.font_regular, self.latin_font)

        contains_non_ascii = bool(re.search(r"[^\x20-\x7E]", ans_text_raw))
        ans_style = self._get_paragraph_style("Ans", 10.0, contains_non_ascii)

        ans_para = Paragraph(ans_text, ans_style)
        ans_para.wrap(available_w, 50)  # サイズ計算のみ実行
        ans_para.drawOn(canv, text_x, y + PADDING_Y + 6)

    def _draw_answer_lines(self, canv, x: float, y: float) -> None:  # noqa: ANN001
        """解答線を描画."""
        line_start_x = x + PADDING_X
        line_end_x = x + self.width - PADDING_X
        line_y = y + PADDING_Y + ANSWER_LINE_MARGIN_TOP

        canv.setStrokeColor(DIVIDER_COLOR)
        canv.setLineWidth(ANSWER_LINE_THICKNESS)

        for i in range(ANSWER_LINES):
            current_y = line_y + i * ANSWER_LINE_SPACING
            canv.line(line_start_x, current_y, line_end_x, current_y)

    def _optimize_font_size(
        self,
        text: str,
        base_style_name: str,
        available_w: float,
        available_h: float,
        contains_non_ascii: bool = True,
    ) -> float:
        """二分探索でフォントサイズを調整."""

        def measure(font_size: float) -> float:
            style = self._get_paragraph_style(base_style_name, font_size, contains_non_ascii)
            p = Paragraph(text, style)
            return p.wrap(available_w, available_h)[1]

        # まず最大フォントサイズで収まる場合は即座に採用（高速化）
        if measure(MAX_FONT_SIZE) <= available_h:
            return MAX_FONT_SIZE

        lo, hi = MIN_FONT_SIZE, MAX_FONT_SIZE
        best = MIN_FONT_SIZE

        for _ in range(FONT_SIZE_SEARCH_ITERATIONS):
            mid = (lo + hi) / 2
            if measure(mid) <= available_h:
                best = mid
                lo = mid
            else:
                hi = mid

        return best


class GridPageFlowable(Flowable):
    """1ページ分のグリッド（問題/解答）を描画するFlowable。"""

    __slots__ = (
        "page_items",
        "is_answer",
        "font_regular",
        "_latin_font_regular",
        "width",
        "height",
    )

    def __init__(
        self,
        page_items: list[QuizItem | None],
        is_answer: bool,
        font_regular: str,
    ) -> None:
        super().__init__()
        self.page_items = page_items
        self.is_answer = is_answer
        self.font_regular = font_regular
        # ページ内で共有するラテンフォント名（Paragraph生成時の繰り返し問い合わせを回避）
        self._latin_font_regular = get_latin_font_name("regular")

    def wrap(self, availWidth: float, availHeight: float) -> tuple[float, float]:
        self.width = availWidth
        self.height = availHeight
        return availWidth, availHeight

    def draw(self) -> None:  # type: ignore[override]
        # Flowableの原点(0,0)から描く
        col_width = self.width / GRID_COLS
        rows = ITEMS_PER_PAGE // GRID_COLS
        row_height = self.height / rows

        # 各セルを個別描画
        for r in range(rows):
            for c in range(GRID_COLS):
                idx = r * GRID_COLS + c
                if idx < len(self.page_items):
                    item = self.page_items[idx]
                    cell = self._create_optimized_cell(item, col_width, row_height)
                    cx = c * col_width
                    cy = (rows - 1 - r) * row_height
                    cell.draw_cell(self.canv, cx, cy)

    def _create_optimized_cell(
        self, item: QuizItem | None, width: float, height: float
    ) -> QuizCell:
        """セルインスタンスを作成."""
        return QuizCell(
            item,
            is_answer=self.is_answer,
            font_regular=self.font_regular,
            latin_font=self._latin_font_regular,
            width=width,
            height=height,
        )


# ====== PDF生成関数 ======


def build_quiz_items_pdf(items: Sequence[QuizItem], out_path: Path, meta: PDFMetadata) -> None:
    """問題PDFを生成（Platypus/Flowableで安定レイアウト）。"""
    _build_pdf_with_flowables(items, out_path, meta, is_answer=False)


def build_answer_pdf(items: Sequence[QuizItem], out_path: Path, meta: PDFMetadata) -> None:
    """解答PDF（Platypus/Flowable）。"""
    _build_pdf_with_flowables(items, out_path, meta, is_answer=True)


def _build_pdf_with_flowables(
    items: Sequence[QuizItem], out_path: Path, meta: PDFMetadata, is_answer: bool
) -> None:
    """共通のPDF生成処理（Flowable使用）。"""
    font_regular = get_font_name("regular")
    per_page = ITEMS_PER_PAGE
    pages_data = paginate_items(items, per_page)
    total_pages = len(pages_data)
    doc = _doc_with_header_footer(out_path, meta, total_pages)

    story: list[object] = []
    for i, page_items in enumerate(pages_data):
        story.append(GridPageFlowable(page_items, is_answer=is_answer, font_regular=font_regular))
        if i < len(pages_data) - 1:
            story.append(PageBreak())

    doc.build(story)


def build_quiz_and_answers_pdf(
    items: Sequence[QuizItem],
    out_path: Path,
    meta: PDFMetadata,
) -> None:
    """1つのPDFに問題→解答の順で収録（新実装）。"""
    _build_combined(items, out_path, meta)


def _build_combined(items: Sequence[QuizItem], out_path: Path, meta: PDFMetadata) -> None:
    font_regular = get_font_name("regular")
    rl_config.ttfAsciiReadable = True
    doc = BaseDocTemplate(
        str(out_path),
        pagesize=A4,
        leftMargin=MARGIN,
        rightMargin=MARGIN,
        topMargin=MARGIN + HEADER_H,
        bottomMargin=MARGIN + FOOTER_H,
        title=f"{meta.title} + 解答",
    )
    quiz_pages = paginate_items(items, ITEMS_PER_PAGE)
    on_page = combined_on_page_factory(meta, items_count=len(items), items_per_page=ITEMS_PER_PAGE)

    frame = Frame(doc.leftMargin, doc.bottomMargin, doc.width, doc.height, showBoundary=0)
    doc.addPageTemplates([PageTemplate(id="Combined", frames=[frame], onPage=on_page)])

    # レイアウト寸法は GridPageFlowable 側で算出するためここでは不要

    story: list[object] = []

    # 問題ページ
    for page_items in quiz_pages:
        story.append(GridPageFlowable(page_items, is_answer=False, font_regular=font_regular))
        story.append(PageBreak())

    # 解答ページ（ページ数は問題と同数）
    ans_pages = quiz_pages
    for i, page_items in enumerate(ans_pages):
        story.append(GridPageFlowable(page_items, is_answer=True, font_regular=font_regular))
        if i < len(ans_pages) - 1:
            story.append(PageBreak())

    doc.build(story)

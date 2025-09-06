"""古文向けPDFジェネレーター（A4横・縦書きレイアウト）。

方針:
- 既存のヘッダ/フッタ描画は流用。
- A4を横向きに設定。
- グリッド/余白などは既存値を踏襲しつつ、セル内のプロンプトは縦書き描画。
- 回答欄は最小限の横罫線（横書き）で実装（要件外のため簡易）。
"""

from __future__ import annotations

import logging
from collections.abc import Sequence
from functools import lru_cache
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.units import mm
from reportlab.platypus import (
    BaseDocTemplate,
    Flowable,
    Frame,
    PageBreak,
    PageTemplate,
    Table,
    TableStyle,
)

from ..models import QuizItem
from .common import (
    ANSWER_AREA_MIN_H,
    ANSWER_LINE_MARGIN_TOP,
    ANSWER_LINE_SPACING,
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
    draw_footer as _draw_footer,
    draw_header as _draw_header,
    paginate_items as _paginate_items,
)
from .font_config import get_font_name

logger = logging.getLogger(__name__)

# 縦書き用文字置換表（読み取り専用）
VERTICAL_SUBSTITUTIONS = {
    "(": "︵",
    ")": "︶",
    "（": "︵",
    "）": "︶",
    "[": "﹇",
    "]": "﹈",
    "{": "︷",
    "}": "︸",
    "｛": "︷",
    "｝": "︸",
    "〔": "︹",
    "〕": "︺",
    "【": "︻",
    "】": "︼",
    "《": "︽",
    "》": "︾",
    "〈": "︿",
    "〉": "﹀",
    "「": "﹁",
    "」": "﹂",
    "『": "﹃",
    "』": "﹄",
}

# 縦書き括弧のセット（高速検索用）
VERTICAL_BRACKETS = frozenset({
    "︵",
    "︶",
    "︷",
    "︸",
    "︹",
    "︺",
    "︻",
    "︼",
    "︽",
    "︾",
    "︿",
    "﹀",
    "﹁",
    "﹂",
    "﹃",
    "﹄",
    "﹇",
    "﹈",
})

# 古文レイアウト定数
KOBUN_NUMBER_FONT_SIZE = 9.5
KOBUN_NUMBER_COLOR = colors.HexColor(0x444444)
KOBUN_NUMBER_Y_OFFSET = -1.5
KOBUN_PROMPT_RIGHT_INSET = 13
KOBUN_ANSWER_WRAP_EXTRA_GAP = 1.7

# キャッシュサイズ
VERTICAL_TEXT_CACHE_SIZE = 128


@lru_cache(maxsize=VERTICAL_TEXT_CACHE_SIZE)
def _convert_to_vertical_text(text: str) -> str:
    """テキストを縦書き用に変換."""
    if not text:
        return text

    try:
        return "".join(VERTICAL_SUBSTITUTIONS.get(ch, ch) for ch in text)
    except Exception as e:
        logger.warning(f"Vertical text conversion error: {e}, returning original text")
        return text


class KobunCell:
    """縦書きセル描画."""

    __slots__ = ("item", "is_answer", "font_regular", "width", "height", "display_number")

    def __init__(
        self,
        item: QuizItem | None,
        is_answer: bool,
        font_regular: str,
        width: float,
        height: float,
        display_number: int,
    ) -> None:
        self.item = item
        self.is_answer = is_answer
        self.font_regular = font_regular
        self.width = width
        self.height = height
        self.display_number = display_number

    def _draw_cell_border(self, canv, x: float, y: float) -> None:  # noqa: ANN001
        """セルの枠線を描画（エラーハンドリング付き）."""
        try:
            inset = GRID_GAP / 2
            cell_x, cell_y = x + inset, y + inset
            cell_w, cell_h = self.width - (inset * 2), self.height - (inset * 2)

            canv.setLineWidth(0.6)
            canv.setStrokeColor(LIGHT_BORDER)
            if CORNER_RADIUS > 0:
                canv.roundRect(cell_x, cell_y, cell_w, cell_h, CORNER_RADIUS, stroke=1, fill=0)
            else:
                canv.rect(cell_x, cell_y, cell_w, cell_h, stroke=1, fill=0)
        except Exception as e:
            logger.warning(f"Cell border drawing error: {e}")

    def _calculate_text_area(self, x: float, y: float) -> tuple[float, float, float, float]:
        """テキストエリアの寸法を計算."""
        text_x = x + PADDING_X
        # 問題文を 1mm 上に移動
        text_top = y + self.height - PADDING_Y - 4 + 1 * mm
        available_w = (x + self.width - PADDING_X) - text_x

        reserved_h = 0
        if not self.is_answer:
            line_based_h = (
                ANSWER_LINE_MARGIN_TOP + max(ANSWER_LINES - 1, 0) * ANSWER_LINE_SPACING + 1
            )
            reserved_h = max(ANSWER_AREA_MIN_H, line_based_h)

        text_bottom = y + PADDING_Y + reserved_h
        available_h = max((text_top - text_bottom), 6)
        return text_x, text_top, available_w, available_h

    def _draw_vertical_text(
        self,
        canv,  # noqa: ANN001
        text: str,
        right_x: float,
        y_top: float,
        max_h: float,
        max_w: float | None = None,
        start_shift_cols: int = 0,
        col_gap_extra: float = 0.0,
    ) -> None:
        """縦書きテキストを描画（改良版、エラーハンドリング付き）."""
        if not text:
            return

        try:
            # 括弧類は縦組用の表示形に置換
            text = _convert_to_vertical_text(text)

            # フォントサイズを高さ/幅の両制約に収まるよう探索
            leading_ratio = 1.18

            def fits(sz: float) -> tuple[bool, int, float]:
                step_local = sz * leading_ratio
                chars_per_col = max(int(max_h // step_local), 1)
                cols_needed = (len(text) + chars_per_col - 1) // chars_per_col
                col_advance = sz * 1.05 + col_gap_extra  # 列送り（文字幅 + 余白 + 追加ギャップ）
                total_w = cols_needed * col_advance
                ok_w = max_w is None or total_w <= max_w + 1e-6
                return ok_w, chars_per_col, col_advance

            lo, hi = 6.0, 12.0
            best = lo
            best_cpc = 1
            best_adv = lo * 1.05 + col_gap_extra

            for _ in range(9):
                mid = (lo + hi) / 2
                ok, cpc, adv = fits(mid)
                if ok:
                    best = mid
                    best_cpc = cpc
                    best_adv = adv
                    lo = mid
                else:
                    hi = mid

            # 描画実行
            self._render_vertical_text(
                canv,
                text,
                right_x,
                y_top,
                max_h,
                max_w,
                best,
                best_cpc,
                best_adv,
                leading_ratio,
                start_shift_cols,
            )

        except Exception as e:
            logger.warning(f"Vertical text drawing error: {e}")

    def _render_vertical_text(
        self,
        canv,  # noqa: ANN001
        text: str,
        right_x: float,
        y_top: float,
        max_h: float,
        max_w: float | None,
        font_size: float,
        chars_per_col: int,
        col_advance: float,
        leading_ratio: float,
        start_shift_cols: int,
    ) -> None:
        """縦書きテキストの実際のレンダリング処理."""
        try:
            step = font_size * leading_ratio

            canv.setFont(self.font_regular, font_size)
            canv.setFillColor(colors.black)

            # 描画（右端列から左へ）
            cur_x = right_x - (col_advance * max(start_shift_cols, 0))
            i = 0
            n = len(text)
            while i < n:
                seg = text[i : i + chars_per_col]
                cur_y = y_top - font_size
                k = 0
                while k < len(seg):
                    ch = seg[k]
                    # 算用数字（半角/全角）は横組で描画（縦中横風）
                    is_digit = ("0" <= ch <= "9") or ("０" <= ch <= "９")
                    if is_digit:
                        j = k
                        while j < len(seg):
                            ch2 = seg[j]
                            if ("0" <= ch2 <= "9") or ("０" <= ch2 <= "９"):
                                j += 1
                            else:
                                break
                        run = seg[k:j]
                        canv.saveState()
                        canv.translate(cur_x, cur_y)
                        canv.drawString(0, 0, run)
                        canv.restoreState()
                        cur_y -= step
                        k = j
                    else:
                        canv.drawString(cur_x, cur_y, ch)
                        next_ch = seg[k + 1] if (k + 1) < len(seg) else None
                        tighten = (ch in VERTICAL_BRACKETS) or (next_ch in VERTICAL_BRACKETS)
                        cur_y -= step * (0.82 if tighten else 1.0)
                        k += 1
                i += len(seg)
                cur_x -= col_advance
                if max_w is not None and (right_x - cur_x) > max_w + 1e-6:
                    break

        except Exception as e:
            logger.warning(f"Vertical text rendering error: {e}")

    def _draw_prompt(self, canv, x: float, y: float) -> None:  # noqa: ANN001
        if not self.item:
            return
        text_x, text_top, available_w, available_h = self._calculate_text_area(x, y)
        # 番号を右上に描画
        display_number = (
            self.display_number if len(str(self.display_number)) == 2 else f"0{self.display_number}"
        )
        canv.setFont(self.font_regular, KOBUN_NUMBER_FONT_SIZE)
        canv.setFillColor(KOBUN_NUMBER_COLOR)
        canv.drawRightString(
            text_x + available_w,
            text_top + 1 + KOBUN_NUMBER_Y_OFFSET,
            f"{display_number}",
        )

        # 品詞などのメタは軽微に（横書き、小さく）
        meta = (self.item.meta or "").strip()
        if meta:
            canv.setFont(self.font_regular, 8)
            canv.setFillColor(colors.HexColor(0x555555))
            canv.drawString(text_x, text_top + 1, f"[{meta}]")

        # プロンプト縦書き
        prompt = (self.item.prompt or "").strip()
        if self.is_answer:
            source_idx = getattr(self.item, "source_idx", None)
            idx_prefix = f"[{source_idx}] " if source_idx else ""
            prompt = f"{prompt}{idx_prefix}"
        # 文字数が多すぎる場合は適当にトリム
        if len(prompt) > 80:
            prompt = prompt[:80] + "…"
        self._draw_vertical_text(
            canv,
            prompt,
            text_x + available_w - KOBUN_PROMPT_RIGHT_INSET,
            text_top - 12,
            available_h - 4,
            max_w=available_w - KOBUN_PROMPT_RIGHT_INSET,
        )

        if self.is_answer:
            # 解答も縦書き（セル左側に配置）
            ans = f"{(self.item.answer or '').strip()}"
            self._draw_vertical_text(
                canv,
                ans,
                text_x + available_w - 6,
                text_top - 12,
                available_h - 4,
                max_w=available_w - 6,
                start_shift_cols=2,
                col_gap_extra=KOBUN_ANSWER_WRAP_EXTRA_GAP,
            )

    def _draw_answer_lines(self, canv, x: float, y: float) -> None:  # noqa: ANN001
        line_start_x = x + PADDING_X
        line_end_x = x + self.width - PADDING_X
        line_y = y + PADDING_Y + ANSWER_LINE_MARGIN_TOP

        canv.setStrokeColor(DIVIDER_COLOR)
        canv.setLineWidth(0.8)
        for i in range(ANSWER_LINES):
            canv.line(
                line_start_x,
                line_y + i * ANSWER_LINE_SPACING,
                line_end_x,
                line_y + i * ANSWER_LINE_SPACING,
            )

    def draw_cell(self, canv, x: float, y: float) -> None:  # noqa: ANN001
        self._draw_cell_border(canv, x, y)
        if not self.item:
            return
        self._draw_prompt(canv, x, y)


KOBUN_GRID_COLS = 10  # 横10列（縦2行で20問/ページ）


class KobunGridPageFlowable(Flowable):
    def __init__(
        self,
        page_items: list[QuizItem | None],
        is_answer: bool,
        font_regular: str,
        page_offset: int = 0,
    ) -> None:
        super().__init__()
        self.page_items = page_items
        self.is_answer = is_answer
        self.font_regular = font_regular
        self.page_offset = page_offset

    def wrap(self, availWidth: float, availHeight: float) -> tuple[float, float]:
        self.width = availWidth
        self.height = availHeight
        return availWidth, availHeight

    def draw(self) -> None:  # type: ignore[override]
        col_width = self.width / KOBUN_GRID_COLS
        rows = ITEMS_PER_PAGE // KOBUN_GRID_COLS
        row_height = self.height / rows

        data = [["" for _ in range(KOBUN_GRID_COLS)] for _ in range(rows)]
        table = Table(
            data,
            colWidths=[col_width] * KOBUN_GRID_COLS,
            rowHeights=[row_height] * rows,
        )
        table.setStyle(
            TableStyle([
                ("LEFTPADDING", (0, 0), (-1, -1), 0),
                ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                ("TOPPADDING", (0, 0), (-1, -1), 0),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
            ])
        )
        table.wrapOn(self.canv, self.width, self.height)
        table.drawOn(self.canv, 0, 0)

        for r in range(rows):
            for c in range(KOBUN_GRID_COLS):
                # 縦方向優先: 右列から順に、上(奇数)→下(偶数)となるようインデックスを割当
                # 右からの列序数 k（0..9）
                k = KOBUN_GRID_COLS - 1 - c
                idx = 2 * k + r  # 上段=偶数index(0-based)、下段=奇数index
                item = self.page_items[idx] if idx < len(self.page_items) else None
                # 表示番号は1始まりで idx に基づく（1,3,5... / 2,4,6...）
                disp_num = self.page_offset + idx + 1
                cell = KobunCell(
                    item,
                    is_answer=self.is_answer,
                    font_regular=self.font_regular,
                    width=col_width,
                    height=row_height,
                    display_number=disp_num,
                )
                cx = c * col_width
                cy = (rows - 1 - r) * row_height
                cell.draw_cell(self.canv, cx, cy)


def _doc_kobun(
    out_path: Path, meta: PDFMetadata, total_pages: int | None = None
) -> BaseDocTemplate:
    doc = BaseDocTemplate(
        str(out_path),
        pagesize=landscape(A4),
        leftMargin=MARGIN,
        rightMargin=MARGIN,
        topMargin=MARGIN + HEADER_H,
        bottomMargin=MARGIN + FOOTER_H,
        title=meta.title,
        author="単語テスト生成ツール",
    )
    width, height = landscape(A4)

    def on_page(canvas, doc_) -> None:  # noqa: ANN001
        _draw_header(canvas, width, height, meta)
        _draw_footer(canvas, width, height, doc_.page, total_pages)

    frame = Frame(doc.leftMargin, doc.bottomMargin, doc.width, doc.height, showBoundary=0)
    doc.addPageTemplates([PageTemplate(id="KobunMain", frames=[frame], onPage=on_page)])
    return doc


def build_quiz_items_pdf_kobun(
    items: Sequence[QuizItem], out_path: Path, meta: PDFMetadata
) -> None:
    font_regular = get_font_name("regular")
    pages_data = _paginate_items(items, ITEMS_PER_PAGE)
    total_pages = len(pages_data)
    doc = _doc_kobun(out_path, meta, total_pages)

    story: list[object] = []
    for i, page_items in enumerate(pages_data):
        offset = i * ITEMS_PER_PAGE
        story.append(
            KobunGridPageFlowable(
                page_items, is_answer=False, font_regular=font_regular, page_offset=offset
            )
        )
        if i < len(pages_data) - 1:
            story.append(PageBreak())
    doc.build(story)


def build_answer_pdf_kobun(items: Sequence[QuizItem], out_path: Path, meta: PDFMetadata) -> None:
    font_regular = get_font_name("regular")
    pages_data = _paginate_items(items, ITEMS_PER_PAGE)
    total_pages = len(pages_data)
    doc = _doc_kobun(out_path, meta, total_pages)

    story: list[object] = []
    for i, page_items in enumerate(pages_data):
        offset = i * ITEMS_PER_PAGE
        story.append(
            KobunGridPageFlowable(
                page_items, is_answer=True, font_regular=font_regular, page_offset=offset
            )
        )
        if i < len(pages_data) - 1:
            story.append(PageBreak())
    doc.build(story)


def build_quiz_and_answers_pdf_kobun(
    items: Sequence[QuizItem], out_path: Path, meta: PDFMetadata
) -> None:
    font_regular = get_font_name("regular")
    doc = BaseDocTemplate(
        str(out_path),
        pagesize=landscape(A4),
        leftMargin=MARGIN,
        rightMargin=MARGIN,
        topMargin=MARGIN + HEADER_H,
        bottomMargin=MARGIN + FOOTER_H,
        title=f"{meta.title} + 解答",
    )
    width, height = landscape(A4)
    quiz_pages = _paginate_items(items, ITEMS_PER_PAGE)
    pages_quiz = len(quiz_pages) if items else 1

    def on_page(canvas, doc_) -> None:  # noqa: ANN001
        current_page = doc_.page
        if current_page <= pages_quiz:
            title = meta.title
            display_page = current_page
            total_for_section = pages_quiz
        else:
            title = f"{meta.title} 解答"
            display_page = current_page - pages_quiz
            total_for_section = pages_quiz
        _draw_header(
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
        _draw_footer(canvas, width, height, display_page, total_for_section)

    frame = Frame(
        MARGIN,
        MARGIN + FOOTER_H,
        width - 2 * MARGIN,
        height - (HEADER_H + FOOTER_H + 2 * MARGIN),
        showBoundary=0,
    )
    doc.addPageTemplates([PageTemplate(id="KobunCombined", frames=[frame], onPage=on_page)])

    story: list[object] = []
    for i, page_items in enumerate(quiz_pages):
        offset = i * ITEMS_PER_PAGE
        story.append(
            KobunGridPageFlowable(
                page_items, is_answer=False, font_regular=font_regular, page_offset=offset
            )
        )
        story.append(PageBreak())
    ans_pages = quiz_pages
    for i, page_items in enumerate(ans_pages):
        offset = i * ITEMS_PER_PAGE
        story.append(
            KobunGridPageFlowable(
                page_items, is_answer=True, font_regular=font_regular, page_offset=offset
            )
        )
        if i < len(ans_pages) - 1:
            story.append(PageBreak())
    doc.build(story)

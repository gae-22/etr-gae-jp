"""学習モード（書き取り練習）PDFジェネレーター。

要件:
- A4 縦/1ページ20行
- 左側は縦配置で「番号+英単語」を上段、その下に「意味」を配置
- 右側は書き込み用の広い空欄（枠のみ・横線なし）

既存のヘッダ/フッタやフォント解決は共通ユーティリティを使用。
"""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.platypus import BaseDocTemplate, Flowable, Frame, PageBreak, PageTemplate

from ..models import QuizItem
from .common import (
    FOOTER_H,
    HEADER_H,
    ITEMS_PER_PAGE,
    MARGIN,
    PDFMetadata,
    doc_with_header_footer,
    paginate_items,
)
from .font_config import get_font_name, get_latin_font_name
from .generator import SYMBOL_FALLBACK_SET


class PracticeRow(Flowable):
    """1行分の書き取り行を描画するFlowable。"""

    def __init__(self, item: QuizItem, font_regular: str, latin_font: str) -> None:
        super().__init__()
        self.item = item
        self.font_regular = font_regular
        self.latin_font = latin_font

    def wrap(self, availWidth: float, availHeight: float) -> tuple[float, float]:
        self.width = availWidth
        # 行高はフレーム側で分割するため、ここでは与えられた高さをそのまま返す
        return availWidth, availHeight

    def draw(self) -> None:  # type: ignore[override]
        c = self.canv
        w, h = self.width, self.height

        # 左右の比率: 左 30%（テキスト）、右 70%（空欄）
        left_w = w * 0.30
        right_w = w - left_w

        # 左側テキスト（縦配置: 上段=番号+英単語, 下段=意味）
        c.setFillColor(colors.black)
        text_left = 2.5 * mm

        word = (self.item.prompt or "").strip()
        meaning = (self.item.answer or "").strip()
        number = self.item.number

        top_text = f"{number}. {word}" if word else (str(number) if number else "")
        bottom_text = meaning

        max_text_w = left_w - 4 * mm

        # 幅超過時の安全トリム
        top_size = 11
        while (
            c.stringWidth(top_text, self.font_regular, top_size) > max_text_w and len(top_text) > 3
        ):
            top_text = top_text[:-2] + "…"

        bottom_size = 9
        while (
            c.stringWidth(bottom_text, self.font_regular, bottom_size) > max_text_w
            and len(bottom_text) > 3
        ):
            bottom_text = bottom_text[:-2] + "…"

        # 混在フォント（ASCII/記号はラテン、それ以外は日本語）
        def _segments(t: str) -> list[tuple[str, str]]:
            segs: list[tuple[str, str]] = []
            if not t:
                return segs

            buf: list[str] = []
            mode: str | None = None  # 'latin' | 'cjk'

            def flush() -> None:
                nonlocal buf, mode
                if not buf:
                    return
                font = self.latin_font if mode == "latin" else self.font_regular
                segs.append(("".join(buf), font))
                buf = []

            for ch in t:
                is_ascii = ("\x20" <= ch <= "\x7e") or (ch in SYMBOL_FALLBACK_SET)
                new_mode = "latin" if is_ascii else "cjk"
                if new_mode != mode:
                    flush()
                    mode = new_mode
                buf.append(ch)
            flush()
            return segs

        # 上段（英単語）
        x = text_left
        baseline_top = h * 0.66
        for seg, font in _segments(top_text):
            c.setFont(font, top_size)
            c.drawString(x, baseline_top, seg)
            x += c.stringWidth(seg, font, top_size)

        # 下段（意味）
        x = text_left
        baseline_bottom = baseline_top - 12
        for seg, font in _segments(bottom_text):
            c.setFont(font, bottom_size)
            c.drawString(x, baseline_bottom, seg)
            x += c.stringWidth(seg, font, bottom_size)

        # 右側: 書き込み用の枠のみ（横線なし）
        c.saveState()
        c.translate(left_w, 0)
        c.setStrokeColor(colors.Color(0.8, 0.82, 0.86))
        c.setLineWidth(0.6)
        c.roundRect(
            1.2 * mm,
            1.2 * mm,
            right_w - 2.4 * mm,
            h - 2.4 * mm,
            1.5 * mm,
            1,
            0,
        )
        c.restoreState()


def build_practice_pdf(items: Sequence[QuizItem], out_path: Path, meta: PDFMetadata) -> None:
    """学習モードPDFを生成（A4縦、20行/頁）。"""
    # ドキュメントとフレーム設定
    doc: BaseDocTemplate = doc_with_header_footer(out_path, meta, None)
    frame = Frame(doc.leftMargin, doc.bottomMargin, doc.width, doc.height, showBoundary=0)
    doc.addPageTemplates([PageTemplate(id="Practice", frames=[frame])])

    font_regular = get_font_name("regular")
    latin_font = get_latin_font_name("regular")

    # 1ページ20行に分割
    pages = paginate_items(list(items), ITEMS_PER_PAGE)

    story: list[object] = []
    # 各ページ: フレーム全高を20で割って行Flowableの高さに
    page_height = A4[1] - (MARGIN * 2 + HEADER_H + FOOTER_H)
    row_h = page_height / ITEMS_PER_PAGE

    for p_idx, page_items in enumerate(pages):
        # 各行を描画
        for it in page_items:
            if it is None:
                # 空行
                spacer = PracticeRow(
                    QuizItem(number=0, prompt="", answer_placeholder="", meta=None, answer=""),
                    font_regular,
                    latin_font,
                )
                story.append(_FixedHeightWrapper(spacer, row_h))
            else:
                row = PracticeRow(it, font_regular, latin_font)
                story.append(_FixedHeightWrapper(row, row_h))
        if p_idx < len(pages) - 1:
            story.append(PageBreak())

    doc.build(story)


class _FixedHeightWrapper(Flowable):
    """指定高さで子Flowableを描く簡易ラッパー。"""

    def __init__(self, inner: Flowable, height: float) -> None:
        super().__init__()
        self.inner = inner
        self._h = height

    def wrap(self, availWidth: float, availHeight: float) -> tuple[float, float]:
        self.width = availWidth
        return availWidth, self._h

    def draw(self) -> None:  # type: ignore[override]
        self.inner.width = self.width
        self.inner.height = self._h
        self.inner.canv = self.canv
        self.inner.draw()


__all__ = ["build_practice_pdf"]

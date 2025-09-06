"""PDF生成サービスの実装.

科目(subject)に応じたPDFビルダーを戦略表で切り替えることで
分岐の重複を排除し、可読性・保守性を向上する。
"""

from __future__ import annotations

import os
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Any, BinaryIO

from ..core.exceptions import PDFGenerationError
from ..core.monitoring import metrics
from ..models import QuizItem
from ..pdf import PDFMetadata, get_builder
from .slack_service import slack_service


@dataclass(frozen=True)
class PDFRequest:
    """PDF生成リクエストデータ"""

    items: list[QuizItem]
    pdf_type: str
    metadata: PDFMetadata
    direction: str | None = None
    subject: str | None = None
    database_name: str | None = None
    user_info: dict[str, Any] | None = None
    start_index: int | None = None
    end_index: int | None = None
    filename: str | None = None


BuilderFn = Callable[[Sequence[QuizItem], Path, PDFMetadata], None]


class PDFService:
    """PDF生成サービス"""

    def generate_pdf(self, request: PDFRequest) -> bytes:
        """PDFを生成してバイナリデータとして返す。

        Args:
            request: PDF生成リクエスト

        Returns:
            bytes: 生成されたPDFのバイナリデータ

        Raises:
            PDFGenerationError: PDF生成に失敗した場合
        """
        try:
            design = self._resolve_design(request.subject)
            builder = get_builder(design, request.pdf_type)
            pdf_data = self._generate_with_builder_optimized(
                builder, request.items, request.metadata
            )

            # PDF生成成功時にSlack通知を送信
            self._send_notification(request)

            return pdf_data
        except Exception as e:
            raise PDFGenerationError(f"PDF generation failed: {e}") from e

    def _send_notification(self, request: PDFRequest) -> None:
        """PDF生成完了の通知を送信する

        Args:
            request: PDF生成リクエスト
        """
        try:
            slack_service.notify_pdf_created(
                pdf_type=request.pdf_type,
                subject=request.subject,
                item_count=len(request.items),
                direction=request.direction,
                database_name=request.database_name,
                user_info=request.user_info,
                start_index=request.start_index,
                end_index=request.end_index,
                filename=request.filename,
            )
        except Exception as e:
            # 通知送信失敗は非致命的エラーとしてログに記録
            import logging

            logger = logging.getLogger(__name__)
            logger.error(f"Failed to send notification: {e}")

    def _generate_with_builder_optimized(
        self,
        builder: BuilderFn,
        items: Sequence[QuizItem],
        metadata: PDFMetadata,
    ) -> bytes:
        """ビルダー実行。

        Args:
            builder: PDFビルダー関数
            items: クイズアイテムのシーケンス
            metadata: PDFメタデータ

        Returns:
            bytes: 生成されたPDFのバイナリデータ
        """
        with NamedTemporaryFile(suffix=".pdf", delete=False) as tmp:
            tmp_path = Path(tmp.name)

        try:
            import time

            t0 = time.perf_counter()
            builder(items, tmp_path, metadata)
            elapsed = time.perf_counter() - t0
            metrics.record_pdf_generation(elapsed)
            with tmp_path.open("rb") as f:
                return f.read()
        finally:
            if tmp_path.exists():
                os.unlink(tmp_path)

    def _generate_with_builder(
        self,
        builder: BuilderFn,
        items: Sequence[QuizItem],
        buffer: BinaryIO,
        metadata: PDFMetadata,
    ) -> None:
        """旧方式のビルダー実行（後方互換性のため保持）。

        Args:
            builder: PDFビルダー関数
            items: クイズアイテムのシーケンス
            buffer: 出力バッファ
            metadata: PDFメタデータ
        """
        with NamedTemporaryFile(suffix=".pdf") as tmp:
            builder(items, Path(tmp.name), metadata)
            tmp.seek(0)
            buffer.write(tmp.read())

    @staticmethod
    def _resolve_design(subject: str | None) -> str:
        """科目からデザインを決定する。

        Args:
            subject: 科目名

        Returns:
            str: デザイン名
        """
        subj = (subject or "").strip()
        return "kobun" if subj == "古文" else "default"

    @staticmethod
    def _select_builder(design: str, pdf_type: str) -> BuilderFn:
        """ビルダーを選択する（廃止予定）。

        Args:
            design: デザイン名
            pdf_type: PDFタイプ

        Returns:
            BuilderFn: ビルダー関数
        """
        return get_builder(design, pdf_type)


pdf_service = PDFService()


__all__ = ["PDFRequest", "PDFService", "pdf_service"]

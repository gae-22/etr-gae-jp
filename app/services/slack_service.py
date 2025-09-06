"""Slack通知サービスの実装."""

from __future__ import annotations

import logging
from datetime import datetime
from typing import Any

from slack_sdk import WebClient
from slack_sdk.errors import SlackApiError

from ..core.config import get_app_config
from ..services.data_service import get_display_name

logger = logging.getLogger(__name__)


class SlackNotificationService:
    """Slack通知サービス"""

    def __init__(self) -> None:
        """初期化処理"""
        self.config = get_app_config().slack
        self._client: WebClient | None = None

    @property
    def client(self) -> WebClient | None:
        """Slack Webクライアントを取得する（遅延初期化）"""
        if not self.config.is_enabled:
            return None

        if self._client is None:
            # Bot Token を優先、なければ User Token を使用
            token = self.config.bot_user_oauth_token or self.config.user_oauth_token
            if token:
                self._client = WebClient(token=token)

        return self._client

    def notify_pdf_created(
        self,
        pdf_type: str,
        subject: str | None,
        item_count: int,
        direction: str | None = None,
        database_name: str | None = None,
        user_info: dict[str, Any] | None = None,
        start_index: int | None = None,
        end_index: int | None = None,
        filename: str | None = None,
    ) -> None:
        """PDF作成完了をSlackに通知する

        Args:
            pdf_type: PDFタイプ（test, practice等）
            subject: 科目名
            item_count: 問題数
            direction: 出題方向（ja|en|mix）
            database_name: データベース名
            user_info: ユーザー情報（IP、User-Agent等）
            start_index: 開始番号
            end_index: 終了番号
            filename: 生成されたファイル名
        """
        if not self.config.is_enabled or not self.client:
            logger.debug("Slack notification is disabled or not configured")
            return

        try:
            message = self._build_pdf_message(
                pdf_type,
                subject,
                item_count,
                direction,
                database_name,
                user_info,
                start_index,
                end_index,
                filename,
            )

            self.client.chat_postMessage(
                channel=self.config.channel_id,
                text=message["text"],
                blocks=message.get("blocks"),
            )

            logger.info(f"Slack notification sent: PDF created ({pdf_type})")

        except SlackApiError as e:
            logger.error(f"Failed to send Slack notification: {e.response['error']}")
            # Slack通知失敗は非致命的エラーとしてログのみ記録
        except Exception as e:
            logger.error(f"Unexpected error in Slack notification: {e}")

    def _build_pdf_message(
        self,
        pdf_type: str,
        subject: str | None,
        item_count: int,
        direction: str | None,
        database_name: str | None,
        user_info: dict[str, Any] | None,
        start_index: int | None = None,
        end_index: int | None = None,
        filename: str | None = None,
    ) -> dict[str, Any]:
        """PDF作成通知メッセージを構築する

        Args:
            pdf_type: PDFタイプ
            subject: 科目名
            item_count: 問題数
            database_name: データベース名
            user_info: ユーザー情報
            start_index: 開始番号
            end_index: 終了番号
            filename: ファイル名

        Returns:
            dict: Slack投稿用メッセージ
        """
        # 基本情報
        mode_ja = self._translate_direction(subject, direction)
        display_name = get_display_name(database_name) if database_name else None
        made_time = datetime.now().strftime("%m-%d %H:%M:%S")

        # 範囲情報
        range_text = (
            f"{start_index}-{end_index}番 "
            if start_index is not None and end_index is not None
            else ""
        )

        # 詳細行（範囲/問数/モード）
        details = f"{display_name or database_name or '不明'} {range_text}{item_count}問"
        if mode_ja:
            details = f"{details} | {mode_ja}"

        # Block Kit
        blocks: list[dict[str, Any]] = []
        blocks.append({"type": "divider"})

        # ヘッダー
        title = f"{display_name or database_name or '不明'}"
        blocks.append({
            "type": "header",
            "text": {"type": "plain_text", "text": f"📄 {title}", "emoji": True},
        })

        # タイトル + フィールド
        fields_md: list[str] = []

        # 2列フィールド想定
        ip = user_info.get("ip") if user_info else None
        fields_md.append(f"*時刻*\t\t{made_time}")
        fields_md.append(f"*モード*\t{mode_ja or '—'}")
        fields_md.append(f"*範囲*\t\t{(range_text.strip() or '—')} {item_count}問")
        fields_md.append(f"*作成元*\t{'tkg' if str(ip) == '210.149.174.166' else ip}")

        blocks.append({
            "type": "section",
            "fields": [{"type": "mrkdwn", "text": f} for f in fields_md],
        })

        return {"text": "", "blocks": blocks}

    def _translate_pdf_type(self, pdf_type: str) -> str:
        """PDFタイプを日本語に変換する（ファイル名と同じ形式）

        Args:
            pdf_type: PDFタイプ

        Returns:
            str: 日本語のPDFタイプ
        """
        # ファイル名で使用している翻訳と同じものを使用
        translations = {
            "combined": "問題解答",
            "quiz": "問題",
            "answers": "解答",
            "practice": "学習",
            "test": "問題",  # testもquizと同じ扱い
        }
        return translations.get(pdf_type.lower(), "問題解答")

    def _translate_direction(self, subject: str | None, direction: str | None) -> str:
        """出題方向を日本語に変換（和訳/英訳/混合）。

        Args:
            direction: ja|en|mix など（None可）

        Returns:
            str: 日本語表記（不明または未指定は空文字）
        """
        if not direction:
            return ""
        if subject not in ["英語", "英検", "古文"]:
            return ""
        m = {
            "ja": "現代語訳 (古→現)" if subject == "古文" else "和訳 (英→日)",  # 英→日
            "en": "古文語訳 (現→古)" if subject == "古文" else "英訳 (和→英)",  # 日→英
            "mix": "混合 (古↔︎現)" if subject == "古文" else "混合 (英↔︎日)",
        }
        key = str(direction).lower()
        return m.get(key, "")


# シングルトンインスタンス
slack_service = SlackNotificationService()

__all__ = ["SlackNotificationService", "slack_service"]

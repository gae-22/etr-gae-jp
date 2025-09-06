"""本番品質のログ設定"""

from __future__ import annotations

import logging
import logging.handlers
import os
import sys
from pathlib import Path
from typing import Any


class SecurityFilter(logging.Filter):
    """セキュリティ情報をマスクするフィルター"""

    SENSITIVE_PATTERNS = [
        r'password["\s]*[:=]["\s]*([^";\s]+)',
        r'token["\s]*[:=]["\s]*([^";\s]+)',
        r'key["\s]*[:=]["\s]*([^";\s]+)',
        r'secret["\s]*[:=]["\s]*([^";\s]+)',
    ]

    def filter(self, record: logging.LogRecord) -> bool:
        if hasattr(record, "msg") and isinstance(record.msg, str):
            import re

            msg = record.msg
            for pattern in self.SENSITIVE_PATTERNS:
                msg = re.sub(pattern, r"\1=***REDACTED***", msg, flags=re.IGNORECASE)
            record.msg = msg
        return True


class JSONFormatter(logging.Formatter):
    """構造化ログ用のJSONフォーマッター"""

    def format(self, record: logging.LogRecord) -> str:
        import json
        import traceback

        log_obj = {
            "timestamp": self.formatTime(record),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
            "module": record.module,
            "function": record.funcName,
            "line": record.lineno,
        }

        # リクエスト情報の追加（Flaskコンテキスト内の場合）
        try:
            from flask import g, request

            if request:
                log_obj.update({
                    "request_id": getattr(g, "request_id", None),
                    "url": request.url,
                    "method": request.method,
                    "user_agent": request.headers.get("User-Agent"),
                    "ip_address": request.remote_addr,
                })
        except (ImportError, RuntimeError):
            # Flask コンテキスト外またはFlask未インストール
            pass

        # 例外情報の追加
        if record.exc_info:
            log_obj["exception"] = {
                "type": record.exc_info[0].__name__ if record.exc_info[0] else None,
                "message": str(record.exc_info[1]) if record.exc_info[1] else None,
                "traceback": traceback.format_exception(*record.exc_info),
            }

        return json.dumps(log_obj, ensure_ascii=False, default=str)


class NoiseFilter(logging.Filter):
    """雑音ログ（開発時の無害なエラーなど）を抑制するフィルター。

    例: HTTPポートに対するTLSハンドシェイクに起因する Werkzeug の
    "code 400, message Bad request version" ログなど。
    環境変数 SUPPRESS_NOISE_LOGS=1 のときのみ有効（既定で有効）。
    """

    def __init__(self) -> None:
        super().__init__(name="noise-filter")
        self.enabled = os.getenv("SUPPRESS_NOISE_LOGS", "1") == "1"

    def filter(self, record: logging.LogRecord) -> bool:  # noqa: D401
        if not self.enabled:
            return True

        try:
            msg = record.getMessage()
        except Exception:
            msg = str(record.msg)

        # 将来のメッセージ変化や他の同系統メッセージも含めて一括で判定
        noise_phrases = (
            "Bad request version",
            "Bad request syntax",
            "Bad HTTP/0.9 request type",
            "Invalid HTTP request received",
            "SSL handshake failed",
        )

        is_werkzeug = record.name.startswith("werkzeug")
        suppress = is_werkzeug and any(phrase in msg for phrase in noise_phrases)

        # True を返すと「出力を許可」、False で「抑制」
        return not suppress


def setup_logging(
    level: str = "INFO",
    log_dir: str | Path | None = None,
    enable_json: bool = False,
    enable_file_logging: bool = True,
    max_bytes: int = 10 * 1024 * 1024,  # 10MB
    backup_count: int = 5,
) -> None:
    """本番グレードのログ設定を初期化"""

    # ログレベル設定
    numeric_level = getattr(logging, level.upper(), logging.INFO)

    # ルートロガー設定
    root_logger = logging.getLogger()
    root_logger.setLevel(numeric_level)

    # 既存ハンドラーをクリア
    for handler in root_logger.handlers[:]:
        root_logger.removeHandler(handler)

    # フォーマッター設定
    if enable_json:
        formatter = JSONFormatter()
    else:
        formatter = logging.Formatter(
            "%(asctime)s - %(name)s - %(levelname)s - [%(filename)s:%(lineno)d] - %(message)s",
            datefmt="%Y-%m-%d %H:%M:%S",
        )

    # コンソールハンドラー
    console_handler = logging.StreamHandler(sys.stdout)
    console_handler.setLevel(numeric_level)
    console_handler.setFormatter(formatter)
    console_handler.addFilter(SecurityFilter())
    console_handler.addFilter(NoiseFilter())
    root_logger.addHandler(console_handler)

    # ファイルログハンドラー（本番環境用）
    if enable_file_logging and log_dir:
        log_path = Path(log_dir)
        log_path.mkdir(parents=True, exist_ok=True)

        # アプリケーションログ
        app_log_file = log_path / "app.log"
        app_handler = logging.handlers.RotatingFileHandler(
            app_log_file, maxBytes=max_bytes, backupCount=backup_count, encoding="utf-8"
        )
        app_handler.setLevel(numeric_level)
        app_handler.setFormatter(formatter)
        app_handler.addFilter(SecurityFilter())
        app_handler.addFilter(NoiseFilter())
        root_logger.addHandler(app_handler)

        # エラーログ（ERROR以上のみ）
        error_log_file = log_path / "error.log"
        error_handler = logging.handlers.RotatingFileHandler(
            error_log_file, maxBytes=max_bytes, backupCount=backup_count, encoding="utf-8"
        )
        error_handler.setLevel(logging.ERROR)
        error_handler.setFormatter(formatter)
        error_handler.addFilter(SecurityFilter())
        error_handler.addFilter(NoiseFilter())
        root_logger.addHandler(error_handler)

        # 専用: PDF 監査用ロガー（audit.pdf） -> logs/pdf.log
        pdf_log_file = log_path / "pdf.log"
        pdf_handler = logging.handlers.RotatingFileHandler(
            pdf_log_file, maxBytes=max_bytes, backupCount=backup_count, encoding="utf-8"
        )
        pdf_handler.setLevel(logging.INFO)
        pdf_handler.setFormatter(formatter)
        pdf_handler.addFilter(SecurityFilter())
        pdf_handler.addFilter(NoiseFilter())

        audit_logger = logging.getLogger("audit.pdf")
        audit_logger.setLevel(logging.INFO)
        # 専用ファイルのみに出力（親へ伝播させない）
        audit_logger.propagate = False
        # 重複追加を避ける（再初期化時など）
        exists = any(
            isinstance(h, logging.handlers.RotatingFileHandler)
            and getattr(h, "baseFilename", None) == str(pdf_log_file)
            for h in audit_logger.handlers
        )
        if not exists:
            audit_logger.addHandler(pdf_handler)

    # サードパーティログレベル調整
    logging.getLogger("urllib3").setLevel(logging.WARNING)
    logging.getLogger("requests").setLevel(logging.WARNING)
    # Werkzeug のログを必要最小限に（ERROR も多い場合があるためフィルタで抑制）
    wz = logging.getLogger("werkzeug")
    wz.setLevel(logging.WARNING)
    wz.addFilter(NoiseFilter())

    # 設定完了ログ
    logger = logging.getLogger(__name__)
    logger.info(
        f"Logging configured: level={level}, json={enable_json}, file={enable_file_logging}"
    )


def add_request_id_filter() -> None:
    """リクエストID追跡フィルターを追加"""
    import uuid

    class RequestIDFilter(logging.Filter):
        def filter(self, record: logging.LogRecord) -> bool:
            try:
                from flask import g

                if not hasattr(g, "request_id"):
                    g.request_id = str(uuid.uuid4())[:8]
                record.request_id = g.request_id
            except (ImportError, RuntimeError):
                record.request_id = "no-context"
            return True

    # 全ハンドラーにフィルターを追加
    for handler in logging.getLogger().handlers:
        handler.addFilter(RequestIDFilter())


def get_log_config() -> dict[str, Any]:
    """環境変数からログ設定を取得"""
    return {
        "level": os.getenv("LOG_LEVEL", "INFO").upper(),
        "log_dir": os.getenv("LOG_DIR", "./logs"),
        "enable_json": os.getenv("LOG_JSON", "0") == "1",
        "enable_file_logging": os.getenv("LOG_FILE", "1") == "1",
        "max_bytes": int(os.getenv("LOG_MAX_BYTES", "10485760")),  # 10MB
        "backup_count": int(os.getenv("LOG_BACKUP_COUNT", "5")),
    }

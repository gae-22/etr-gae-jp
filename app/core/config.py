"""アプリケーション設定管理モジュール."""

from __future__ import annotations

import os
import secrets
from dataclasses import dataclass
from functools import lru_cache
from typing import Any

from dotenv import load_dotenv

load_dotenv()


@dataclass(frozen=True)
class SecurityConfig:
    """セキュリティ関連の設定."""

    secret_key: str
    app_password: str | None
    session_cookie_secure: bool
    trust_proxy: bool
    csp_enforce: bool
    force_https: bool


@dataclass(frozen=True)
class CacheConfig:
    """キャッシュシステムの設定."""

    max_entries: int
    max_memory: int  # バイト単位
    ttl_seconds: int


@dataclass(frozen=True)
class CompressionConfig:
    """HTTP圧縮の設定."""

    enabled: bool
    level: int
    min_size: int
    mime_types: list[str]


@dataclass(frozen=True)
class GunicornConfig:
    """Gunicorn関連の設定."""

    workers: int | None
    threads: int
    timeout: int
    keepalive: int
    max_requests: int
    max_requests_jitter: int


@dataclass(frozen=True)
class SlackConfig:
    """Slack通知関連の設定."""

    channel_id: str | None
    user_oauth_token: str | None
    bot_user_oauth_token: str | None

    @property
    def is_enabled(self) -> bool:
        """Slack通知が有効かどうかを判定する."""
        return bool(self.channel_id and (self.user_oauth_token or self.bot_user_oauth_token))


@dataclass(frozen=True)
class ApplicationConfig:
    """アプリケーション全体の設定."""

    # サーバー設定
    port: int
    debug: bool

    # セキュリティ設定
    security: SecurityConfig

    # キャッシュ設定
    cache: CacheConfig

    # 圧縮設定
    compression: CompressionConfig

    # Gunicorn設定
    gunicorn: GunicornConfig

    # Slack設定
    slack: SlackConfig

    # その他
    suppress_noise_logs: bool


def _get_env_bool(key: str, default: bool) -> bool:
    """環境変数からbool値を安全に取得する.

    Args:
        key: 環境変数のキー
        default: デフォルト値

    Returns:
        bool: 環境変数の値（"true", "1", "yes", "on"の場合True）、取得できない場合はdefault
    """
    value = os.getenv(key)
    if value is None:
        return default
    return value.lower() in ("true", "1", "yes", "on")


def _get_env_int(key: str, default: int) -> int:
    """環境変数からint値を安全に取得する.

    Args:
        key: 環境変数のキー
        default: デフォルト値

    Returns:
        int: 環境変数の値（整数変換可能な場合）、変換失敗時はdefault
    """
    try:
        return int(os.getenv(key, str(default)))
    except (ValueError, TypeError):
        return default


def _get_env_str_list(key: str, default: list[str], separator: str = ",") -> list[str]:
    """環境変数から文字列リストを安全に取得する.

    Args:
        key: 環境変数のキー
        default: デフォルトのリスト
        separator: 区切り文字（デフォルトはカンマ）

    Returns:
        list[str]: 分割された文字列のリスト（空白除去済み、空文字列は除外）
    """
    value = os.getenv(key)
    if not value:
        return default
    return [item.strip() for item in value.split(separator) if item.strip()]


@lru_cache(maxsize=1)
def get_app_config() -> ApplicationConfig:
    """アプリケーション設定を取得する（キャッシュ付き）.

    Returns:
        ApplicationConfig: 統合された設定オブジェクト（環境変数やデフォルト値から構成）
    """

    # セキュリティ設定
    security = SecurityConfig(
        secret_key=os.getenv("FLASK_SECRET_KEY") or secrets.token_hex(32),
        app_password=os.getenv("APP_PASSWORD"),
        session_cookie_secure=_get_env_bool("SESSION_COOKIE_SECURE", True),
        trust_proxy=_get_env_bool("TRUST_PROXY", True),
        csp_enforce=_get_env_bool("CSP_ENFORCE", False),
        force_https=_get_env_bool("FORCE_HTTPS", True),
    )

    # キャッシュ設定
    cache = CacheConfig(
        max_entries=_get_env_int("CACHE_MAX_ENTRIES", 1000),
        max_memory=_get_env_int("CACHE_MAX_MEMORY", 104_857_600),  # 100MB
        ttl_seconds=_get_env_int("CACHE_TTL_SECONDS", 300),  # 5分
    )

    # 圧縮設定
    compression = CompressionConfig(
        enabled=True,  # デフォルトで有効
        level=_get_env_int("COMPRESS_LEVEL", 6),
        min_size=_get_env_int("COMPRESS_MIN_SIZE", 512),
        mime_types=_get_env_str_list(
            "COMPRESS_MIME_TYPES",
            [
                "text/html",
                "text/css",
                "application/json",
                "application/javascript",
                "application/pdf",
            ],
        ),
    )

    # Gunicorn設定
    gunicorn = GunicornConfig(
        workers=_get_env_int("GUNICORN_WORKERS", 0) or None,
        threads=_get_env_int("GUNICORN_THREADS", 2),
        timeout=_get_env_int("GUNICORN_TIMEOUT", 120),
        keepalive=_get_env_int("GUNICORN_KEEPALIVE", 5),
        max_requests=_get_env_int("GUNICORN_MAX_REQUESTS", 1000),
        max_requests_jitter=_get_env_int("GUNICORN_MAX_REQUESTS_JITTER", 100),
    )

    # Slack設定
    slack = SlackConfig(
        channel_id=os.getenv("SLACK_CHANNEL_ID"),
        user_oauth_token=os.getenv("SLACK_USER_OAUTH_TOKEN"),
        bot_user_oauth_token=os.getenv("SLACK_BOT_USER_OAUTH_TOKEN"),
    )

    return ApplicationConfig(
        port=_get_env_int("PORT", 8000),
        debug=_get_env_bool("FLASK_DEBUG", False),
        security=security,
        cache=cache,
        compression=compression,
        gunicorn=gunicorn,
        slack=slack,
        suppress_noise_logs=_get_env_bool("SUPPRESS_NOISE_LOGS", True),
    )


def get_flask_config() -> dict[str, Any]:
    """Flask用の設定辞書を生成する。

    Returns:
        dict[str, Any]: Flask設定のキーと値のマッピング
    """
    config = get_app_config()

    return {
        # セキュリティ
        "SECRET_KEY": config.security.secret_key,
        "SECURITY_PASSWORD_SALT": os.getenv("SECURITY_PASSWORD_SALT", secrets.token_hex(16)),
        # セッション設定
        "SESSION_COOKIE_SECURE": config.security.session_cookie_secure,
        "SESSION_COOKIE_HTTPONLY": True,
        "SESSION_COOKIE_SAMESITE": "Lax",
        "PERMANENT_SESSION_LIFETIME": 3600,  # 1時間
        # Flask セキュリティ設定
        "SECURITY_REGISTERABLE": False,
        "SECURITY_CHANGEABLE": False,
        "SECURITY_RECOVERABLE": False,
        # パフォーマンス設定
        "SEND_FILE_MAX_AGE_DEFAULT": 31536000,  # 静的ファイル1年キャッシュ
        "JSON_SORT_KEYS": False,  # JSONレスポンスのパフォーマンス向上
        "JSONIFY_PRETTYPRINT_REGULAR": False,  # 本番環境では無効化
        # アプリケーション固有設定
        "APP_PASSWORD": config.security.app_password,
        # HTTP圧縮設定
        "COMPRESS_MIMETYPES": config.compression.mime_types,
        "COMPRESS_LEVEL": config.compression.level,
        "COMPRESS_MIN_SIZE": config.compression.min_size,
    }


def get_csp_policy() -> dict[str, str]:
    """Content Security Policy設定を生成する。

    Returns:
        dict[str, str]: CSPディレクティブとその値のマッピング
    """
    return {
        "default-src": "'self'",
        "script-src": "'self' 'unsafe-inline'",
        "style-src": "'self' 'unsafe-inline'",
        "img-src": "'self' data:",
        "font-src": "'self'",
        "connect-src": "'self'",
        "frame-src": "'self' blob:",
        "child-src": "'self' blob:",
        "frame-ancestors": "'self'",
    }


def get_rate_limits() -> dict[str, int]:
    """レート制限設定を取得する。

    Returns:
        dict[str, int]: 機能名と制限値（回数/分）のマッピング
    """
    return {
        "pdf_generation": _get_env_int("RATE_LIMIT_PDF", 20),
        "general": _get_env_int("RATE_LIMIT_GENERAL", 100),
    }

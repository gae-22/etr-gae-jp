"""アプリケーションファクトリ。

設定管理、セキュリティ、ログ、キャッシュを統合し、
保守性と可読性を向上させたFlaskアプリケーションを構築する。
"""

from __future__ import annotations

import logging
import os
import threading
import time
from typing import Any

from flask import Flask
from flask.wrappers import Response
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address
from flask_talisman import Talisman
from werkzeug.middleware.proxy_fix import ProxyFix

from .core.config import get_app_config, get_csp_policy, get_flask_config, get_rate_limits
from .core.exceptions import ErrorContext
from .core.security import add_security_headers, block_data_access, security_manager
from .database import ensure_database
from .models import Series
from .pdf import initialize_fonts
from .utils.paths import get_all_json_files, resolve_data_path

logger = logging.getLogger(__name__)


def create_app(test_config: dict[str, Any] | None = None) -> Flask:
    """アプリケーションファクトリ。

    統合された設定管理、セキュリティ、ログ、監視システムを使用して
    本番対応のFlaskアプリケーションを構築する。

    Args:
        test_config: テスト用設定（オプション）

    Returns:
        設定済みのFlaskアプリケーションインスタンス
    """
    logger.info("Creating Flask application...")

    app_config = get_app_config()

    app = Flask(__name__, instance_relative_config=True)

    app.config.update(get_flask_config())

    if test_config:
        app.config.update(test_config)

    if not app.config.get("TESTING"):
        _configure_production_settings(app, app_config)

    _initialize_core_systems(app, app_config)
    _initialize_data_systems(app)
    _configure_http_middleware(app, app_config)
    _register_routes_and_hooks(app)

    logger.info("Flask application created successfully")
    return app


def _configure_production_settings(app: Flask, config: Any) -> None:
    """プロダクション環境固有の設定を適用する。

    Args:
        app: Flaskアプリケーション
        config: アプリケーション設定
    """
    with ErrorContext(logger.warning, {"stage": "production_config"}):
        if config.security.trust_proxy:
            app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1, x_prefix=1)
            logger.info("ProxyFix enabled")

        # セキュリティヘッダー（Talisman）
        Talisman(
            app,
            force_https=config.security.force_https,
            strict_transport_security=True,
            strict_transport_security_max_age=31536000,
            content_security_policy=get_csp_policy(),
            referrer_policy="strict-origin-when-cross-origin",
            permissions_policy={
                "geolocation": "none",
                "camera": "none",
                "microphone": "none",
            },
        )
        logger.info("Security headers configured")


def _initialize_core_systems(app: Flask, config: Any) -> None:
    """コアシステムを初期化する。

    Args:
        app: Flaskアプリケーション
        config: アプリケーション設定
    """
    with ErrorContext(logger.error, {"stage": "core_systems"}):
        from .core.cache import CacheManager
        from .core.logging_config import get_log_config, setup_logging
        from .core.monitoring import setup_monitoring

        log_config = get_log_config()
        setup_logging(**log_config)
        logger.info("Logging system initialized")

        app._cache = CacheManager(
            max_entries=config.cache.max_entries,
            max_memory=config.cache.max_memory,
        )
        logger.info("Cache system initialized")

        # 期限切れエントリの定期クリーンアップ（軽量、デーモンスレッド）
        def _cache_cleaner() -> None:
            while True:
                try:
                    removed = app._cache.cleanup_expired()
                    if removed:
                        logger.debug("Cache cleanup: removed %d expired entries", removed)
                except Exception as e:  # pragma: no cover - best-effort maintenance
                    logger.debug(f"Cache cleanup error: {e}")
                time.sleep(60)

        t = threading.Thread(target=_cache_cleaner, name="cache-cleaner", daemon=True)
        t.start()
        logger.info("Cache cleanup thread started")

        setup_monitoring(app)
        logger.info("Monitoring system initialized")

        rate_limits = get_rate_limits()
        app.limiter = Limiter(
            app=app,
            key_func=get_remote_address,
            storage_uri=os.getenv("REDIS_URL", "memory://"),
            default_limits=[f"{rate_limits['general']} per minute"],
            headers_enabled=True,
        )
        logger.info("Rate limiting configured")


def _initialize_data_systems(app: Flask) -> None:
    """データベースとフォントシステムを初期化。"""
    with ErrorContext(logger.error, {"stage": "data_systems"}):
        # フォント初期化
        initialize_fonts()
        logger.info("Fonts initialized")

        # データベース初期化
        _initialize_databases()
        logger.info("Databases initialized")


def _initialize_databases() -> None:
    """データベースを初期化（既存＋動的スキャン）。"""
    # 既知シリーズのDB初期化
    known_series = [(Series.T1900, "T1900"), (Series.T1400, "T1400")]

    for series, name in known_series:
        try:
            db_path = resolve_data_path("db", series)
            json_path = resolve_data_path("json", series)
            ensure_database(str(db_path), str(json_path))()
            logger.info(f"Initialized database for {name}")
        except Exception as e:
            logger.warning(f"Failed to initialize {name} database: {e}")

    # 動的スキャンによる追加DB初期化
    try:
        json_files = get_all_json_files()
        db_base_dir = resolve_data_path("db", Series.T1900).parent

        for json_file in json_files:
            try:
                placeholder_db = str(db_base_dir / "placeholder.sqlite3")
                ensure_database(placeholder_db, str(json_file))()
                logger.info(f"Initialized database for {json_file.name}")
            except Exception as e:
                logger.warning(f"Skip initializing DB for {json_file.name}: {e}")
    except Exception as e:
        logger.warning(f"Failed to scan JSON files: {e}")


def _configure_http_middleware(app: Flask, config: Any) -> None:
    """HTTP関連のミドルウェアを設定。"""
    with ErrorContext(logger.warning, {"stage": "http_middleware"}):
        # HTTP圧縮
        if config.compression.enabled:
            try:
                from flask_compress import Compress  # type: ignore

                app.config["COMPRESS_MIMETYPES"] = config.compression.mime_types
                app.config["COMPRESS_LEVEL"] = config.compression.level
                app.config["COMPRESS_MIN_SIZE"] = config.compression.min_size
                Compress(app)
                logger.info("HTTP compression enabled")
            except ImportError:
                logger.info("Flask-Compress not available; skipping compression")


def _register_routes_and_hooks(app: Flask) -> None:
    """ルートとリクエスト/レスポンスフックを登録。"""
    with ErrorContext(logger.error, {"stage": "routes_hooks"}):
        # メインブループリント
        from .views import api_bp, bp as main_bp

        app.register_blueprint(main_bp)
        app.register_blueprint(api_bp)
        logger.info("Routes registered")

        # リクエスト前フック
        @app.before_request
        def before_request_security() -> None:
            """リクエスト前のセキュリティチェック。"""
            block_data_access()

        # レスポンス後フック
        @app.after_request
        def after_request_security(response: Response) -> Response:
            """レスポンス後のセキュリティヘッダー追加。"""
            return add_security_headers(response)

        # テンプレートコンテキスト
        @app.context_processor
        def inject_auth_status() -> dict[str, bool]:
            """認証状態をテンプレートに注入。"""
            return {"auth_enabled": bool(app.config.get("APP_PASSWORD"))}

        logger.info("Security hooks registered")


# 後方互換性のための関数
def request_is_secure() -> bool:
    """HTTPSリクエストかどうかを判定（後方互換用）。"""
    return security_manager.request_is_secure()

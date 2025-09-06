"""セキュリティ機能の統合モジュール。

認証、CSRF防護、入力検証、セキュリティヘッダー等を統一管理する。
"""

from __future__ import annotations

import logging
import re
from collections.abc import Callable
from functools import wraps
from typing import Any
from urllib.parse import unquote

from flask import abort, redirect, request, session, url_for
from flask.wrappers import Response

from ..utils.csrf import validate_csrf
from .config import get_app_config
from .exceptions import SecurityError, handle_exception_with_logging

logger = logging.getLogger(__name__)


class SecurityManager:
    """セキュリティ機能を統合管理するクラス。"""

    def __init__(self) -> None:
        self.config = get_app_config().security

    def is_authenticated(self) -> bool:
        """現在のセッションが認証済みかチェック。"""
        # パスワード未設定の場合は認証不要
        if not self.config.app_password:
            return True
        return session.get("authed") is True

    def authenticate(self, password: str) -> bool:
        """パスワード認証を実行。"""
        if not self.config.app_password:
            return True

        if password == self.config.app_password:
            session["authed"] = True
            return True

        return False

    def logout(self) -> None:
        """ログアウト処理。"""
        session.pop("authed", None)

    def validate_csrf_token(self) -> bool:
        """CSRFトークンを検証。"""
        return validate_csrf(request)

    def is_safe_redirect_target(self, target: str) -> bool:
        """リダイレクト先が安全かチェック（オープンリダイレクト防止）。"""
        if not target:
            return False

        # 絶対URLは禁止
        if target.startswith(("http://", "https://")):
            return False

        # 制御文字や不正なスキームの混入を防止
        if any(ch in target for ch in ["\r", "\n", "\x00"]):
            return False

        # 先頭は / から始まる相対パスのみ許可
        return target.startswith("/")

    def is_forbidden_data_path(self, path: str) -> bool:
        """データディレクトリへのアクセスかチェック。"""
        # パーセントエンコーディングをデコード
        p = unquote(path)
        # パスパラメータを除去
        p = p.split(";", 1)[0]
        # 連続スラッシュを正規化
        p = re.sub(r"/+", "/", p)
        # 大文字小文字を正規化し、末尾スラッシュを除去
        p = p.lower().rstrip("/")
        return p == "/data" or p.startswith("/data/")

    def validate_input_security(self, form_data: dict[str, Any]) -> None:
        """入力値のセキュリティ検証。"""
        dangerous_patterns = [
            r"<script[^>]*>.*?</script>",
            r"javascript:",
            r"on\w+=",
            r"<iframe[^>]*>",
            r"<object[^>]*>",
            r"<embed[^>]*>",
        ]

        for key, value in form_data.items():
            if isinstance(value, str):
                for pattern in dangerous_patterns:
                    if re.search(pattern, value, re.IGNORECASE):
                        raise SecurityError(
                            "Suspicious input detected", details={"field": key, "pattern": pattern}
                        )

    def request_is_secure(self) -> bool:
        """現在のリクエストがHTTPSかどうかを判定（プロキシ考慮）。"""
        try:
            if request.is_secure:
                return True

            # プロキシ経由の判定: X-Forwarded-Proto
            if self.config.trust_proxy:
                xf_proto = request.headers.get("X-Forwarded-Proto", "").lower()
                return "https" in xf_proto

            return False
        except Exception:
            return False


# グローバルインスタンス
security_manager = SecurityManager()


def require_auth(func: Callable[..., Any]) -> Callable[..., Any]:
    """認証が必要なエンドポイント用のデコレーター。"""

    @wraps(func)
    def wrapper(*args: Any, **kwargs: Any) -> Any:
        if not security_manager.is_authenticated():
            if request.method == "GET":
                return redirect(url_for("main.login", next=request.full_path))
            abort(401)
        return func(*args, **kwargs)

    return wrapper


def require_csrf(func: Callable[..., Any]) -> Callable[..., Any]:
    """CSRF保護が必要なエンドポイント用のデコレーター。"""

    @wraps(func)
    def wrapper(*args: Any, **kwargs: Any) -> Any:
        if not security_manager.validate_csrf_token():
            abort(400)
        return func(*args, **kwargs)

    return wrapper


def validate_input_security(func: Callable[..., Any]) -> Callable[..., Any]:
    """入力値のセキュリティ検証デコレーター。"""

    @wraps(func)
    def wrapper(*args: Any, **kwargs: Any) -> Any:
        try:
            security_manager.validate_input_security(request.form.to_dict())
        except SecurityError as e:
            handle_exception_with_logging(e, logger.warning)
            abort(400, "Invalid input detected")
        return func(*args, **kwargs)

    return wrapper


def block_data_access() -> None:
    """データディレクトリへのアクセスをブロック。"""
    if security_manager.is_forbidden_data_path(request.path):
        abort(403)


def add_security_headers(response: Response) -> Response:
    """セキュリティヘッダーを追加。"""
    config = get_app_config().security

    # 基本的なセキュリティヘッダー
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("Referrer-Policy", "no-referrer-when-downgrade")

    # X-Frame-Options（PDF応答は同一オリジン埋め込みを許可）
    if response.mimetype == "application/pdf":
        response.headers["X-Frame-Options"] = "SAMEORIGIN"
    else:
        response.headers.setdefault("X-Frame-Options", "DENY")

    # HTTPS環境でのHSTS
    if security_manager.request_is_secure():
        response.headers.setdefault(
            "Strict-Transport-Security",
            "max-age=63072000; includeSubDomains; preload",
        )

    # Permissions-Policy
    response.headers.setdefault(
        "Permissions-Policy",
        "geolocation=(), microphone=(), camera=(), fullscreen=(self)",
    )

    # CSP（強制モードか Report-Only）
    csp_header = (
        "Content-Security-Policy" if config.csp_enforce else "Content-Security-Policy-Report-Only"
    )

    csp_exists = response.headers.get("Content-Security-Policy") or response.headers.get(
        "Content-Security-Policy-Report-Only"
    )

    if not csp_exists:
        response.headers[csp_header] = (
            "default-src 'self'; "
            "img-src 'self' data:; "
            "style-src 'self' https://fonts.googleapis.com; "
            "font-src 'self' https://fonts.gstatic.com; "
            "frame-ancestors 'self'"
        )

    return response

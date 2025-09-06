from __future__ import annotations

import secrets
from typing import Final

from flask import Request, session

_SESSION_KEY: Final[str] = "csrf_token"


def get_or_create_csrf_token() -> str:
    """セッションにCSRFトークンが無ければ作成して返す.

    - 128bit のランダム値を hex で保存
    - セッションに保存し、テンプレから hidden で送信

    Returns:
        str: CSRFトークン（16進文字列、32文字）
    """

    token = session.get(_SESSION_KEY)
    if isinstance(token, str) and 16 <= len(token) <= 128:
        return token
    token = secrets.token_hex(16)
    session[_SESSION_KEY] = token
    return token


def validate_csrf(request: Request) -> bool:
    """POSTリクエストのCSRFトークンを検証.

    - フォームの 'csrf_token' とセッションの一致を確認
    - 簡易な長さチェックを実施

    Args:
        request: FlaskのRequestオブジェクト

    Returns:
        bool: CSRFトークンが有効な場合True、無効な場合False
    """

    form_token = request.form.get("csrf_token", "")
    sess_token = session.get(_SESSION_KEY)
    if not isinstance(form_token, str) or not isinstance(sess_token, str):
        return False
    if not (16 <= len(form_token) <= 128):
        return False
    # タイミング攻撃軽減のため secrets.compare_digest を使用
    return secrets.compare_digest(form_token, sess_token)


__all__ = ["get_or_create_csrf_token", "validate_csrf"]

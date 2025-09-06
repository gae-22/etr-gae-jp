from __future__ import annotations

import io
import logging
import re
from collections.abc import Callable
from datetime import date
from functools import wraps
from typing import Any
from urllib.parse import unquote

from flask import (
    Blueprint,
    Response,
    abort,
    current_app,
    redirect,
    render_template,
    request,
    send_file,
    session,
    url_for,
)
from pydantic import BaseModel, Field, ValidationError, ValidationInfo, field_validator

from ..database.scanner import scan_available_databases
from ..models import Direction
from ..pdf import PDFMetadata
from ..services import PDFRequest, pdf_service
from ..services.data_service import get_display_name, get_index_data, get_repository
from ..services.quiz_service import QuizService
from ..services.updates_service import load_updates
from ..utils import format_filename, format_pdf_title
from ..utils.csrf import get_or_create_csrf_token, validate_csrf

bp = Blueprint("main", __name__)
logger = logging.getLogger(__name__)


def rate_limit_pdf(func: Callable[..., Any]) -> Callable[..., Any]:
    """PDF生成エンドポイント用のレート制限デコレーター.

    Args:
        func: 装飾対象の関数

    Returns:
        Callable[..., Any]: レート制限機能付きの装飾された関数
    """

    @wraps(func)
    def wrapper(*args: Any, **kwargs: Any) -> Any:
        limiter = getattr(current_app, "limiter", None)
        if limiter:
            # 関数に対して動的にレート制限デコレータを適用
            limited = limiter.limit("20 per minute")(func)
            return limited(*args, **kwargs)
        return func(*args, **kwargs)

    return wrapper


def validate_input_security(func: Callable[..., Any]) -> Callable[..., Any]:
    """入力値のセキュリティ検証デコレーター.

    Args:
        func: 装飾対象の関数

    Returns:
        Callable[..., Any]: セキュリティ検証機能付きの装飾された関数
    """

    @wraps(func)
    def wrapper(*args: Any, **kwargs: Any) -> Any:
        for key, value in request.form.items():
            if isinstance(value, str):
                dangerous_patterns = [
                    r"<script[^>]*>.*?</script>",
                    r"javascript:",
                    r"on\w+=",
                    r"<iframe[^>]*>",
                    r"<object[^>]*>",
                    r"<embed[^>]*>",
                ]
                for pattern in dangerous_patterns:
                    if re.search(pattern, value, re.IGNORECASE):
                        logger.warning(f"Suspicious input detected: {key}={value[:50]}...")
                        abort(400, "Invalid input detected")
        return func(*args, **kwargs)

    return wrapper


def _render_index_with_error(errors: list, form_data: dict | None = None) -> tuple[str, int]:
    """エラー時のindex画面レンダリングを共通化する.

    Args:
        errors: エラーメッセージのリスト
        form_data: フォームデータ（オプション、Noneの場合は空辞書を使用）

    Returns:
        tuple[str, int]: (レンダリング結果のHTML, HTTPステータスコード400)
    """
    idx_data = get_index_data()
    token = get_or_create_csrf_token()
    return render_template(
        "index.html",
        errors=errors,
        defaults=form_data or {},
        databases=idx_data.registry.databases,
        max_idx_map=idx_data.max_idx_map,
        csrf_token=token,
    ), 400


def _is_forbidden_data_path(path: str) -> bool:
    """指定されたURLパスが/dataを対象とするかどうかを判定する.

    Args:
        path: 判定対象のURLパス

    Returns:
        bool: /dataまたはその下位パスの場合True、そうでなければFalse
    """
    p = unquote(path)
    p = p.split(";", 1)[0]
    p = re.sub(r"/+", "/", p)
    p = p.lower().rstrip("/")
    return p == "/data" or p.startswith("/data/")


@bp.before_app_request
def block_data_dir() -> None:
    if _is_forbidden_data_path(request.path):
        abort(403)


@bp.route(
    "/data",
    defaults={"subpath": ""},
    methods=["GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"],
)
@bp.route(
    "/data/<path:subpath>", methods=["GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"]
)
def deny_data(subpath: str) -> Response:  # noqa: ARG001
    abort(403)


@bp.before_app_request
def require_login() -> None:
    from flask import current_app

    app_password = current_app.config.get("APP_PASSWORD")
    open_paths = {
        "/login",
        "/logout",
        "/robots.txt",
        "/sitemap.xml",
        "/healthz",
        "/health",
        "/health/",
    }
    # /health 配下は全て公開（監視用途）。
    if (
        not app_password
        or request.endpoint == "static"
        or request.path in open_paths
        or request.path.startswith("/health")
    ):
        return
    if session.get("authed") is True:
        return
    if request.method == "GET":
        return redirect(url_for("main.login", next=request.full_path))
    abort(401)


@bp.get("/login")
def login() -> str:
    # CSRF トークンをテンプレへ
    token = get_or_create_csrf_token()
    return render_template("login.html", csrf_token=token)


@bp.post("/login")
def do_login() -> Response:
    from flask import current_app

    app_password = current_app.config.get("APP_PASSWORD")
    if not app_password:
        return redirect(url_for("main.index"))
    if not validate_csrf(request):
        abort(400)
    password = request.form.get("password", "")
    if password == app_password:
        session["authed"] = True
        nxt = request.form.get("next") or request.args.get("next") or url_for("main.index")
        if not _is_safe_redirect_target(nxt):
            nxt = url_for("main.index")
        return redirect(nxt)
    token = get_or_create_csrf_token()
    return render_template("login.html", error="パスワードが違います", csrf_token=token), 401


@bp.get("/logout")
def logout() -> Response:
    session.pop("authed", None)
    return redirect(url_for("main.login"))


class QuizFormModel(BaseModel):
    start: int = Field(default=1, ge=1)
    end: int = Field(default=100, ge=1)
    count: int = Field(default=20, ge=1)
    direction: Direction = Field(default=Direction.JA)
    series: str = Field(default="1900")

    @field_validator("end")
    @classmethod
    def check_range(cls, v: int, info: ValidationInfo) -> int:  # type: ignore[override]
        start = info.data.get("start", 1)
        if isinstance(start, int) and v < start:
            raise ValueError("end must be >= start")
        return v


@bp.get("/")
def index() -> str:
    # 集約サービスからトップページ用データを取得
    idx_data = get_index_data()
    defaults = QuizFormModel(series=idx_data.default_identifier or "1900").model_dump()
    # 最近の更新（最大3件）
    recent_updates = load_updates()[:3]

    # CSRF トークンを埋め込み
    token = get_or_create_csrf_token()
    return render_template(
        "index.html",
        databases=idx_data.registry.databases,
        max_idx_map=idx_data.max_idx_map,
        defaults=defaults,
        default_series=idx_data.default_identifier or "1900",
        recent_updates=recent_updates,
        csrf_token=token,
    )


@bp.get("/robots.txt")
def robots() -> Response:
    lines = [
        "User-agent: *",
        "Allow: /",
        f"Sitemap: {url_for('main.sitemap', _external=True)}",
    ]
    return Response("\n".join(lines) + "\n", mimetype="text/plain")


@bp.get("/healthz")
def healthz() -> Response:
    """軽量ヘルスチェックエンドポイント。

    Returns:
        Response: "ok"テキストレスポンス
    """
    return Response("ok", mimetype="text/plain")


@bp.get("/sitemap.xml")
def sitemap() -> Response:
    base = request.url_root.rstrip("/")
    urls = [
        {
            "loc": f"{base}{url_for('main.index')}",
            "changefreq": "weekly",
            "priority": "1.0",
        },
        {
            "loc": f"{base}{url_for('main.updates')}",
            "changefreq": "weekly",
            "priority": "0.6",
        },
    ]
    xml_items = "".join(
        f"<url><loc>{u['loc']}</loc><changefreq>{u['changefreq']}</changefreq><priority>{u['priority']}</priority></url>"
        for u in urls
    )
    xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
        f"{xml_items}"  # nosec - static content
        "</urlset>"
    )
    return Response(xml, mimetype="application/xml")


@bp.get("/updates")
def updates() -> str:
    """更新履歴ページ。JSON からエントリを読み込み表示。"""
    entries = load_updates()
    return render_template("updates.html", title="更新履歴", entries=entries)


@bp.post("/generate")
def generate() -> Response:
    # CSRF 検証
    if not validate_csrf(request):
        abort(400)
    try:
        form = QuizFormModel(**request.form.to_dict())
    except ValidationError as e:
        return _render_index_with_error(e.errors(), request.form)

    start, end, count, direction, series_id = (
        form.start,
        form.end,
        form.count,
        form.direction,
        form.series,
    )

    repo = get_repository(series_id)
    quiz_service = QuizService(repo)

    pdf_type = request.args.get("type", "combined")
    # 学習モード: 範囲全件を対象にする & 表示は常に「英→日」（単語→意味）
    if pdf_type == "practice":
        count = max(0, end - start + 1)
        direction = Direction.JA

    if not quiz_service.validate_parameters(start, end, max(1, count)):
        max_available = quiz_service.get_max_available_count(start, end)
        error_msg = f"Invalid parameters. Available words in range: {max_available}"
        logger.warning(error_msg)
        return _render_index_with_error([{"msg": error_msg}], request.form)

    if pdf_type == "practice":
        items = quiz_service.list_all_words_in_range(start, end, direction)
    else:
        items = quiz_service.generate_quiz_items(start, end, max(1, count), direction)
    title_prefix = get_display_name(series_id)

    if pdf_type == "practice":
        subtitle = f"範囲: {start} - {end}"
    else:
        subtitle = f"範囲: {start} - {end}  出題数: {count}"

    # 後段のPDF生成で科目を使うため、先にレジストリを取得
    registry = scan_available_databases()
    db_info = registry.get_by_identifier(series_id)
    subject = db_info.subject if db_info else None

    # モード別の説明文（ヘッダ下に表示）
    note_text: str | None = None
    if pdf_type == "practice":
        # 学習モードの簡易指示
        note_text = "左の単語と意味を確認し、右の枠に書き取りましょう。"
    else:
        if subject == "古文":
            if direction == Direction.JA:
                note_text = "次の古語の現代語訳を書きなさい。"
            elif direction == Direction.EN:
                note_text = "次の現代語の意味に当たる古語を書きなさい。"
            else:
                # 問題番号で範囲を明示（奇数時は前半が1問多い）
                split_at = (count + 1) // 2
                if count - split_at > 0:
                    head = "1問目" if split_at == 1 else f"1〜{split_at}"
                    tail_start = split_at + 1
                    tail = (
                        f"{tail_start}問目" if (count - split_at) == 1 else f"{tail_start}〜{count}"
                    )
                    note_text = f"{head}は古→現、{tail}は現→古の形式で解答しなさい"
                else:
                    head = "1問目" if split_at == 1 else f"1〜{split_at}"
                    note_text = f"{head}は古→現の形式で解答しなさい"
        else:
            if direction == Direction.JA:
                note_text = "次の英単語の日本語の意味を書きなさい"
            elif direction == Direction.EN:
                note_text = "次の日本語の意味に当たる英単語を書きなさい"
            else:
                # 問題番号で範囲を明示（奇数時は前半が1問多い）
                split_at = (count + 1) // 2
                if count - split_at > 0:
                    head = "1問目" if split_at == 1 else f"1〜{split_at}"
                    tail_start = split_at + 1
                    tail = (
                        f"{tail_start}問目" if (count - split_at) == 1 else f"{tail_start}〜{count}"
                    )
                    note_text = f"{head}は英→日、{tail}は日→英の形式で解答しなさい"
                else:
                    head = "1問目" if split_at == 1 else f"1〜{split_at}"
                    note_text = f"{head}は英→日の形式で解答しなさい"

    metadata = PDFMetadata(
        title=format_pdf_title(title_prefix, pdf_type, start, end, count),
        date_str=date.today().isoformat(),
        subtitle=subtitle,
        note=note_text,
    )

    try:
        # ユーザー情報を収集
        user_info = {
            "ip": str(request.remote_addr),
            "user_agent": request.headers.get("User-Agent", ""),
        }

        # ファイル名を事前に生成
        filename = format_filename(title_prefix, pdf_type, start, end, count)

        pdf_request = PDFRequest(
            items=items,
            pdf_type=pdf_type,
            metadata=metadata,
            direction=getattr(direction, "value", str(direction)),
            subject=subject,
            database_name=series_id,
            user_info=user_info,
            start_index=start,
            end_index=end,
            filename=filename,
        )
        pdf_data = pdf_service.generate_pdf(pdf_request)

        logger.info(f"Generated PDF: {filename} ({len(pdf_data)} bytes)")

        # 監査ログ（どのIPからどんなPDFを生成したか）
        audit = logging.getLogger("audit.pdf")
        try:
            ua = request.headers.get("User-Agent", "")
            audit.info(
                (
                    "pdf_generated | ip=%s ua=%s series=%s subject=%s type=%s "
                    "start=%s end=%s count=%s direction=%s filename=%s size=%s"
                ),
                request.remote_addr,
                ua[:300],
                series_id,
                subject or "",
                pdf_type,
                start,
                end,
                count,
                getattr(direction, "value", str(direction)),
                filename,
                len(pdf_data),
            )
        except Exception as _:
            # 監査ログ失敗はアプリ動作に影響させない
            pass

        resp = send_file(
            io.BytesIO(pdf_data),
            as_attachment=False,
            download_name=filename,
            mimetype="application/pdf",
        )
        resp.headers.setdefault("Cache-Control", "no-store, no-cache, must-revalidate")
        resp.headers.setdefault("Pragma", "no-cache")
        resp.headers.setdefault("X-Content-Type-Options", "nosniff")
        return resp
    except Exception as e:
        logger.error(f"PDF generation failed: {e}")
        abort(500)


def _is_safe_redirect_target(target: str) -> bool:
    """同一サイトの相対URLのみを許可する（open redirect防止）。

    Args:
        target: 検証対象のリダイレクト先URL

    Returns:
        bool: 安全な場合True
    """
    if not target:
        return False
    if target.startswith("http://") or target.startswith("https://"):
        return False
    if any(ch in target for ch in ["\r", "\n", "\x00"]):
        return False
    return target.startswith("/")

from __future__ import annotations

import logging
import secrets
from typing import Any

from flask import Blueprint, Response, abort, current_app, jsonify, request, session
from pydantic import BaseModel, Field, ValidationError

from ..database.scanner import (
    DatabaseInfo,
    invalidate_database_cache,
    scan_available_databases,
)
from ..models import Direction
from ..services.data_service import get_display_name, get_repository
from ..services.quiz_service import QuizService
from ..utils.csrf import get_or_create_csrf_token

logger = logging.getLogger(__name__)


api_bp = Blueprint("api", __name__, url_prefix="/api")


def _ok(payload: Any, status: int = 200) -> Response:
    body = {"ok": True, **(payload if isinstance(payload, dict) else {"data": payload})}
    return jsonify(body), status


def _error(message: str, status: int = 400, **extra: Any) -> Response:
    return jsonify({"ok": False, "error": message, **extra}), status


def _csrf_token_from_request() -> str | None:
    # 優先度: JSON body -> form -> header
    try:
        if request.is_json:
            token = (request.get_json(silent=True) or {}).get("csrf_token")  # type: ignore[assignment]
            if isinstance(token, str):
                return token
    except Exception:
        pass
    form_token = request.form.get("csrf_token")
    if isinstance(form_token, str):
        return form_token
    header_token = request.headers.get("X-CSRF-Token")
    if isinstance(header_token, str):
        return header_token
    return None


def require_csrf_api() -> None:
    sess_token = session.get("csrf_token")
    req_token = _csrf_token_from_request()
    if not (isinstance(sess_token, str) and isinstance(req_token, str)):
        abort(400)
    if not (16 <= len(req_token) <= 128):
        abort(400)
    if not secrets.compare_digest(sess_token, req_token):
        abort(400)


@api_bp.get("/csrf")
def api_csrf() -> Response:
    token = get_or_create_csrf_token()
    return _ok({"csrf_token": token})


@api_bp.get("/databases")
def api_databases() -> Response:
    registry = scan_available_databases(use_cache=True)

    def to_dict(info: DatabaseInfo) -> dict[str, Any]:
        return {
            "identifier": info.identifier,
            "display_name": info.display_name,
            "subject": info.subject,
            "max_index": info.max_index,
            "total_words": info.total_words,
        }

    return _ok({"databases": [to_dict(db) for db in registry.databases]})


@api_bp.get("/databases/<identifier>")
def api_database_detail(identifier: str) -> Response:
    registry = scan_available_databases(use_cache=True)
    db = registry.get_by_identifier(identifier)
    if not db:
        return _error("database not found", 404)
    payload = {
        "identifier": db.identifier,
        "display_name": db.display_name,
        "subject": db.subject,
        "max_index": db.max_index,
        "total_words": db.total_words,
    }
    return _ok(payload)


@api_bp.post("/databases/invalidate")
def api_databases_invalidate() -> Response:
    require_csrf_api()
    invalidate_database_cache()
    return _ok({"message": "database registry cache invalidated"})


@api_bp.post("/databases/rescan")
def api_databases_rescan() -> Response:
    require_csrf_api()
    invalidate_database_cache()
    registry = scan_available_databases(use_cache=False)
    return _ok({
        "databases": [
            {
                "identifier": db.identifier,
                "display_name": db.display_name,
                "subject": db.subject,
                "max_index": db.max_index,
                "total_words": db.total_words,
            }
            for db in registry.databases
        ]
    })


@api_bp.get("/cache/stats")
def api_cache_stats() -> Response:
    cache = getattr(current_app, "_cache", None)
    stats = cache.get_stats() if cache is not None else {}
    return _ok({"cache": stats})


@api_bp.post("/cache/clear")
def api_cache_clear() -> Response:
    require_csrf_api()
    cache = getattr(current_app, "_cache", None)
    if cache is not None:
        cache.clear()
    return _ok({"message": "cache cleared"})


class QuizPreviewModel(BaseModel):
    start: int = Field(..., ge=1)
    end: int = Field(..., ge=1)
    count: int = Field(..., ge=1)
    direction: Direction = Field(default=Direction.JA)
    series: str = Field(default="1900")


@api_bp.post("/quiz/preview")
def api_quiz_preview() -> Response:
    require_csrf_api()
    data = request.get_json(silent=True) if request.is_json else request.form.to_dict()
    try:
        model = QuizPreviewModel(**(data or {}))
    except ValidationError as e:
        return _error("validation error", 400, details=e.errors())

    repo = get_repository(model.series)
    service = QuizService(repo)
    if not service.validate_parameters(model.start, model.end, max(1, model.count)):
        max_avail = service.get_max_available_count(model.start, model.end)
        return _error("invalid parameters", 400, max_available=max_avail)

    items = service.generate_quiz_items(
        model.start, model.end, max(1, model.count), model.direction
    )

    display = get_display_name(model.series)
    return _ok({
        "series": model.series,
        "display_name": display,
        "range": {"start": model.start, "end": model.end},
        "count": len(items),
        "direction": model.direction.value,
        "items": [
            {
                "number": it.number,
                "prompt": it.prompt,
                "meta": it.meta,
                "answer": it.answer,
                "source_idx": it.source_idx,
            }
            for it in items
        ],
    })


@api_bp.get("/routes")
def api_routes() -> Response:
    rules = []
    for r in current_app.url_map.iter_rules():
        if r.endpoint == "static":
            continue
        methods = sorted(m for m in r.methods if m in {"GET", "POST", "PUT", "PATCH", "DELETE"})
        rules.append({"rule": str(r), "endpoint": r.endpoint, "methods": methods})
    rules.sort(key=lambda x: x["rule"])  # type: ignore[index]
    return _ok({"routes": rules})


@api_bp.get("/metrics")
def api_metrics_json() -> Response:
    from ..core.monitoring import metrics as _metrics

    cache = getattr(current_app, "_cache", None)
    cache_stats = cache.get_stats() if cache is not None else {}
    return _ok({
        "metrics": _metrics.snapshot(),
        "cache": cache_stats,
    })


@api_bp.get("/logs/pdf")
def api_logs_pdf() -> Response:
    """PDF監査ログを閲覧するAPI。

    Query params:
      - limit: 取得行数（最大1000、デフォルト200）
      - q: フリーテキストフィルタ
      - ip, series, type: 簡易フィルタ（AND）
    """
    # 認証ガード（APP_PASSWORD が設定されている場合のみ保護）
    if current_app.config.get("APP_PASSWORD") and session.get("authed") is not True:
        return _error("unauthorized", 401)

    from pathlib import Path

    from ..core.logging_config import get_log_config

    log_dir = get_log_config().get("log_dir", "./logs")
    log_path = Path(log_dir) / "pdf.log"
    if not log_path.exists():
        return _ok({"entries": [], "has_more": False})

    # パラメータ
    try:
        limit = int(request.args.get("limit", "200"))
    except Exception:
        limit = 200
    limit = max(1, min(1000, limit))

    q = (request.args.get("q") or "").strip()
    ip = (request.args.get("ip") or "").strip()
    series = (request.args.get("series") or "").strip()
    ptype = (request.args.get("type") or "").strip()

    # 末尾から読み取り（tail 相当）
    lines: list[str] = []
    try:
        with log_path.open("r", encoding="utf-8", errors="ignore") as f:
            import json

            for line in f:
                line = line.rstrip("\n")
                if not line:
                    continue
                # フィルタ適用（JSON/プレーン両対応）
                match = True
                try:
                    obj = json.loads(line)
                except Exception:
                    obj = None

                # テキスト探索対象
                hay = line if not obj else (obj.get("message", "") or "")
                ip_json = None if not obj else (obj.get("ip_address") or obj.get("ip"))

                if q and q not in line:
                    match = False
                if match and ip:
                    match = (
                        ((ip_json == ip) or (f"ip={ip}" in hay)) if obj else (f"ip={ip}" in line)
                    )
                if match and series:
                    match = (f"series={series}" in hay) or (f"series={series}" in line)
                if match and ptype:
                    match = (f"type={ptype}" in hay) or (f"type={ptype}" in line)
                if match:
                    lines.append(line)
    except Exception as e:
        logger.error(f"Failed to read pdf log: {e}")
        return _error("failed to read log", 500)

    # 後ろから limit 件
    entries = lines[-limit:]
    has_more = len(lines) > len(entries)
    return _ok({"entries": entries, "has_more": has_more})

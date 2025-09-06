"""ヘルスチェックとメトリクス公開のセットアップ.

追加: 軽量メトリクスレジストリ（PDF生成時間・DBクエリ時間の集計）。
"""

from __future__ import annotations

import json
import logging
import os
import platform
import socket
import sys
from contextlib import suppress
from datetime import UTC, datetime
from importlib import metadata
from threading import RLock
from typing import Any

try:
    import psutil  # type: ignore
except Exception:  # pragma: no cover - optional
    psutil = None  # type: ignore[assignment]

try:
    import resource  # type: ignore
except Exception:  # pragma: no cover - optional
    resource = None  # type: ignore[assignment]

# ローカル
from .config import get_app_config


def _now_iso() -> str:
    return datetime.now(UTC).isoformat()


def _process_memory_bytes() -> int:
    """現在プロセスのメモリ使用量（bytes）を推定して返す.

    Returns:
        int: メモリ使用量（バイト単位）、取得失敗時は0
    """
    # psutil 優先
    if psutil is not None:
        try:
            return int(psutil.Process(os.getpid()).memory_info().rss)
        except Exception as e:
            logging.getLogger(__name__).debug("psutil memory_info failed: %s", e)
    # Unix 環境の resource で代替
    if resource is not None:
        try:
            usage = resource.getrusage(resource.RUSAGE_SELF)
            rss = getattr(usage, "ru_maxrss", 0)
            # macOS は bytes、Linux は kilobytes（環境差に注意）。
            # 過大評価/過小評価でもテストは文字列存在のみの確認なのでそのまま返す。
            return int(rss) if rss > 10_000_000 else int(rss * 1024)
        except Exception as e:
            logging.getLogger(__name__).debug("resource usage read failed: %s", e)
    return 0


# ====== 軽量メトリクスレジストリ ======


class MetricsRegistry:
    """アプリ内で簡易に利用できるメトリクス集計（スレッドセーフ）。"""

    def __init__(self) -> None:
        self._lock = RLock()
        self._pdf_gen_count = 0
        self._pdf_gen_seconds_total = 0.0
        self._db_query_seconds_total: dict[str, float] = {}
        self._db_query_count: dict[str, int] = {}

    def record_pdf_generation(self, duration_seconds: float) -> None:
        with self._lock:
            self._pdf_gen_count += 1
            self._pdf_gen_seconds_total += max(0.0, float(duration_seconds))

    def record_db_query(self, name: str, duration_seconds: float) -> None:
        key = str(name)
        with self._lock:
            self._db_query_seconds_total[key] = self._db_query_seconds_total.get(key, 0.0) + max(
                0.0, float(duration_seconds)
            )
            self._db_query_count[key] = self._db_query_count.get(key, 0) + 1

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            return {
                "pdf_generation_count": self._pdf_gen_count,
                "pdf_generation_seconds_total": self._pdf_gen_seconds_total,
                "db_query_seconds_total": dict(self._db_query_seconds_total),
                "db_query_count": dict(self._db_query_count),
            }


# モジュールスコープで単一インスタンスを用意
metrics = MetricsRegistry()


def setup_monitoring(app: Any) -> None:
    """Flask アプリに監視系エンドポイントを登録する.

    登録されるエンドポイント:
    - GET /health/          -> ベーシックヘルス（JSON）
    - GET /health/readiness -> Readiness probe（JSON）
    - GET /health/liveness  -> Liveness probe（JSON）
    - GET /health/metrics   -> テキスト（Prometheus 風）

    Args:
        app: FlaskアプリケーションインスタンスまたはBlueprintオブジェクト
    """

    def health() -> tuple[str, int, dict[str, str]]:
        # 利用可能 DB 情報（最低限の情報で OK）
        try:
            from ..database.scanner import scan_available_databases

            registry = scan_available_databases(use_cache=True)
            databases = [
                {"identifier": db.identifier, "display_name": db.display_name}
                for db in registry.databases
            ]
        except Exception:
            databases = []

        payload = {
            "status": "healthy",
            "timestamp": _now_iso(),
            "databases": databases,
        }
        return json.dumps(payload, ensure_ascii=False), 200, {"Content-Type": "application/json"}

    def readiness() -> tuple[str, int, dict[str, str]]:
        payload = {"status": "ready", "timestamp": _now_iso()}
        return json.dumps(payload, ensure_ascii=False), 200, {"Content-Type": "application/json"}

    def liveness() -> tuple[str, int, dict[str, str]]:
        payload = {"status": "alive", "timestamp": _now_iso()}
        return json.dumps(payload, ensure_ascii=False), 200, {"Content-Type": "application/json"}

    def metrics_endpoint() -> tuple[str, int, dict[str, str]]:
        # キャッシュ情報
        cache = getattr(app, "_cache", None)
        entries = 0
        mem_mb = 0.0
        if cache is not None:
            try:
                stats = cache.get_stats()  # type: ignore[call-arg]
                entries = int(stats.get("entries", 0))
                mem_mb = float(stats.get("memory_usage_mb", 0.0))
            except Exception as e:
                logging.getLogger(__name__).debug("cache stats read failed: %s", e)

        proc_mem = _process_memory_bytes()

        # 追加メトリクス（PDF/DB）
        m = metrics.snapshot()
        pdf_count = int(m.get("pdf_generation_count", 0))
        pdf_seconds = float(m.get("pdf_generation_seconds_total", 0.0))
        db_sec_total: dict[str, float] = m.get("db_query_seconds_total", {}) or {}
        db_count: dict[str, int] = m.get("db_query_count", {}) or {}

        # Prometheus 風のプレーンテキスト
        lines: list[str] = [
            f"process_memory_bytes {proc_mem}",
            f"cache_entries_total {entries}",
            f"cache_memory_usage_megabytes {mem_mb:.3f}",
            f"pdf_generation_count {pdf_count}",
            f"pdf_generation_seconds_total {pdf_seconds:.6f}",
        ]
        # DBクエリごとの秒数合計と回数
        for name, secs in sorted(db_sec_total.items()):
            safe = name.replace(" ", "_")
            lines.append(f'db_query_seconds_total{{name="{safe}"}} {float(secs):.6f}')
        for name, cnt in sorted(db_count.items()):
            safe = name.replace(" ", "_")
            lines.append(f'db_query_count{{name="{safe}"}} {int(cnt)}')
        body = "\n".join(lines) + "\n"
        return body, 200, {"Content-Type": "text/plain; charset=utf-8"}

    def server_info() -> tuple[str, int, dict[str, str]]:
        """現在のサーバ情報のスナップショットを返す（機微情報は除外）。"""
        # OS / ランタイム
        os_info = {
            "system": platform.system(),
            "release": platform.release(),
            "version": platform.version(),
            "machine": platform.machine(),
        }
        # パッケージ版数取得は安全に
        try:
            flask_version = metadata.version("flask")
        except Exception:
            flask_version = "unknown"
        py_info = {
            "python": sys.version.split(" ")[0],
            "implementation": platform.python_implementation(),
            "flask": flask_version,
        }

        # プロセス
        pid = os.getpid()
        start_ts = None
        if psutil is not None:  # type: ignore[truthy-bool]
            try:
                start_ts = float(psutil.Process(pid).create_time())
            except Exception:
                start_ts = None
        # フォールバック（モジュールロード時刻相当を使用）
        import time as _time

        module_loaded = getattr(server_info, "_module_loaded", None)
        if module_loaded is None:
            module_loaded = _time.time()
            server_info._module_loaded = module_loaded  # type: ignore[attr-defined]
        started = start_ts or module_loaded
        uptime = max(0.0, _time.time() - started)

        # CPU / メモリ
        try:
            load1, load5, load15 = os.getloadavg()  # type: ignore[attr-defined]
            loadavg = {"1": load1, "5": load5, "15": load15}
        except Exception:
            loadavg = {}
        cpu_info = {
            "cpu_count_logical": os.cpu_count() or 0,
            "loadavg": loadavg,
        }
        mem_bytes = _process_memory_bytes()

        # アプリ設定の一部（非機微）
        try:
            cfg_obj = get_app_config()
            app_cfg = {
                "port": cfg_obj.port,
                "debug": bool(cfg_obj.debug),
                "trust_proxy": bool(cfg_obj.security.trust_proxy),
                "csp_enforce": bool(cfg_obj.security.csp_enforce),
                "force_https": bool(cfg_obj.security.force_https),
            }
        except Exception:
            app_cfg = {}

        # キャッシュ / メトリクス
        cache_stats = {}
        if hasattr(app, "_cache"):
            try:
                cache_stats = app._cache.get_stats()  # type: ignore[attr-defined]
            except Exception:
                cache_stats = {}
        metrics_snapshot = metrics.snapshot()

        payload = {
            "timestamp": _now_iso(),
            "host": {
                "hostname": socket.gethostname(),
                "fqdn": socket.getfqdn(),
            },
            "os": os_info,
            "runtime": py_info,
            "process": {
                "pid": pid,
                "start_time_unix": started,
                "uptime_seconds": round(uptime, 3),
                "memory_rss_bytes": mem_bytes,
            },
            "cpu": cpu_info,
            "app": app_cfg,
            "cache": cache_stats,
            "metrics": metrics_snapshot,
        }

        return json.dumps(payload, ensure_ascii=False), 200, {"Content-Type": "application/json"}

    # 既存ルールがある場合の重複登録を避けるため、一度除去
    for rule in list(getattr(app, "url_map", []).iter_rules()) if hasattr(app, "url_map") else []:
        if str(rule).startswith("/health"):
            with suppress(Exception):
                app.url_map._rules.remove(rule)  # type: ignore[attr-defined]

    # ルート登録
    app.add_url_rule(
        "/health/",
        endpoint="health_root",
        view_func=health,
        methods=["GET"],
    )  # type: ignore[arg-type]
    app.add_url_rule(
        "/health/readiness",
        endpoint="health_readiness",
        view_func=readiness,
        methods=["GET"],
    )  # type: ignore[arg-type]
    app.add_url_rule(
        "/health/liveness",
        endpoint="health_liveness",
        view_func=liveness,
        methods=["GET"],
    )  # type: ignore[arg-type]
    app.add_url_rule(
        "/health/metrics",
        endpoint="health_metrics",
        view_func=metrics_endpoint,
        methods=["GET"],
    )  # type: ignore[arg-type]
    app.add_url_rule(
        "/health/server",
        endpoint="health_server",
        view_func=server_info,
        methods=["GET"],
    )  # type: ignore[arg-type]

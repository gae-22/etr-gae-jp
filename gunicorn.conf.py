"""Render向けGunicorn設定"""

from __future__ import annotations

import multiprocessing
import os

# 基本設定
wsgi_app = "run:app"
bind = f"0.0.0.0:{os.getenv('PORT', '8000')}"

# ワーカー設定
_cpu = multiprocessing.cpu_count() or 2
workers = max(2, min(4, _cpu))  # Render freeプランに合わせて制限
worker_class = "sync"
threads = 2  # メモリ使用量を抑制

# メモリリーク対策
max_requests = 1000
max_requests_jitter = 100
preload_app = True

# タイムアウト設定 - PDF生成対応
timeout = 120
keepalive = 5

# ログ設定
accesslog = "-"
errorlog = "-"
loglevel = "info"

# セキュリティ設定 - 必要最小限
limit_request_line = 4094
limit_request_fields = 100

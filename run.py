from __future__ import annotations

import os

# ローカル開発(run.py)では HTTPS 強制をデフォルトで無効化
# 本番は Gunicorn 経由のためこの設定は影響しない
os.environ.setdefault("FORCE_HTTPS", "0")

from app import create_app

app = create_app()

if __name__ == "__main__":
    use_ssl = os.getenv("DEV_SSL", "0") == "1"
    ssl_ctx = "adhoc" if use_ssl else None
    app.run(host="0.0.0.0", port=8080, debug=False, ssl_context=ssl_ctx)

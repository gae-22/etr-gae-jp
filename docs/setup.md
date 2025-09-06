# セットアップ/運用ガイド

## 前提

-   macOS / Linux（Windows WSL 推奨）
-   Python 3.11+
-   uv（https://github.com/astral-sh/uv）

## 初期設定

1. 依存インストール

```
uv sync
```

2. 開発サーバー

```
uv run python run.py
# 既定: http://localhost:8080
```

3. 本番起動（Gunicorn）

```
uv run gunicorn --config gunicorn.conf.py run:app
# 既定: 0.0.0.0:8000 （PORT 環境変数で変更）
```

Makefile を併用できます:

-   `make run` / `make run-https`（自己署名）
-   `make prod` / `make prod-check`
-   `make ruff` / `make format` / `make check`
-   `make sec-all`（Bandit/Safety/pip-audit）

## 環境変数

主要なもののみ。すべては app/core/config.py を参照。

-   FLASK_SECRET_KEY: セッション暗号鍵（省略時はランダム生成）
-   APP_PASSWORD: アプリ全体の簡易パスワード保護を有効化
-   TRUST_PROXY: 逆プロキシ下（Render/Cloud Run 等）で X-Forwarded-\* を信頼（1/0）
-   SESSION_COOKIE_SECURE: セキュア Cookie（HTTPS 前提。ローカル HTTP は 0 推奨）
-   CSP_ENFORCE: 1 で CSP を強制（0 は Report-Only）
-   FORCE_HTTPS: 1 で HTTPS 強制（run.py では既定 0）
-   COMPRESS_LEVEL, COMPRESS_MIN_SIZE, COMPRESS_MIME_TYPES: HTTP 圧縮設定
-   PORT: Gunicorn バインドポート（既定 8000）
-   GUNICORN_WORKERS, THREADS, TIMEOUT, KEEPALIVE, MAX_REQUESTS(+JITTER)
-   RATE_LIMIT_GENERAL（既定 100）, RATE_LIMIT_PDF（既定 20）
-   DATABASE_PATH, DATABASE_PATH_1400: 既定の DB パス上書き（data/配下から外れないこと）
-   JSON_PATH, JSON_PATH_1400: 既定の JSON パス上書き（プロジェクト内のみ）
-   UPDATES_JSON_PATH: `data/updates.json` の上書き（プロジェクト内のみ）

## データ配置と更新

-   data/ に `targetXXXX.json` などを置くと、起動時に `targetXXXX.sqlite3` が生成/同期されます。
-   API での再スキャン:
    -   `POST /api/databases/invalidate`（CSRF 必須）
    -   続けて `POST /api/databases/rescan` で一覧取得

## セキュリティ

-   /data は HTTP から遮断（views/routes.py の before_request で強制）
-   Talisman による標準ヘッダ付与、ProxyFix、CSP Report-Only 既定
-   CSRF: /api の変更系と HTML POST は CSRF 検証必須
-   監査ログ: PDF 生成の監査ログを logs/pdf.log に出力（GET /api/logs/pdf）
-   レート制限: Flask-Limiter（メトリクスは /health/metrics）

## トラブルシュート

-   PDF 生成で落ちる: フォント初期化の失敗を logs/error.log で確認。app/pdf/font_config.py
-   DB が空/見つからない: data/\*.json の存在、権限、`ensure_database` の実行ログを確認
-   CSRF エラー: `/api/csrf` の発行 → フォーム/ヘッダへの設定漏れ
-   監視: `/health/` `/health/server` を確認

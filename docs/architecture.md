# アーキテクチャ/セキュリティ/監視

## レイヤード構成

-   views/: ルーティング・入力検証・CSRF・レスポンス組み立て
-   services/: ビジネスロジック（クイズ生成、PDF 生成、データ集約）
-   database/: SQLite I/O（db.py）, リポジトリ（repository.py）, 動的スキャナ（scanner.py）
-   core/: 設定、例外、キャッシュ、ロギング、監視、セキュリティ
-   pdf/: フォント初期化、デザイン別ビルダー（default/kobun）、練習帳
-   utils/: パス解決、CSRF、フォーマット

## セキュリティ

-   /data ルート遮断（before_request + 明示ルート 403）
-   Talisman で主要ヘッダ付与（X-Frame-Options, X-Content-Type-Options, Referrer-Policy, Permissions-Policy, HSTS）
-   CSP: 既定 Report-Only。CSP_ENFORCE=1 で強制
-   ProxyFix: TRUST_PROXY=1 時に有効（X-Forwarded-\* を信頼）
-   CSRF: HTML POST と /api の状態変更系に適用
-   レート制限: Flask-Limiter（既定 100/min、PDF 20/min）

## 監視/ヘルス

-   /health/: 簡易ヘルス + 利用可能 DB 概要
-   /health/readiness, /health/liveness: Probe 用
-   /health/metrics: Prometheus 風メトリクス（PDF 生成時間合計、DB クエリ集計、キャッシュ統計）
-   /health/server: 非機微な実行環境スナップショット（OS, Python/Flask, プロセス、設定の一部）

## PDF 生成

-   services/pdf_service.PDFService: subject により design を切替（古文 →kobun、それ以外 →default）
-   pdf/generator\*.py: quiz/answers/combined/practice をビルダーで実装
-   フォント初期化: app.pdf.initialize_fonts() をアプリ起動時に実行

## ログ

-   構造化/監査ログ（audit.pdf ロガー）。GET /api/logs/pdf でフィルタ閲覧
-   ノイズ抑制とマスキングは core/logging_config.py の方針に準拠

## 品質ゲート（推奨）

-   ruff check/format の実行
-   本番前 `make sec-all`（Bandit/Safety/pip-audit）
-   簡易スモーク: `/healthz` / `/health/` / フォーム →PDF 生成

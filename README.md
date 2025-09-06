# 単語テスト PDF ジェネレーター（Flask）

英単語や古文の語彙データから「小テスト（問題/解答）」や「書き取り練習」PDF を生成する Flask アプリ。data/ 配下の JSON/SQLite を自動スキャンし、追加した辞書を即時利用できます。

主な特徴

-   Flask 3 / レイヤード構成（core, database, services, views, pdf, utils）
-   SQLite + WAL + 自動最適化。JSON→SQLite 同期（差分 UPSERT）
-   動的 DB スキャンと 5 分 TTL のスレッドセーフキャッシュ
-   PDF 生成（通常/古文デザイン、問題のみ/解答/合冊/練習）
-   セキュリティヘッダ、CSP、レート制限、/data 直参照禁止
-   監視系: /health/, /health/readiness, /health/liveness, /health/metrics, /health/server

詳細ドキュメント

-   API 仕様（全エンドポイント詳細）: docs/api.md
-   セットアップ/運用: docs/setup.md
-   データとスキャン/スキーマ: docs/data.md
-   アーキテクチャ/セキュリティ/監視: docs/architecture.md

## クイックスタート

前提: Python 3.11+ / uv（PEP 723 準拠の高速パッケージマネージャ）

1. 依存関係インストール

```
uv sync
```

2. 開発サーバー起動（ポート 8080）

```
uv run python run.py
```

3. 本番相当（Gunicorn, 既定ポート 8000）

```
uv run gunicorn --config gunicorn.conf.py run:app
```

Makefile も利用できます（help 一覧）:

```
make help
```

## 主要エンドポイント概要（抜粋）

-   UI/HTML:

    -   GET `/` トップ（フォーム →PDF 生成）
    -   POST `/generate?type=combined|quiz|answers|practice` PDF 返却
    -   GET `/login` / POST `/login` / GET `/logout`（APP_PASSWORD 設定時に保護）
    -   GET `/updates`, `/robots.txt`, `/sitemap.xml`, `/healthz`

-   API（JSON）: 代表のみ。完全版は docs/api.md を参照

    -   GET `/api/csrf` CSRF トークン取得
    -   GET `/api/databases` 利用可能 DB 一覧
    -   GET `/api/databases/<identifier>` DB 詳細
    -   POST `/api/databases/invalidate` レジストリキャッシュ無効化（CSRF 必須）
    -   POST `/api/databases/rescan` data/ を再スキャン（CSRF 必須）
    -   GET `/api/cache/stats` / POST `/api/cache/clear`（CSRF 必須）
    -   POST `/api/quiz/preview` 出題プレビュー（検証/件数計算込み）
    -   GET `/api/routes` ルーティング一覧、GET `/api/metrics` メトリクス JSON
    -   GET `/api/logs/pdf` PDF 生成の監査ログビュー（APP_PASSWORD 時は要ログイン）

-   監視/メトリクス:
    -   GET `/health/`, `/health/readiness`, `/health/liveness`, `/health/metrics`, `/health/server`

注意: `/data` 配下は HTTP アクセス禁止。アプリ内の utils.paths.resolve_data_path 経由でのみ参照。

## データの追加/更新

-   data/ に JSON（例: target1900.json）を置くと起動時に SQLite（target1900.sqlite3）が生成/同期されます。
-   新規/更新反映: `/api/databases/rescan`（または `/api/databases/invalidate` → 自動スキャン）

## 設定の要点

-   主要な環境変数: FLASK*SECRET_KEY, APP_PASSWORD, TRUST_PROXY, SESSION_COOKIE_SECURE,
    CSP_ENFORCE, FORCE_HTTPS, PORT, COMPRESS_LEVEL, GUNICORN*\* など（一覧は docs/setup.md）
-   セキュリティ: Talisman によるセキュリティヘッダ、ProxyFix、CSP（既定は Report-Only）、/data ガード
-   レート制限: デフォルト 100/min。PDF 生成は 20/min（変更可）

## リポジトリ構成（要点）

```
app/
	core/        設定・ログ・キャッシュ・監視・セキュリティ
	database/    SQLite I/O・スキャナ・リポジトリ
	services/    ビジネスロジック（クイズ/PDF/データ集約）
	views/       HTML/JSON エンドポイント
	pdf/         PDFビルダー・フォント初期化
data/          JSON/SQLite 置き場（HTTP公開禁止）
```

より詳しい設計と運用の推奨事項は docs/architecture.md を参照。

## ライセンス

未設定。社内/個人利用前提の場合は適切なライセンスを追加してください。

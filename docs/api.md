# API 仕様（完全版）

このドキュメントは /api 配下と監視系の全エンドポイントを網羅します。応答は特記ない限り JSON（application/json）。セキュリティ/CSRF/認証要件も明示します。

共通ルール

-   ベース URL: アプリのルート
-   認証: APP_PASSWORD が設定されている場合、HTML 系はログインが必要。/api は原則 CSRF ガード（状態変更系）。
-   CSRF: `/api/csrf` で取得。送信は JSON body.key=csrf_token または form.csrf_token または Header `X-CSRF-Token`。
-   レート制限: 既定 100/min。PDF 生成系は 20/min（views 側のデコレーターで適用）。
-   例示のレスポンスは要点のみ。実際は ok: boolean が先頭に含まれます（成功時 ok=true, 失敗時 ok=false）。

## CSRF

GET /api/csrf

-   概要: セッションに CSRF トークンを発行/取得
-   認証: 不要
-   レスポンス: `{ ok: true, csrf_token: string }`

## データベース・レジストリ

GET /api/databases

-   概要: 利用可能 DB の一覧
-   認証: 不要
-   レスポンス:
    -   `databases: Array<{identifier, display_name, subject|null, max_index, total_words}>`

GET /api/databases/{identifier}

-   概要: 単一 DB の詳細
-   404: 該当なし

POST /api/databases/invalidate

-   概要: DB レジストリキャッシュ無効化
-   認証: CSRF 必須（APP_PASSWORD がある場合は先に /login）
-   レスポンス: `message: "database registry cache invalidated"`

POST /api/databases/rescan

-   概要: data/ を再スキャンして一覧を返す
-   認証: CSRF 必須
-   レスポンス: `databases: [...]`（構造は GET と同じ）

## キャッシュ

GET /api/cache/stats

-   概要: アプリ内部キャッシュの統計
-   認証: 不要
-   レスポンス: `cache: { entries, hits, misses, memory_usage_mb, ... }`

POST /api/cache/clear

-   概要: アプリ内部キャッシュを全消去
-   認証: CSRF 必須

## クイズプレビュー

POST /api/quiz/preview

-   概要: フォーム相当のパラメータを検証し、出題をサーバー側で確定して返す（PDF 生成なし）
-   認証: CSRF 必須
-   Content-Type: `application/json` または `application/x-www-form-urlencoded`
-   リクエストボディ:
    -   `start: number (>=1)` 開始番号
    -   `end: number (>=1)` 終了番号（start<=end）
    -   `count: number (>=1)` 出題数（範囲サイズ以下）
    -   `direction: "ja"|"en"|"mix"` 出題方向（既定 ja）
    -   `series: string` DB 識別子（例: "1900", "1400", "kobun" など）
-   バリデーションエラー: 400 `{ ok:false, error:"validation error", details:[...] }`
-   パラメータ不正: 400 `{ ok:false, error:"invalid parameters", max_available:number }`
-   成功レスポンス例:

```
{
  "ok": true,
  "series": "1900",
  "display_name": "Target1900",
  "range": {"start": 100, "end": 199},
  "count": 20,
  "direction": "ja",
  "items": [
    {
      "number": 1,
      "prompt": "ability",
      "meta": "n.",
      "answer": "能力",
      "source_idx": 101
    },
    ...
  ]
}
```

## ルーティングとメトリクス

GET /api/routes

-   概要: アプリの URL マップ一覧（静的除外）
-   認証: 不要

GET /api/metrics

-   概要: 軽量メトリクススナップショット（JSON）
-   内容: `metrics`（PDF/DB 集計）, `cache`（キャッシュ統計）

## PDF 監査ログ

GET /api/logs/pdf

-   概要: PDF 生成の監査ログ（logs/pdf.log）から抽出
-   認証: APP_PASSWORD 設定時はログイン必須
-   クエリ:
    -   `limit` 1..1000, 既定 200
    -   `q` フリーテキスト
    -   `ip`, `series`, `type` 簡易フィルタ（AND）
-   レスポンス: `entries: string[]`（1 行=1 エントリの raw 文字列。JSON/プレーン混在）, `has_more: boolean`

---

# HTML 系エンドポイント（参考）

GET /

-   トップ画面。DB 一覧・最大インデックス・最近の更新表示。CSRF トークンを埋め込み

POST /generate?type=combined|quiz|answers|practice

-   PDF バイトを application/pdf でストリーム返却
-   フォームパラメータ: start,end,count,direction(series 固定も可), series
-   セキュリティ: CSRF 必須、/data ブロック、レート制限（20/min）
-   practice の挙動: 範囲全件、方向は常に ja（左:単語 → 右:書き取り欄）

GET /updates, /robots.txt, /sitemap.xml, /healthz

-   付随ページ/軽量ヘルス

---

# 監視・ヘルスチェック

GET /health/

-   JSON: `{status:"healthy", timestamp, databases:[{identifier, display_name}]}`

GET /health/readiness

-   JSON: `{status:"ready", timestamp}`

GET /health/liveness

-   JSON: `{status:"alive", timestamp}`

GET /health/metrics

-   text/plain（Prometheus 風）。例:

```
process_memory_bytes 12345678
cache_entries_total 42
cache_memory_usage_megabytes 3.125
pdf_generation_count 10
pdf_generation_seconds_total 2.345678
_db_query_seconds_total{...}
_db_query_count{...}
```

GET /health/server

-   JSON: 実行環境/アプリ設定の非機微スナップショット

---

# エラー仕様

-   成功: `{ ok: true, ... }` 形式。
-   失敗: `{ ok: false, error: string, ... }`。バリデーション時は `details` を含むことがある。
-   HTTP ステータス:
    -   400: 入力不正/CSRF 不正
    -   401: 未認証（APP_PASSWORD 有効時）
    -   403: `/data` アクセスなど禁止
    -   404: リソースなし
    -   500: 内部エラー

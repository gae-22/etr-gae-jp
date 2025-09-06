# データとスキャン/スキーマ

## データ配置

-   プロジェクト直下 `data/` に JSON / SQLite を配置
-   HTTP 経由でのアクセスは禁止（/data ルートは 403）

## 動的スキャン

-   app/database/scanner.py の `scan_available_databases()` が data/ の `*.sqlite3|*.sqlite|*.db` を走査
-   スキーマ検証（`words` テーブル必須、`idx, word, meaning` 必須カラム）
-   統計: MAX(idx), COUNT(\*) を取得し `DatabaseRegistry` を構築
-   表示名: DB meta.title → ファイル名から推測（Target1900 等）
-   subject: DB meta.subject → 同名 JSON の `subject`（あれば）
-   キャッシュ: 5 分 TTL 相当（core/cache.CacheManager 経由）。`invalidate_database_cache()` で無効化

## JSON → SQLite 取り込み

-   app/database/db.py の `ensure_database(sqlite, json)` がクロージャを返し、実行時に同期
-   PRAGMA（WAL/キャッシュ/optimize など）を設定
-   スキーマ: `words(idx, word, meaning, part_of_speech, pronunciation, extra)` + `meta(key,value)`
-   対応 JSON 形式:
    1. `{ "1": {...}, "2": {...}, "title": "..." }`
    2. `{ "entries": { "1": {...}, ... }, "title": "..." }`
    3. `{ "list": [ { idx, word|en|term, meaning|ja|jp|japanese, pos|part_of_speech, ipa|pronunciation }, ... ], "title": "..." }`
-   追加スカラーキーは動的に列追加（SQLite ALTER TABLE）し、それ以外は `extra` に JSON で保存
-   UPSERT（ON CONFLICT(idx) DO UPDATE）で再実行にも安全

## リポジトリ API（抜粋）

-   list_range(start,end): idx 昇順で範囲取得
-   list_random_in_range(start,end,limit): 大範囲に強いプローブ抽選で重複なく抽出
-   get_word_count_in_range(start,end): 集計のみ
-   max_index(): MAX(idx)

## 追加のヒント

-   data/\*.json を足すだけで起動時に自動取り込み。`/api/databases/rescan` で即反映
-   大きな JSON でも初回以降は差分 UPSERT のため更新コストを削減

from __future__ import annotations

import json
import random
import sqlite3
import time
from collections.abc import Callable, Generator
from contextlib import contextmanager, suppress
from dataclasses import dataclass
from pathlib import Path

from ..core.monitoring import metrics

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS words (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    idx INTEGER NOT NULL UNIQUE,
    word TEXT NOT NULL,
    meaning TEXT NOT NULL,
    part_of_speech TEXT,
    pronunciation TEXT,
    -- 追加フィールドや複雑構造の退避用
    extra TEXT
);

-- パフォーマンス向上のためのインデックス
CREATE INDEX IF NOT EXISTS ix_words_idx ON words(idx);
CREATE INDEX IF NOT EXISTS ix_words_word ON words(word);
CREATE INDEX IF NOT EXISTS ix_words_meaning ON words(meaning);
CREATE INDEX IF NOT EXISTS ix_words_part_of_speech ON words(part_of_speech);

-- メタ情報格納用の簡易テーブル（例: タイトル）
CREATE TABLE IF NOT EXISTS meta (
    key TEXT PRIMARY KEY,
    value TEXT
);

-- メタテーブル用のインデックス
CREATE INDEX IF NOT EXISTS ix_meta_key ON meta(key);

-- ANALYZE でクエリプランナーの統計情報を更新
ANALYZE;
"""


@dataclass(frozen=True)
class DBConfig:
    path: Path


def ensure_database(sqlite_path: str, json_path: str) -> Callable[[], None]:
    """Return a callable that ensures the SQLite DB exists and is populated.

    App factory等で設定が整ってから実行されるよう、処理は返却クロージャ内に遅延させる。
    """

    # JSONファイル名からDBファイル名を生成
    json_file = Path(json_path)
    json_stem = json_file.stem
    db_dir = Path(sqlite_path).parent
    db_file = db_dir / f"{json_stem}.sqlite3"

    cfg = DBConfig(path=db_file)

    def _ensure() -> None:
        parent = cfg.path.parent
        # Create parent dir only if it exists (mounted) or is relative
        with suppress(PermissionError):
            parent.mkdir(parents=True, exist_ok=True)

        if not parent.exists():
            # データディレクトリが存在しない場合のエラー
            raise FileNotFoundError(
                f"Database directory does not exist and cannot be created: {parent}. "
                "Please ensure the data directory is accessible."
            )

        # DBのスキーマ確立とJSON取り込み（毎回同期、ON CONFLICTで更新）
        with sqlite3.connect(cfg.path, timeout=30.0) as conn:
            conn.execute("PRAGMA journal_mode=WAL;")  # WALモードで並行読み取り性能向上
            conn.execute("PRAGMA synchronous=NORMAL;")  # 安全性とパフォーマンスのバランス
            conn.execute("PRAGMA cache_size=10000;")  # 10MBのキャッシュ
            conn.execute("PRAGMA temp_store=MEMORY;")  # 一時テーブルをメモリに
            conn.execute("PRAGMA mmap_size=268435456;")  # 256MBのメモリマップ
            conn.execute("PRAGMA optimize;")  # 統計情報の更新

            conn.executescript(SCHEMA_SQL)
            # 初回はもちろん、JSONの変更に追随してスキーマ・データを同期
            _import_from_json(conn, json_file)

    return _ensure


def _find_json_file(expected_path: Path) -> Path:
    """JSONファイルを動的に探索する関数

    Args:
        expected_path: 期待されるJSONファイルのパス

    Returns:
        見つかったJSONファイルのパス

    Raises:
        FileNotFoundError: JSONファイルが見つからない場合
    """
    # 1. 期待されるパスが存在する場合はそれを使用
    if expected_path.exists():
        return expected_path

    # 2. ファイル名から検索パターンを生成
    filename = expected_path.name  # target_1400.json など
    stem = expected_path.stem  # target_1400 など

    # 可能な検索場所のリスト
    search_dirs = [
        expected_path.parent,  # 期待されるディレクトリ
        expected_path.parents[1] / "data",  # プロジェクトルート/data
        expected_path.parents[1],  # プロジェクトルート
    ]

    # 可能なファイル名のパターン
    possible_names = [
        filename,  # target_1400.json
        stem.replace("_", "") + ".json",  # target1400.json
        stem.replace("target_", "target") + ".json",  # target1400.json
    ]

    # 各ディレクトリで各パターンを検索
    for search_dir in search_dirs:
        if not search_dir.exists():
            continue
        for name in possible_names:
            candidate = search_dir / name
            if candidate.exists():
                return candidate

    # すべての検索が失敗した場合
    searched_paths = []
    for search_dir in search_dirs:
        for name in possible_names:
            searched_paths.append(str(search_dir / name))

    raise FileNotFoundError(f"JSON data not found. Searched paths: {', '.join(searched_paths)}")


def _import_from_json(conn: sqlite3.Connection, json_file: Path) -> None:
    # JSONファイルを動的に探索
    actual_json_file = _find_json_file(json_file)

    with actual_json_file.open("r", encoding="utf-8") as f:
        data = json.load(f)

    # 許容フォーマット:
    # 1) { "1": {...}, "2": {...}, ..., "title": "..." }
    # 2) { "entries": { "1": {...}, ... }, "title": "..." }
    # 3) { "list": [ {"idx":1, ...}, ... ], "title": "..." }
    # キー名称の変更にも対応:
    #   ja/japanese -> meaning,
    #   en/term -> word,
    #   pos -> part_of_speech,
    #   ipa/pron -> pronunciation

    title: str | None = None
    if isinstance(data, dict):
        title = data.get("title") if isinstance(data.get("title"), str) else None

    # 既知のカラム
    base_columns = ["idx", "word", "meaning", "part_of_speech", "pronunciation"]

    # スキーマに存在するカラムを取得
    def _existing_columns() -> set[str]:
        cur = conn.execute("PRAGMA table_info(words)")
        return {str(row[1]) for row in cur.fetchall()}

    def _to_scalar_text(v: object) -> str:
        if v is None:
            return ""
        if isinstance(v, str | int | float | bool):
            return str(v)
        # 非スカラーはJSON化して返す（呼び出し側でextraへ格納する想定）
        return json.dumps(v, ensure_ascii=False)

    def _normalize_item(item: dict) -> tuple[str, str, str | None, str | None, dict, dict]:
        # word / meaning / part_of_speech / pronunciation を各種別名から吸収
        word_aliases = ["word", "en", "term"]
        meaning_aliases = ["meaning", "ja", "jp", "japanese", "translation"]
        pos_aliases = ["part_of_speech", "pos", "partOfSpeech"]
        pron_aliases = ["pronunciation", "pron", "ipa", "phonetic"]

        def pick(keys: list[str]) -> object | None:
            for k in keys:
                if k in item and item[k] is not None:
                    return item[k]
            return None

        w = _to_scalar_text(pick(word_aliases) or "").strip()
        m = _to_scalar_text(pick(meaning_aliases) or "").strip()
        p_raw = pick(pos_aliases)
        pr_raw = pick(pron_aliases)
        p = _to_scalar_text(p_raw) if p_raw is not None else None
        pr = _to_scalar_text(pr_raw) if pr_raw is not None else None

        # 追加スカラーフィールド（上記以外でスカラー）の抽出
        known = set(word_aliases + meaning_aliases + pos_aliases + pron_aliases)
        extras_scalar: dict[str, str] = {}
        extras_complex: dict[str, object] = {}
        for k, v in item.items():
            if k in known:
                continue
            if isinstance(v, str | int | float | bool) or v is None:
                extras_scalar[k] = _to_scalar_text(v)
            else:
                extras_complex[k] = v

        return w, m, p, pr, extras_scalar, extras_complex

    # 取り込み対象を一次配列化
    items: list[tuple[int, dict]] = []

    def add_row(idx: int, item: dict) -> None:
        items.append((idx, item))

    if isinstance(data, dict) and isinstance(data.get("entries"), dict):
        # entries: { "1": {...}, ... }
        for key, item in data["entries"].items():
            try:
                idx = int(key)
            except (TypeError, ValueError):
                continue
            if not isinstance(item, dict):
                continue
            add_row(idx, item)
    elif isinstance(data, dict) and isinstance(data.get("list"), list):
        # list: [ { idx, word, meaning, ... }, ... ]
        for item in data["list"]:
            if not isinstance(item, dict):
                continue
            try:
                idx = int(item.get("idx"))
            except (TypeError, ValueError):
                continue
            add_row(idx, item)
    elif isinstance(data, dict):
        # 旧形式: トップレベルに数値キーが並ぶ。非数値キーは読み飛ばす（title等）
        for key, item in data.items():
            try:
                idx = int(key)
            except (TypeError, ValueError):
                continue
            if not isinstance(item, dict):
                continue
            add_row(idx, item)
    # 不明フォーマットはスキップ（itemsが空のまま）

    # 追加すべき拡張カラムを決定（スカラーのみ列化、それ以外はextraへ集約）
    extra_columns: set[str] = set()
    normalized_rows: list[tuple[int, str, str, str | None, str | None, dict[str, str], dict]] = []
    for idx, item in items:
        w, m, p, pr, extras_scalar, extras_complex = _normalize_item(item)
        normalized_rows.append((idx, w, m, p, pr, extras_scalar, extras_complex))
        extra_columns.update(extras_scalar.keys())

    # wordsテーブルに不足している拡張カラムがあれば追加
    existing = _existing_columns()
    # 既知（base_columns, extra）以外で新規のみ追加
    for col in sorted(extra_columns):
        if col in existing or col in base_columns or col == "extra":
            continue
        # SQLite の識別子として安全な形にして追加
        # 許可: 英数字とアンダースコアのみ。それ以外は除去し先頭が数字なら接頭辞を付与。
        raw = col.strip().replace(" ", "_")
        safe_col = "".join(ch for ch in raw if (ch.isalnum() or ch == "_"))
        if not safe_col:
            safe_col = "ext_field"
        if safe_col[0].isdigit():
            safe_col = f"f_{safe_col}"
        try:
            conn.execute(f"ALTER TABLE words ADD COLUMN {safe_col} TEXT")
        except sqlite3.Error:
            # 競合や無効名の場合は ext_ プレフィックスで退避
            fallback = f"ext_{safe_col}"
            if fallback not in existing:
                conn.execute(f"ALTER TABLE words ADD COLUMN {fallback} TEXT")
            # 列名衝突を避けるため、マップも更新
            if col != fallback:
                # 既存マッピングをext_名へ寄せる
                extra_columns.remove(col)
                extra_columns.add(fallback)
                # 正規化済み行のキー差し替え
                for i, (i_idx, i_w, i_m, i_p, i_pr, i_es, i_ec) in enumerate(normalized_rows):
                    if col in i_es:
                        i_es[fallback] = i_es.pop(col)
                        normalized_rows[i] = (i_idx, i_w, i_m, i_p, i_pr, i_es, i_ec)

    # 動的UPSERTのための列集合
    all_insert_cols: list[str] = []
    all_insert_cols.extend(base_columns)
    all_insert_cols.extend(
        sorted([c for c in extra_columns if c not in base_columns and c != "extra"])
    )
    all_insert_cols.append("extra")

    placeholders = ",".join(["?"] * len(all_insert_cols))
    update_set = ",".join([f"{c}=excluded.{c}" for c in all_insert_cols if c != "idx"])
    # Using parameterized queries with placeholders - safe from SQL injection
    # nosec B608: The query uses placeholders for all values; column names are from validated schema
    sql = (
        f"INSERT INTO words ({','.join(all_insert_cols)}) VALUES ({placeholders}) "  # nosec B608
        f"ON CONFLICT(idx) DO UPDATE SET {update_set}"  # nosec B608
    )

    # 行データの構築と投入
    to_insert: list[tuple] = []
    for idx, w, m, p, pr, extras_scalar, extras_complex in normalized_rows:
        row_map: dict[str, object] = {
            "idx": idx,
            "word": w,
            "meaning": m,
            "part_of_speech": p,
            "pronunciation": pr,
        }
        # 拡張列の値
        for col in all_insert_cols:
            if col in ("idx", "word", "meaning", "part_of_speech", "pronunciation", "extra"):
                continue
            row_map[col] = extras_scalar.get(col, "")
        # 複雑構造はextraへまとめて保存
        extra_obj: dict[str, object] = extras_complex.copy()
        # スカラーでも列化しなかったものがあればextraへ（通常は無し）
        extra_json = json.dumps(extra_obj, ensure_ascii=False) if extra_obj else ""
        row_map["extra"] = extra_json
        to_insert.append(tuple(row_map.get(c, "") for c in all_insert_cols))

    if to_insert:
        conn.executemany(sql, to_insert)
        conn.commit()

    # タイトルがあればメタテーブルに保存
    if title:
        conn.execute("INSERT OR REPLACE INTO meta (key, value) VALUES (?, ?)", ("title", title))
        conn.commit()


@contextmanager
def get_connection(sqlite_path: str) -> Generator[sqlite3.Connection, None, None]:
    """データベース接続のコンテキストマネージャー."""
    conn = sqlite3.connect(sqlite_path, timeout=30.0)
    conn.execute("PRAGMA journal_mode=WAL;")  # WALモードでパフォーマンス向上
    conn.execute("PRAGMA synchronous=NORMAL;")  # 同期モード
    conn.execute("PRAGMA cache_size=10000;")  # キャッシュサイズ
    conn.execute("PRAGMA temp_store=memory;")  # 一時データをメモリに
    try:
        yield conn
    finally:
        conn.close()


def query_words_in_range(
    sqlite_path: str, start_idx: int, end_idx: int
) -> list[tuple[int, str, str, str | None, str | None]]:
    """指定範囲の単語データを効率的に取得."""
    t0 = time.perf_counter()
    sql = (
        "SELECT idx, word, meaning, part_of_speech, pronunciation FROM words "
        "WHERE idx BETWEEN ? AND ? ORDER BY idx ASC"
    )
    with get_connection(sqlite_path) as conn:
        cur = conn.execute(sql, (start_idx, end_idx))
        rows = [(int(r[0]), str(r[1]), str(r[2]), r[3], r[4]) for r in cur.fetchall()]
    metrics.record_db_query("query_words_in_range", time.perf_counter() - t0)
    return rows


def query_random_words_in_range(
    sqlite_path: str, start_idx: int, end_idx: int, limit: int
) -> list[tuple[int, str, str, str | None, str | None]]:
    """Large-range friendly random sampling using indexed probes.

    Strategy:
    - Count rows in range; if small, fallback to sequential fetch.
    - Otherwise, probe random target idx and fetch the next existing row via index.
    - Deduplicate until limit is reached or attempts exhausted.
    """
    if limit <= 0:
        return []
    t0 = time.perf_counter()

    with get_connection(sqlite_path) as conn:
        cur = conn.execute(
            "SELECT COUNT(*), MIN(idx), MAX(idx) FROM words WHERE idx BETWEEN ? AND ?",
            (start_idx, end_idx),
        )
        row = cur.fetchone()
        if not row:
            return []
        count, min_idx, max_idx = row[0] or 0, row[1], row[2]
        if count <= 0 or min_idx is None or max_idx is None:
            return []
        if count <= limit:
            # Fetch all when the range is small enough
            cur2 = conn.execute(
                (
                    "SELECT idx, word, meaning, part_of_speech, pronunciation FROM words "
                    "WHERE idx BETWEEN ? AND ? ORDER BY idx"
                ),
                (start_idx, end_idx),
            )
            return [(int(r[0]), str(r[1]), str(r[2]), r[3], r[4]) for r in cur2.fetchall()]

        seen: set[int] = set()
        results: list[tuple[int, str, str, str | None, str | None]] = []
        # Cap attempts to avoid infinite loops on highly gappy ranges
        max_attempts = max(limit * 10, 50)
        attempts = 0

        while len(results) < min(limit, count) and attempts < max_attempts:
            attempts += 1
            target = random.randint(int(min_idx), int(max_idx))
            # Try to find the next available idx >= target within range
            cur3 = conn.execute(
                (
                    "SELECT idx, word, meaning, part_of_speech, pronunciation FROM words "
                    "WHERE idx BETWEEN ? AND ? AND idx >= ? ORDER BY idx LIMIT 1"
                ),
                (start_idx, end_idx, target),
            )
            r = cur3.fetchone()
            if r is None:
                # Wrap-around to the start of the range
                cur4 = conn.execute(
                    (
                        "SELECT idx, word, meaning, part_of_speech, pronunciation FROM words "
                        "WHERE idx BETWEEN ? AND ? ORDER BY idx LIMIT 1"
                    ),
                    (start_idx, end_idx),
                )
                r = cur4.fetchone()
                if r is None:
                    break
            idx = int(r[0])
            if idx in seen:
                continue
            seen.add(idx)
            results.append((idx, str(r[1]), str(r[2]), r[3], r[4]))

    metrics.record_db_query("query_random_words_in_range_fast", time.perf_counter() - t0)
    return results


def query_max_index(sqlite_path: str) -> int:
    """最大インデックスを取得（キャッシュ対応）."""
    t0 = time.perf_counter()
    with get_connection(sqlite_path) as conn:
        cur = conn.execute("SELECT MAX(idx) FROM words")
        row = cur.fetchone()
    metrics.record_db_query("query_max_index", time.perf_counter() - t0)
    return int(row[0]) if row and row[0] is not None else 0


def query_word_count_in_range(sqlite_path: str, start_idx: int, end_idx: int) -> int:
    """指定範囲の単語数を効率的に取得."""
    t0 = time.perf_counter()
    sql = "SELECT COUNT(*) FROM words WHERE idx BETWEEN ? AND ?"
    with get_connection(sqlite_path) as conn:
        cur = conn.execute(sql, (start_idx, end_idx))
        row = cur.fetchone()
    metrics.record_db_query("query_word_count_in_range", time.perf_counter() - t0)
    return int(row[0]) if row and row[0] is not None else 0

"""データディレクトリ内のデータベースファイルを動的にスキャンする機能."""

from __future__ import annotations

import logging
import sqlite3
from dataclasses import dataclass
from pathlib import Path
from typing import NamedTuple

from ..core.cache import cache_manager
from ..utils.paths import get_data_dir

logger = logging.getLogger(__name__)


class DatabaseInfo(NamedTuple):
    """データベース情報を保持するタプル."""

    file_path: Path
    display_name: str
    identifier: str
    max_index: int
    total_words: int
    subject: str | None


@dataclass(frozen=True)
class DatabaseRegistry:
    """利用可能なデータベースの登録情報."""

    databases: list[DatabaseInfo]

    def get_by_identifier(self, identifier: str) -> DatabaseInfo | None:
        """識別子でデータベース情報を取得.

        Args:
            identifier: データベース識別子

        Returns:
            DatabaseInfo | None: マッチするデータベース情報、存在しない場合はNone
        """
        return next((db for db in self.databases if db.identifier == identifier), None)

    def get_identifiers(self) -> list[str]:
        """利用可能な識別子のリストを取得.

        Returns:
            list[str]: データベース識別子のリスト
        """
        return [db.identifier for db in self.databases]


def _extract_display_name(filename: str) -> str:
    """ファイル名から表示名を抽出.

    Args:
        filename: データベースファイル名

    Returns:
        str: 表示用の名前
    """
    # target1900.sqlite3 -> Target1900
    # vocabulary_basic.sqlite3 -> Vocabulary Basic
    # vocabulary_words.sqlite3 -> Vocabulary Words
    stem = filename.replace(".sqlite3", "").replace(".db", "")

    # target + 数字のパターン
    if stem.startswith("target") and stem[6:].isdigit():
        return f"Target{stem[6:]}"

    # アンダースコアをスペースに変換して単語の頭文字を大文字に
    return " ".join(word.capitalize() for word in stem.split("_"))


def _read_meta_value(db_path: Path, key: str) -> str | None:
    """DB内のmetaテーブルから任意キーの値を取得.

    Args:
        db_path: データベースファイルのパス
        key: 取得するメタデータキー

    Returns:
        str | None: メタデータの値、存在しない場合はNone
    """
    try:
        with sqlite3.connect(db_path) as conn:
            cur = conn.cursor()
            cur.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='meta'")
            if not cur.fetchone():
                return None
            cur.execute("SELECT value FROM meta WHERE key=? LIMIT 1", (key,))
            row = cur.fetchone()
            if row and row[0]:
                return str(row[0])
    except sqlite3.Error:
        return None
    return None


def _read_title_from_db(db_path: Path) -> str | None:
    """DB内のmetaテーブルからtitleを取得（存在すれば優先）.

    Args:
        db_path: データベースファイルのパス

    Returns:
        str | None: タイトル、存在しない場合はNone
    """
    return _read_meta_value(db_path, "title")


def _read_subject_from_db(db_path: Path) -> str | None:
    """DB内のmetaテーブルからsubjectを取得（存在すれば優先）.

    Args:
        db_path: データベースファイルのパス

    Returns:
        str | None: 科目名、存在しない場合はNone
    """
    return _read_meta_value(db_path, "subject")


def _read_subject_from_json(db_path: Path) -> str | None:
    """同名JSONのルートにあるsubjectキーを取得（なければNone）.

    Args:
        db_path: データベースファイルのパス

    Returns:
        str | None: JSONから取得した科目名、存在しない場合はNone
    """
    try:
        from json import load

        # data/ 以下で同じstemのJSONを探す（例: target1900.sqlite3 -> target1900.json）
        stem = db_path.stem
        json_path = get_data_dir() / f"{stem}.json"
        if not json_path.exists():
            return None
        with json_path.open("r", encoding="utf-8") as f:
            obj = load(f)
        subj = obj.get("subject") if isinstance(obj, dict) else None
        return str(subj) if subj else None
    except Exception:
        return None


def _extract_identifier(filename: str) -> str:
    """ファイル名から一意の識別子を抽出.

    Args:
        filename: データベースファイル名

    Returns:
        str: 一意の識別子
    """
    # target1900.sqlite3 -> 1900
    # target1400.sqlite3 -> 1400
    # vocabulary_basic.sqlite3 -> vocabulary_basic
    stem = filename.replace(".sqlite3", "").replace(".db", "")

    # target + 数字のパターン
    if stem.startswith("target") and stem[6:].isdigit():
        return stem[6:]

    return stem


def _validate_database_schema(db_path: Path) -> bool:
    """データベーススキーマが期待される形式か検証.

    Args:
        db_path: データベースファイルのパス

    Returns:
        bool: 有効なスキーマの場合True
    """
    try:
        with sqlite3.connect(db_path) as conn:
            cursor = conn.cursor()

            # words テーブルの存在確認
            cursor.execute("""
                SELECT name FROM sqlite_master
                WHERE type='table' AND name='words'
            """)
            if not cursor.fetchone():
                logger.warning(f"Database {db_path} missing 'words' table")
                return False

            # 必要なカラムの存在確認
            cursor.execute("PRAGMA table_info(words)")
            columns = [row[1] for row in cursor.fetchall()]
            required_columns = {"idx", "word", "meaning"}

            missing_columns = required_columns - set(columns)
            if missing_columns:
                logger.warning(f"Database {db_path} missing columns: {missing_columns}")
                return False

            return True
    except sqlite3.Error as e:
        logger.error(f"Database validation error for {db_path}: {e}")
        return False


def _get_database_stats(db_path: Path) -> tuple[int, int]:
    """データベースの統計情報（最大インデックス、総単語数）を取得.

    Args:
        db_path: データベースファイルのパス

    Returns:
        tuple[int, int]: (最大インデックス, 総単語数) のタプル
    """
    try:
        with sqlite3.connect(db_path) as conn:
            cursor = conn.cursor()

            # 統計情報を一度のクエリで取得
            cursor.execute("""
                SELECT MAX(idx), COUNT(*) FROM words
            """)
            result = cursor.fetchone()

            max_index = result[0] if result and result[0] else 0
            total_words = result[1] if result and result[1] else 0

            return max_index, total_words
    except sqlite3.Error as e:
        logger.error(f"Failed to get database stats for {db_path}: {e}")
        return 0, 0


def scan_available_databases(use_cache: bool = True) -> DatabaseRegistry:
    """データディレクトリ内の利用可能なデータベースファイルをスキャン.

    Args:
        use_cache: キャッシュを使用するかどうか

    Returns:
        DatabaseRegistry: スキャンされたデータベースのレジストリ
    """
    # キャッシュから取得を試行
    if use_cache:
        cached_registry = cache_manager.get_database_registry()
        if cached_registry is not None:
            logger.debug("Using cached database registry")
            return cached_registry

    logger.info("Scanning available databases...")
    data_dir = get_data_dir()
    databases: list[DatabaseInfo] = []

    # SQLiteファイルを検索
    sqlite_patterns = ["*.sqlite3", "*.sqlite", "*.db"]
    for pattern in sqlite_patterns:
        for db_file in data_dir.glob(pattern):
            if not db_file.is_file():
                continue

            logger.debug(f"Checking database: {db_file}")

            # スキーマ検証
            if not _validate_database_schema(db_file):
                logger.warning(f"Invalid schema for database: {db_file}")
                continue

            # 統計情報取得
            max_index, total_words = _get_database_stats(db_file)
            if total_words == 0:  # 空のデータベースは除外
                logger.warning(f"Empty database excluded: {db_file}")
                continue

            # データベース情報を作成（JSONのtitleがあれば優先）
            display_name = _read_title_from_db(db_file) or _extract_display_name(db_file.name)
            identifier = _extract_identifier(db_file.name)

            # 科目(subject)は DB の meta もしくは対応JSONから取得
            subject = _read_subject_from_db(db_file) or _read_subject_from_json(db_file)

            db_info = DatabaseInfo(
                file_path=db_file,
                display_name=display_name,
                identifier=identifier,
                max_index=max_index,
                total_words=total_words,
                subject=subject,
            )
            databases.append(db_info)
            logger.info(f"Added database: {display_name} ({total_words} words)")

    # 識別子でソート
    databases.sort(key=lambda x: x.identifier)

    registry = DatabaseRegistry(databases=databases)

    # キャッシュに保存
    if use_cache:
        cache_manager.set_database_registry(registry)
        logger.debug("Database registry cached")

    return registry


def get_default_database_identifier() -> str | None:
    """デフォルトのデータベース識別子を取得.

    Returns:
        str | None: デフォルトの識別子、利用可能なデータベースがない場合はNone
    """
    registry = scan_available_databases()

    # Target1900が存在すればそれを優先
    if "1900" in registry.get_identifiers():
        return "1900"

    # なければ最初のデータベース
    identifiers = registry.get_identifiers()
    return identifiers[0] if identifiers else None


def invalidate_database_cache() -> None:
    """データベースキャッシュを無効化（データベース更新時に使用）.

    データベースファイルが追加・更新された際に呼び出して
    キャッシュされたレジストリを無効化する。
    """
    cache_manager.delete("database_registry")
    logger.info("Database cache invalidated")

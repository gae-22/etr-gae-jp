"""データアクセス集約サービス"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from functools import lru_cache

from ..core.exceptions import DatabaseError, ErrorContext
from ..database.repository import WordRepository
from ..database.scanner import (
    DatabaseRegistry,
    get_default_database_identifier,
    scan_available_databases,
)
from ..models import Series
from ..utils.paths import resolve_data_path

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class IndexData:
    """インデックスページ用のデータコンテナ"""

    registry: DatabaseRegistry
    max_idx_map: dict[str, int]
    default_identifier: str | None


@lru_cache(maxsize=1)
def get_index_data() -> IndexData:
    """トップページに必要なDB情報を取得する.

    Returns:
        IndexData: レジストリ、最大インデックス、デフォルト識別子を含むデータ

    Raises:
        DatabaseError: データベーススキャンに失敗した場合
    """
    with ErrorContext(logger.error, {"function": "get_index_data"}):
        registry = scan_available_databases()
        max_idx_map: dict[str, int] = {db.identifier: db.max_index for db in registry.databases}
        default_identifier = get_default_database_identifier()

        return IndexData(
            registry=registry,
            max_idx_map=max_idx_map,
            default_identifier=default_identifier,
        )


def get_repository(series_id: str) -> WordRepository:
    """シリーズIDからWordRepositoryを取得する.

    Args:
        series_id: データベース識別子

    Returns:
        WordRepository: 対応するWordRepositoryインスタンス

    Raises:
        DatabaseError: データベースが見つからない場合または作成に失敗した場合
    """
    with ErrorContext(logger.error, {"function": "get_repository", "series_id": series_id}):
        try:
            series = Series.from_identifier(series_id)
            if series:
                db_path = resolve_data_path("db", series)
            else:
                db_path = resolve_data_path("db", custom_identifier=series_id)

            return WordRepository(db_path)

        except Exception as e:
            raise DatabaseError(
                f"Failed to get repository for series: {series_id}",
                details={"series_id": series_id, "error": str(e)},
            ) from e


@lru_cache(maxsize=128)
def get_display_name(series_id: str) -> str:
    """シリーズIDの表示名を取得する.

    Args:
        series_id: データベース識別子

    Returns:
        str: 表示用の名前（取得失敗時は "Target{series_id}" 形式にフォールバック）
    """
    with ErrorContext(logger.warning, {"function": "get_display_name", "series_id": series_id}):
        try:
            registry = scan_available_databases()
            db_info = registry.get_by_identifier(series_id)
            return db_info.display_name if db_info else f"Target{series_id}"
        except Exception:
            return f"Target{series_id}"

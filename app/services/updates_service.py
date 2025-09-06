from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from ..core.cache import cache_manager
from ..utils.paths import resolve_updates_json_path

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class UpdateEntry:
    date: str
    title: str
    details: tuple[str, ...]
    tags: tuple[str, ...] | None = None
    link: str | None = None

    @property
    def date_obj(self) -> datetime:
        try:
            return datetime.fromisoformat(self.date)
        except Exception:  # noqa: BLE001 - フォールバックとして現在時刻
            return datetime.min


CACHE_KEY = "updates_json_entries_v1"


def _parse_entries(raw: list[dict[str, Any]]) -> list[UpdateEntry]:
    entries: list[UpdateEntry] = []
    for item in raw:
        try:
            details_val = item.get("details") or []
            if isinstance(details_val, str):
                details_list = [details_val]
            else:
                details_list = [str(x) for x in details_val]
            tags_val = item.get("tags")
            tags_list = None
            if tags_val is not None:
                if isinstance(tags_val, str):
                    tags_list = (tags_val,)
                else:
                    tags_list = tuple(str(x) for x in tags_val)

            entry = UpdateEntry(
                date=str(item.get("date") or ""),
                title=str(item.get("title") or ""),
                details=tuple(details_list),
                tags=tags_list,
                link=str(item.get("link")) if item.get("link") else None,
            )
            entries.append(entry)
        except Exception as e:  # noqa: BLE001 - 破損レコードはスキップ
            logger.warning("Invalid update entry skipped: %s", e)
    # 日付降順で並べ替え
    entries.sort(key=lambda x: x.date_obj, reverse=True)
    return entries


def load_updates(force_refresh: bool = False) -> list[UpdateEntry]:
    """更新履歴を取得（5分キャッシュ）。

    Returns:
        list[UpdateEntry]: 更新履歴の配列（降順）
    """
    if not force_refresh:
        cached = cache_manager.get(CACHE_KEY)
        if cached is not None:
            return cached  # type: ignore[return-value]

    path = resolve_updates_json_path()
    try:
        with path.open("r", encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, list):
            raise ValueError("updates.json must be a JSON array")
        entries = _parse_entries(data)
        cache_manager.set(CACHE_KEY, entries, ttl=300.0)
        return entries
    except FileNotFoundError:
        logger.info("updates.json not found at %s; returning empty list", path)
    except Exception as e:  # noqa: BLE001
        logger.error("Failed to load updates.json: %s", e)
    # フォールバック（空）
    entries: list[UpdateEntry] = []
    cache_manager.set(CACHE_KEY, entries, ttl=120.0)
    return entries

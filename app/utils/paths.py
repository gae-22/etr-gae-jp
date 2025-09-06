from __future__ import annotations

import os
from pathlib import Path
from typing import Literal

from ..models import Series


def _project_root() -> Path:
    """プロジェクトのルートディレクトリパスを取得.

    Returns:
        Path: プロジェクトルートディレクトリの絶対パス
    """
    return Path(__file__).resolve().parents[2]


def _persist_dir() -> Path:
    """データ永続化ディレクトリのパスを取得.

    Returns:
        Path: プロジェクトルート配下のdataディレクトリパス
    """
    return _project_root() / "data"


def get_data_dir() -> Path:
    """データ格納ディレクトリ（./data）を返す公開API.

    Returns:
        Path: データ格納用ディレクトリのパス
    """
    return _persist_dir()


def get_all_json_files() -> list[Path]:
    """data配下にある全てのJSONファイルを列挙する.

    - data/フォルダ内のみを対象とし、プロジェクトルートは除外
    - 重複を避けるために絶対パスで一意化
    - 設定ファイルや非単語データファイルは除外

    Returns:
        list[Path]: JSONファイルのパスリスト
    """
    project_root = _project_root()
    data_dir = project_root / "data"

    # 除外するファイル名パターン（設定ファイル等）
    excluded_patterns = {
        ".prettierrc",
        "package.json",
        "tsconfig.json",
        "pyproject.toml",  # これはJSONじゃないが念のため
        "fonts.json",
        ".vscode",
        "config",
        "settings",
    }

    results: list[Path] = []

    # data/フォルダのみを検索対象とする
    if data_dir.exists():
        for p in data_dir.glob("*.json"):
            # 除外パターンをチェック
            if any(pattern in p.name.lower() for pattern in excluded_patterns):
                continue

            results.append(p.resolve())

    return results


def resolve_data_path(
    kind: Literal["db", "json"], series: Series = Series.T1900, custom_identifier: str | None = None
) -> Path:
    """Return a secured absolute path for internal data access.

    - kind="db": always anchored under the persistent data dir (./data)
    - kind="json": defaults to repo's data/target_1900.json (or project root fallback),
      and must remain within the project directory for safety.
    - custom_identifier: カスタムデータベース識別子（動的DB選択時）

    Raises PermissionError when a provided env path escapes allowed roots.
    """

    project_root = _project_root().resolve()
    data_dir = _persist_dir().resolve()

    if kind == "db":
        if custom_identifier:
            # カスタム識別子が指定された場合は動的に検索
            from ..database.scanner import scan_available_databases

            registry = scan_available_databases()
            db_info = registry.get_by_identifier(custom_identifier)
            if db_info:
                return db_info.file_path
            # 見つからない場合はデフォルトにフォールバック

        # Default DB path name (JSONファイルから動的に生成)
        available_json_files = get_all_json_files()

        # SeriesをJSONファイルにマッピング
        json_file = None
        for file_path in available_json_files:
            # target1400.json -> 1400, target1900.json -> 1900 のようにマッピング
            if f"target{series.value}.json" == file_path.name:
                json_file = file_path
                break

        if json_file:
            # JSONファイルのstemを使ってDBファイル名を生成
            json_stem = json_file.stem
            default_db = data_dir / f"{json_stem}.sqlite3"
        else:
            # JSONファイルが見つからない場合はエラー
            raise FileNotFoundError(f"No JSON file found for series {series.value}")

        # 環境変数から設定を読み込み、なければデフォルトパスを使用
        env_key = "DATABASE_PATH_1400" if series == Series.T1400 else "DATABASE_PATH"
        raw = os.getenv(env_key, str(default_db))
        p = Path(raw)
        # If relative, anchor to data_dir
        p = (data_dir / p).resolve() if not p.is_absolute() else p.resolve()
        # Enforce that DB lives under persistent data dir only
        if not str(p).startswith(str(data_dir)) and not str(p).startswith(str(_project_root())):
            raise PermissionError(
                f"DATABASE_PATH is outside allowed directory: {p} (allowed base: {data_dir})"
            )
        return p

    if kind == "json":
        # 動的にJSONファイルを検出
        available_json_files = get_all_json_files()

        # SeriesをJSONファイルにマッピング
        default_json = None
        for file_path in available_json_files:
            # target1400.json -> 1400, target1900.json -> 1900 のようにマッピング
            if f"target{series.value}.json" == file_path.name:
                default_json = file_path
                break

        if default_json:
            pass  # default_json is already set
        else:
            # JSONファイルが見つからない場合はエラー
            raise FileNotFoundError(f"No JSON file found for series {series.value}")

        # 環境変数から設定を読み込み、なければデフォルトパスを使用
        env_key = "JSON_PATH_1400" if series == Series.T1400 else "JSON_PATH"
        raw = os.getenv(env_key, str(default_json))
        p = Path(raw)
        # If relative, anchor to project root
        p = (project_root / p).resolve() if not p.is_absolute() else p.resolve()
        # Enforce that JSON is within the project directory
        if not str(p).startswith(str(project_root)):
            raise PermissionError(
                f"JSON_PATH must be inside project directory: {p} (project root: {project_root})"
            )
        return p

    raise ValueError(f"Unknown kind: {kind}")


def resolve_updates_json_path() -> Path:
    """更新履歴JSONのパスを返す（プロジェクトルート配下固定）。

    優先順位:
      1) 環境変数 UPDATES_JSON_PATH
      2) ./data/updates.json

    セキュリティのため、プロジェクトルート外は拒否。
    """
    project_root = _project_root().resolve()
    default_path = project_root / "data" / "updates.json"
    raw = os.getenv("UPDATES_JSON_PATH", str(default_path))
    p = Path(raw)
    p = (project_root / p).resolve() if not p.is_absolute() else p.resolve()
    if not str(p).startswith(str(project_root)):
        msg = (
            "UPDATES_JSON_PATH must be inside project directory: "
            f"{p} (project root: {project_root})"
        )
        raise PermissionError(msg)
    return p

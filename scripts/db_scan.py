from __future__ import annotations

from app.database.scanner import scan_available_databases


def main() -> int:
    """データベーススキャンを実行してコンソールに結果を出力.

    Returns:
        int: 終了コード（0: 正常終了）
    """
    reg = scan_available_databases(use_cache=False)
    if not reg.databases:
        print("No databases found under data/")
        return 0

    print("identifier\tdisplay_name\twords\tmax_idx\tpath")
    for db in reg.databases:
        print(
            f"{db.identifier}\t{db.display_name}\t{db.total_words}\t{db.max_index}\t{db.file_path}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

from __future__ import annotations

from app.database.scanner import invalidate_database_cache


def main() -> int:
    invalidate_database_cache()
    print("Database cache invalidated")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

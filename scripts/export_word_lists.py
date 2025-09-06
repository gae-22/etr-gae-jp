from __future__ import annotations

import json
import sys
from pathlib import Path

# Ensure project root is on sys.path for local imports when run as a script
_THIS_FILE = Path(__file__).resolve()
_PROJECT_ROOT = _THIS_FILE.parents[1]
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

# Reuse project utilities to locate data files
from app.utils.paths import _project_root, get_all_json_files  # noqa: E402


def is_word_dataset(payload: object) -> bool:
    """Rudimentary schema check: expect a dict of {index: {word: str, ...}}.

    Returns False for list-based files like updates.json.
    """
    if not isinstance(payload, dict):
        return False
    # Look at a couple of samples
    for k, v in list(payload.items())[:3]:
        if not isinstance(k, str):
            return False
        if not isinstance(v, dict):
            return False
        if "word" not in v or not isinstance(v["word"], str):
            return False
    return True


def export_word_only_dicts() -> list[Path]:
    root = _project_root()
    out_dir = root / "data" / "word_lists"
    out_dir.mkdir(parents=True, exist_ok=True)

    outputs: list[Path] = []

    for json_path in sorted(get_all_json_files()):
        try:
            with json_path.open("r", encoding="utf-8") as f:
                data = json.load(f)
        except Exception as e:  # noqa: BLE001
            print(f"Skip {json_path.name}: failed to load JSON ({e})")
            continue

        if not is_word_dataset(data):
            print(f"Skip {json_path.name}: not a word dataset schema")
            continue

        # Build index -> word mapping (keep keys as strings)
        out: dict[str, str] = {}

        # Ensure natural ordering by numeric key if possible
        def key_num(s: str) -> int:
            try:
                return int(s)
            except Exception:  # noqa: BLE001
                return 0

        for idx in sorted(data.keys(), key=key_num):
            record = data[idx]
            word = record.get("word", "") if isinstance(record, dict) else ""
            if not isinstance(word, str) or not word:
                continue
            out[idx] = word

        stem = json_path.stem  # e.g., target1900
        out_path = out_dir / f"{stem}_words.json"

        with out_path.open("w", encoding="utf-8") as f:
            json.dump(out, f, ensure_ascii=False, indent=2)

        outputs.append(out_path)
        print(f"Wrote {out_path.relative_to(root)} ({len(out)} items)")

    return outputs


if __name__ == "__main__":
    export_word_only_dicts()

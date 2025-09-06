#!/usr/bin/env python3
"""
Fill missing pronunciation and part_of_speech in data/*.json using Free Dictionary API.
- Only updates when fields are empty or missing
- Skips phrases (non alphabetic words)
- Caches API responses to avoid duplicate lookups across files
- Maps English partOfSpeech to Japanese labels used in this repo

Usage:
  python scripts/fill_free_dictionary_fields.py [--dry-run] [--limit N] [--sleep SEC]

Notes:
- API: https://dictionaryapi.dev/ (no auth, but be polite; default sleep=0.3s)
"""

from __future__ import annotations

import argparse
import contextlib
import json
import re
import time
from collections import Counter
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT / "data"
CACHE_PATH = ROOT / "data" / ".free_dict_cache.json"

WORD_RE = re.compile(r"^[A-Za-z-]+$")

# English POS -> Japanese mapping
POS_MAP = {
    "noun": "名詞",
    "verb": "動詞",
    "adjective": "形容詞",
    "adverb": "副詞",
    "pronoun": "代名詞",
    "preposition": "前置詞",
    "conjunction": "接続詞",
    "interjection": "間投詞",
    "article": "冠詞",
    "auxiliary": "助動詞",
    # Additional common tags seen in API
    "determiner": "限定詞",
    "numeral": "数詞",
    "proper noun": "固有名詞",
    "prefix": "接頭辞",
    "suffix": "接尾辞",
    "exclamation": "間投詞",
    # Fallback
}

HEADERS = {"User-Agent": "quiz-gae-jp/pos-pron-fill (https://github.com/gae-22/quiz-gae-jp)"}

# Preference order for POS when multiple are present
POS_PREF = [
    "verb",
    "noun",
    "adjective",
    "adverb",
    "preposition",
    "conjunction",
    "pronoun",
    "interjection",
    "determiner",
    "numeral",
    "article",
    "auxiliary",
]
POS_PREF_INDEX = {p: i for i, p in enumerate(POS_PREF)}


def load_cache() -> dict[str, dict[str, str | None]]:
    if CACHE_PATH.exists():
        try:
            return json.loads(CACHE_PATH.read_text(encoding="utf-8"))
        except Exception:
            return {}
    return {}


def save_cache(cache: dict[str, dict[str, str | None]]) -> None:
    with contextlib.suppress(Exception):
        CACHE_PATH.write_text(json.dumps(cache, ensure_ascii=False, indent=2), encoding="utf-8")


def fetch_from_api(word: str) -> tuple[str | None, str | None]:
    """Return (ipa_text, pos_en) for the word using free dictionary API.
    ipa_text is returned with slashes or brackets as provided; we'll normalize later.
    pos_en is the most frequent partOfSpeech across meanings.
    """
    url = f"https://api.dictionaryapi.dev/api/v2/entries/en/{quote(word)}"
    req = Request(url, headers=HEADERS)
    try:
        with urlopen(req, timeout=10) as resp:
            data = json.load(resp)
    except HTTPError as e:
        if e.code == 404:
            return None, None
        # Other HTTP errors
        return None, None
    except URLError:
        return None, None
    except Exception:
        return None, None

    if not isinstance(data, list) or not data:
        return None, None

    # Collect phonetics text candidates and POS list
    phonetics: list[str] = []
    pos_list: list[str] = []

    for entry in data:
        # phonetics
        for ph in entry.get("phonetics", []) or []:
            t = ph.get("text")
            if t and isinstance(t, str):
                phonetics.append(t.strip())
        # meanings
        for m in entry.get("meanings", []) or []:
            pos = m.get("partOfSpeech")
            if pos and isinstance(pos, str):
                pos_list.append(pos.lower())

    ipa: str | None = None
    # Prefer IPA-looking items and with leading / or [
    for t in phonetics:
        if re.search(r"[ˈˌæɑɒʌɜəɛɪiːɔʊuθðŋʃʒɹɾɫɝɚɐɞɡ]", t):
            ipa = t
            break
    if ipa is None and phonetics:
        ipa = phonetics[0]

    # Choose most common POS
    pos_en: str | None = None
    if pos_list:
        # Prefer by fixed order if present
        for pref in POS_PREF:
            if pref in pos_list:
                pos_en = pref
                break
        # Fallback to frequency + preference order
        if pos_en is None:
            cnt = Counter(pos_list)
            max_c = max(cnt.values())
            candidates = [p for p, c in cnt.items() if c == max_c]
            candidates.sort(key=lambda p: POS_PREF_INDEX.get(p, len(POS_PREF)))
            pos_en = candidates[0] if candidates else None

    return ipa, pos_en


def normalize_pron(text: str | None) -> str | None:
    if not text:
        return None
    s = text.strip()
    # Convert /ipa/ to [ipa]
    if s.startswith("/") and s.endswith("/"):
        s = f"[{s[1:-1]}]"
    # Ensure brackets for consistency
    if not (s.startswith("[") and s.endswith("]")):
        s = f"[{s.strip('[]')}]"
    # Collapse spaces
    s = re.sub(r"\s+", " ", s)
    return s


def map_pos_to_ja(pos_en: str | None) -> str | None:
    if not pos_en:
        return None
    pos_en = pos_en.lower().strip()
    return POS_MAP.get(pos_en)


def should_skip_word(word: str) -> bool:
    # Skip phrases or words containing spaces or non alphabetic (keep hyphen)
    return not bool(WORD_RE.match(word))


def process_file(
    path: Path,
    cache: dict[str, dict[str, str | None]],
    limit: int | None,
    sleep_sec: float,
    dry_run: bool,
    pos_only: bool,
    progress_every: int,
) -> dict[str, int]:
    changed = 0
    looked_up = 0
    skipped = 0
    not_found = 0

    try:
        obj = json.loads(path.read_text(encoding="utf-8"))
    except Exception as e:
        print(f"! Failed to read {path.name}: {e}")
        return {"changed": 0, "looked_up": 0, "skipped": 0, "not_found": 0}

    # Support either dict-of-items or list-of-items
    if isinstance(obj, dict):
        items_iter = list(obj.items())
    elif isinstance(obj, list):
        items_iter = list(enumerate(obj))
    else:
        # Unsupported JSON shape
        return {"changed": 0, "looked_up": 0, "skipped": 0, "not_found": 0}

    # Entries are dict keyed by ID strings or list indices
    for _id, item in items_iter:
        if limit is not None and looked_up >= limit:
            break
        if not isinstance(item, dict):
            continue
        word = item.get("word")
        if not word or not isinstance(word, str):
            continue

        need_pron = ("pronunciation" not in item) or (not item.get("pronunciation"))
        need_pos = ("part_of_speech" not in item) or (not item.get("part_of_speech"))
        if pos_only:
            need_pron = False
        if not need_pron and not need_pos:
            continue

        if should_skip_word(word):
            skipped += 1
            continue

        wkey = word.lower()
        ipa: str | None = None
        pos_en: str | None = None

        if wkey in cache:
            ipa = cache[wkey].get("ipa")
            pos_en = cache[wkey].get("pos_en")
        else:
            ipa, pos_en = fetch_from_api(word)
            looked_up += 1
            cache[wkey] = {"ipa": ipa, "pos_en": pos_en}
            # Be polite
            time.sleep(sleep_sec)
            if progress_every > 0 and (looked_up % progress_every == 0):
                print(f"  .. {path.name} lookups so far: {looked_up} (latest='{word}')")

        if ipa is None and pos_en is None:
            not_found += 1
            continue

        updated = False
        if need_pron:
            n = normalize_pron(ipa)
            if n:
                item["pronunciation"] = n
                updated = True
        if need_pos:
            ja = map_pos_to_ja(pos_en)
            if ja:
                item["part_of_speech"] = ja
                updated = True

        if updated:
            changed += 1

    if changed and not dry_run:
        # Preserve insertion order and pretty print with 4 spaces and ensure_ascii=False
        path.write_text(json.dumps(obj, ensure_ascii=False, indent=4), encoding="utf-8")

    return {"changed": changed, "looked_up": looked_up, "skipped": skipped, "not_found": not_found}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument(
        "--dry-run",
        action="store_true",
        help="Don't write files; just show summary",
    )
    ap.add_argument(
        "--limit",
        type=int,
        default=None,
        help="Max lookups per file (for quick tests)",
    )
    ap.add_argument(
        "--sleep",
        type=float,
        default=0.3,
        help="Sleep seconds between API calls",
    )
    ap.add_argument(
        "--pos-only",
        action="store_true",
        help="Only fill part_of_speech (skip pronunciation updates)",
    )
    ap.add_argument(
        "--include",
        action="append",
        default=[],
        help="Glob pattern for files to include (can be repeated)",
    )
    ap.add_argument(
        "--global-limit",
        type=int,
        default=None,
        help="Max total API lookups across all files",
    )
    ap.add_argument(
        "--progress-every",
        type=int,
        default=50,
        help="Print a progress line every N lookups per file (0 to disable)",
    )
    args = ap.parse_args()

    if not DATA_DIR.exists():
        print(f"Data dir not found: {DATA_DIR}")
        return 1

    cache = load_cache()

    targets = sorted([p for p in DATA_DIR.glob("*.json") if p.is_file()])
    # Apply include filters if provided
    if args.include:
        from fnmatch import fnmatch

        filtered: list[Path] = []
        for p in targets:
            if any(fnmatch(p.name, pat) for pat in args.include):
                filtered.append(p)
        targets = filtered
    total = Counter()

    print(f"Processing {len(targets)} files in {DATA_DIR} ...\n")

    total_lookups = 0
    for p in targets:
        # Compute remaining global budget
        file_limit: int | None
        if args.global_limit is not None:
            if total_lookups >= args.global_limit:
                print("Global lookup limit reached; stopping further processing.")
                break
            remaining = args.global_limit - total_lookups
            # If a per-file limit is also set, take the min of both
            if args.limit is not None:
                file_limit = max(0, min(args.limit, remaining))
            else:
                file_limit = max(0, remaining)
        else:
            file_limit = args.limit

        print(f"Processing {p.name} ...")
        stats = process_file(
            p,
            cache,
            file_limit,
            args.sleep,
            args.dry_run,
            args.pos_only,
            args.progress_every,
        )
        total.update(stats)
        total_lookups += stats["looked_up"]
        print(
            f"- {p.name}: changed={stats['changed']} "
            f"looked_up={stats['looked_up']} "
            f"skipped={stats['skipped']} "
            f"not_found={stats['not_found']}"
        )

    save_cache(cache)

    print("\nSummary:")
    print(
        f"changed={total['changed']} "
        f"looked_up={total['looked_up']} "
        f"skipped={total['skipped']} "
        f"not_found={total['not_found']}"
    )
    if args.dry_run:
        print("(dry-run: no files were modified)")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())

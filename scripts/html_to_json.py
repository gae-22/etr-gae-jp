"""
test.html の単語表をパースして、target1400.json と同形式の JSON を生成するスクリプト。

要件:
- HTML の <tbody> 内の各 <tr> から <td>No, 単語, 意味> を抽出
- JSON は {"<No>": {"meaning": str, "part_of_speech": str,
    "pronunciation": str, "word": str}, ...}

使い方:
    python scripts/html_to_json.py OUTPUT_JSON_PATH [--html SOURCE_HTML]

    - OUTPUT_JSON_PATH は必須（例: data/target1200.json）。
    - SOURCE_HTML は任意（省略時はプロジェクトルートの test.html）。
"""

from __future__ import annotations

import argparse
import json
import re
from collections import OrderedDict
from html import unescape
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HTML_DEFAULT = ROOT / "test.html"


def extract_table_rows(html: str) -> list[tuple[str, str, str]]:
    """tbody 内の (No, 単語, 意味) を抽出する。

    多少の余白や改行、HTML エンティティを考慮して正規表現で抽出。
    """

    # tbody 範囲を抜き出す（最初の tbody を対象）
    tbody_match = re.search(r"<tbody>(.*?)</tbody>", html, flags=re.DOTALL | re.IGNORECASE)
    if not tbody_match:
        raise RuntimeError("<tbody> セクションが見つかりませんでした。")
    tbody = tbody_match.group(1)

    # 各行を抽出
    rows = re.findall(r"<tr>(.*?)</tr>", tbody, flags=re.DOTALL | re.IGNORECASE)
    results: list[tuple[str, str, str]] = []

    # 各セルを抽出（<td> ... </td> を3つ想定）
    td_pattern = re.compile(r"<td>(.*?)</td>", flags=re.DOTALL | re.IGNORECASE)

    def clean_text(s: str) -> str:
        # 余計な空白を整え、HTML エンティティをデコード
        s = unescape(s)
        # TD 内に残るタグ（<br> 等）は取り除く
        s = re.sub(r"<[^>]+>", "", s)
        return s.strip()

    for row in rows:
        cells = [clean_text(c) for c in td_pattern.findall(row)]
        if not cells:
            continue
        if len(cells) < 3:
            # 3 列未満はスキップ（ヘッダー等の保険）
            continue
        no, word, meaning = cells[0], cells[1], cells[2]
        # No は数字文字列のみ許容
        if not re.fullmatch(r"\d+", no):
            continue
        results.append((no, word, meaning))

    if not results:
        raise RuntimeError("<tbody> からデータ行が抽出できませんでした。")

    return results


def build_json(rows: list[tuple[str, str, str]]) -> OrderedDict[str, dict[str, str]]:
    data: OrderedDict[str, dict[str, str]] = OrderedDict()
    # No を数値ソートして安定化
    for no, word, meaning in sorted(rows, key=lambda t: int(t[0])):
        data[no] = OrderedDict([
            ("meaning", meaning),
            ("part_of_speech", ""),
            ("pronunciation", ""),
            ("word", word),
        ])
    return data


def main() -> None:
    parser = argparse.ArgumentParser(description="HTML テーブルを Target 形式の JSON に変換")
    parser.add_argument("output", help="出力先 JSON パス（相対ならプロジェクトルート基準）")
    parser.add_argument(
        "--html",
        default=str(HTML_DEFAULT),
        help="入力 HTML パス（省略時は ./test.html）",
    )
    args = parser.parse_args()

    src_html = Path(args.html)
    if not src_html.is_absolute():
        src_html = (ROOT / src_html).resolve()
    if not src_html.exists():
        raise FileNotFoundError(f"HTML ファイルが見つかりません: {src_html}")

    out_path = Path(args.output)
    if not out_path.is_absolute():
        out_path = (ROOT / out_path).resolve()

    out_path.parent.mkdir(parents=True, exist_ok=True)

    html = src_html.read_text(encoding="utf-8")
    rows = extract_table_rows(html)
    data = build_json(rows)

    # 出力（インデント/日本語維持）
    out_path.write_text(
        json.dumps(data, ensure_ascii=False, indent=4) + "\n",
        encoding="utf-8",
    )
    print(f"Wrote {len(data)} entries to {out_path}")


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""把手机截图里的私信/评论整理成线索表（只读，不改账号状态）。

流程：截图 → mac-brain 识图 → 结构化 JSON → 追加 CSV。

  python3 scripts/phone/leads_extract.py artifacts/phone/mock-dm.png
  python3 scripts/phone/leads_extract.py shots/*.png --out artifacts/leads.csv
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import vision_check  # noqa: E402

PROMPT = (
    "这是手机截图。请把画面里每一条私信/评论整理成线索，只输出 JSON 数组，不要解释。"
    "每个对象包含字段：name（昵称）、message（原文，最多 60 字）、intent（high/medium/low）、"
    "contact（手机号/微信/邮箱，没有就空字符串）。没有可见的私信或评论就输出 []。"
)

FIELDS = ["name", "message", "intent", "contact", "source"]


def parse_json(text: str) -> list[dict]:
    text = text.strip()
    text = re.sub(r"^\s*```(?:json)?|\s*```\s*$", "", text, flags=re.S)
    start, end = text.find("["), text.rfind("]")
    if start == -1 or end == -1:
        return []
    try:
        data = json.loads(text[start:end + 1])
    except json.JSONDecodeError:
        return []
    return [row for row in data if isinstance(row, dict)]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("images", nargs="+")
    ap.add_argument("--out", default="artifacts/leads.csv")
    ns = ap.parse_args()

    rows: list[dict] = []
    for path in ns.images:
        text, secs, usage = vision_check.ask(path, PROMPT)
        found = parse_json(text)
        print(f"{os.path.basename(path)}: {len(found)} 条 · {secs:.1f}s · {usage.get('total_tokens')} tokens")
        for row in found:
            row["source"] = os.path.basename(path)
        rows.extend(found)

    os.makedirs(os.path.dirname(os.path.abspath(ns.out)) or ".", exist_ok=True)
    with open(ns.out, "w", newline="", encoding="utf-8-sig") as fh:
        writer = csv.DictWriter(fh, fieldnames=FIELDS, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)
    print(f"写入 {ns.out}（{len(rows)} 条）")
    return 0


if __name__ == "__main__":
    sys.exit(main())

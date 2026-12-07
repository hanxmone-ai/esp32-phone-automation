#!/usr/bin/env python3
"""Extract structured message items from mobile UI screenshots into CSV (read-only).

Pipeline: screenshot -> VLM endpoint -> structured JSON -> CSV.

  python3 tools/leads_extract.py ./mock-dm.png
  python3 tools/leads_extract.py ./shots/*.png --out ./leads.csv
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
    "Extract visible chat messages or comments from this mobile screenshot as a JSON array only (no prose). "
    "Each object should contain: name, message (max 60 chars), intent (high/medium/low), "
    "and contact (empty string if none). Output [] if no messages are visible."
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
        print(f"{os.path.basename(path)}: {len(found)} items · {secs:.1f}s · {usage.get('total_tokens')} tokens")
        for row in found:
            row["source"] = os.path.basename(path)
        rows.extend(found)

    os.makedirs(os.path.dirname(os.path.abspath(ns.out)) or ".", exist_ok=True)
    with open(ns.out, "w", newline="", encoding="utf-8-sig") as fh:
        writer = csv.DictWriter(fh, fieldnames=FIELDS, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)
    print(f"Wrote {ns.out} ({len(rows)} rows)")
    return 0


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""Execute a JSON-defined Android UI automation flow step by step (ADB UI hierarchy).

  python3 tools/flow.py flows/check-settings.json

Format:
[
  {"op": "home"},
  {"op": "start", "action": "android.settings.SETTINGS"},
  {"op": "tap_text", "text": "About"},
  {"op": "wait", "sec": 2},
  {"op": "shot", "path": "./screen.png"}
]

Supported ops: home / start / tap_text / tap_id / swipe / key / wait / shot / ask / assert_text
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import uia  # noqa: E402


def run_step(step: dict) -> None:
    op = step.get("op")
    if op == "home":
        uia.adb("shell", "input", "keyevent", "KEYCODE_HOME")
    elif op == "start":
        uia.adb("shell", "am", "start", "-a", step["action"])
    elif op == "tap_text":
        node = uia.find(text=step["text"], timeout=step.get("timeout", 8))
        if not node:
            raise SystemExit(f'Text not found: {step["text"]}')
        uia.tap(node["x"], node["y"])
        print(f'  tap "{step["text"]}" @ {node["x"]},{node["y"]}')
    elif op == "tap_id":
        node = uia.find(rid=step["rid"], timeout=step.get("timeout", 8))
        if not node:
            raise SystemExit(f'Widget ID not found: {step["rid"]}')
        uia.tap(node["x"], node["y"])
    elif op == "swipe":
        uia.swipe(step["x1"], step["y1"], step["x2"], step["y2"], step.get("ms", 300))
    elif op == "key":
        uia.adb("shell", "input", "keyevent", step["key"])
    elif op == "back":
        for _ in range(step.get("times", 1)):
            uia.adb("shell", "input", "keyevent", "KEYCODE_BACK")
            time.sleep(0.6)
    elif op == "force_stop":
        uia.adb("shell", "am", "force-stop", step["package"])
    elif op == "wait":
        time.sleep(step.get("sec", 1))
    elif op == "shot":
        path = step.get("path", "artifacts/phone/flow.png")
        os.makedirs(os.path.dirname(os.path.abspath(path)) or ".", exist_ok=True)
        uia.shot(path)
        print(f"  shot -> {path}")
    elif op == "ask":
        import vision_check
        text, secs, _ = vision_check.ask(step.get("image", "artifacts/phone/flow.png"), step["prompt"])
        print(f"  ask ({secs:.0f}s): {text.strip()[:200]}")
    elif op == "assert_text":
        node = uia.find(text=step["text"], timeout=step.get("timeout", 5))
        if not node:
            raise SystemExit(f'Assertion failed: "{step["text"]}" not found on screen')
        print(f'  ok: "{step["text"]}" visible on screen')
    else:
        raise SystemExit(f"Unknown op: {op}")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("flow", help="JSON flow file path")
    ns = ap.parse_args()
    steps = json.load(open(ns.flow, encoding="utf-8"))
    print(f"{ns.flow}: {len(steps)} steps, device {os.environ.get('ADB_SERIAL', 'default')}")
    for i, step in enumerate(steps, 1):
        print(f"[{i}/{len(steps)}] {step.get('op')}")
        run_step(step)
    print("PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())

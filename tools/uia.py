#!/usr/bin/env python3
"""UI-hierarchy Android automation using uiautomator (deterministic, zero-vision).

Flow: `adb shell uiautomator dump` -> match node by text or resource-id ->
compute bounds center -> `adb shell input tap`. Ideal for fixed UI paths.

  python3 tools/uia.py dump                 # print clickable nodes & coordinates
  python3 tools/uia.py tap "Settings"       # tap by text or content-desc
  python3 tools/uia.py tap-id com.android.settings:id/search
  python3 tools/uia.py wait "Network" 10    # wait for text to appear
  python3 tools/uia.py shot /tmp/x.png
"""
from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
import time
import xml.etree.ElementTree as ET

ADB = "adb"
SERIAL = os.environ.get("ADB_SERIAL", "")


def adb(*args: str, timeout: int = 30) -> str:
    target = [ADB, "-s", SERIAL] if SERIAL else [ADB]
    out = subprocess.run([*target, *args], capture_output=True, text=True, timeout=timeout)
    if out.returncode != 0:
        raise SystemExit(f"adb {' '.join(args)}: {out.stderr.strip()[:300]}")
    return out.stdout


def dump() -> ET.Element:
    adb("shell", "uiautomator", "dump", "/sdcard/ui.xml")
    xml = adb("shell", "cat", "/sdcard/ui.xml")
    return ET.fromstring(xml)


def nodes(root: ET.Element) -> list[dict]:
    out = []
    for n in root.iter("node"):
        b = n.get("bounds", "")
        m = re.match(r"\[(\d+),(\d+)\]\[(\d+),(\d+)\]", b)
        if not m:
            continue
        x1, y1, x2, y2 = map(int, m.groups())
        out.append({
            "text": n.get("text", ""),
            "desc": n.get("content-desc", ""),
            "id": n.get("resource-id", ""),
            "cls": n.get("class", ""),
            "clickable": n.get("clickable") == "true",
            "x": (x1 + x2) // 2,
            "y": (y1 + y2) // 2,
            "bounds": (x1, y1, x2, y2),
        })
    return out


def find(text: str | None = None, rid: str | None = None, timeout: float = 0) -> dict | None:
    deadline = time.time() + timeout
    while True:
        for n in nodes(dump()):
            if text and (text.lower() in n["text"].lower() or text.lower() in n["desc"].lower()):
                return n
            if rid and rid in n["id"]:
                return n
        if time.time() >= deadline:
            return None
        time.sleep(1)


def tap(x: int, y: int) -> None:
    adb("shell", "input", "tap", str(x), str(y))


def swipe(x1: int, y1: int, x2: int, y2: int, ms: int = 300) -> None:
    adb("shell", "input", "swipe", str(x1), str(y1), str(x2), str(y2), str(ms))


def shot(path: str) -> None:
    target = [ADB, "-s", SERIAL] if SERIAL else [ADB]
    with open(path, "wb") as fh:
        fh.write(subprocess.run([*target, "exec-out", "screencap", "-p"], capture_output=True, timeout=30).stdout)


def main() -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("dump")
    p = sub.add_parser("tap"); p.add_argument("text")
    p = sub.add_parser("tap-id"); p.add_argument("rid")
    p = sub.add_parser("wait"); p.add_argument("text"); p.add_argument("seconds", type=float, default=10, nargs="?")
    p = sub.add_parser("shot"); p.add_argument("path")
    ns = ap.parse_args()

    if ns.cmd == "dump":
        for n in nodes(dump()):
            if n["text"] or n["desc"] or n["id"]:
                print(f'{n["x"]:>5} {n["y"]:>5}  click={int(n["clickable"])}  {n["text"][:40]!r} {n["id"][:50]}')
        return 0
    if ns.cmd == "tap":
        n = find(text=ns.text, timeout=8)
        if not n:
            raise SystemExit(f"not found: {ns.text}")
        tap(n["x"], n["y"])
        print(f'tapped {n["text"]!r} at {n["x"]},{n["y"]}')
        return 0
    if ns.cmd == "tap-id":
        n = find(rid=ns.rid, timeout=8)
        if not n:
            raise SystemExit(f"not found: {ns.rid}")
        tap(n["x"], n["y"])
        print(f'tapped {n["id"]} at {n["x"]},{n["y"]}')
        return 0
    if ns.cmd == "wait":
        n = find(text=ns.text, timeout=ns.seconds)
        print("found" if n else "timeout")
        return 0 if n else 1
    if ns.cmd == "shot":
        shot(ns.path)
        print(ns.path)
        return 0
    return 2


if __name__ == "__main__":
    sys.exit(main())

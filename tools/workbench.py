#!/usr/bin/env python3
"""Minimal CLI client for the esp32-android-agent local workbench.

Usage:
  python3 tools/workbench.py status
  python3 tools/workbench.py devices
  python3 tools/workbench.py select <serial>
  python3 tools/workbench.py frame --out /tmp/screen.png
  python3 tools/workbench.py tap 500 500
  python3 tools/workbench.py swipe 500 800 500 200 300
  python3 tools/workbench.py key enter
  python3 tools/workbench.py text "hello"
  python3 tools/workbench.py stop
  python3 tools/workbench.py task "Open Settings and check Wi-Fi status"

All coordinates use normalized 0-1000 values matching the BLE firmware protocol (not pixels).
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.request

BASE = os.environ.get("WORKBENCH_BASE", "http://127.0.0.1:8890")


_csrf: str | None = None


def csrf() -> str:
    """Fetch the x-agent-csrf token required for write operations from /api/session."""
    global _csrf
    if _csrf is None:
        with urllib.request.urlopen(BASE + "/api/session", timeout=5) as resp:
            _csrf = json.load(resp)["csrf"]
    return _csrf


def call(path: str, payload: dict | None = None, timeout: float = 30.0) -> dict:
    data = None if payload is None else json.dumps(payload).encode()
    headers = {"Content-Type": "application/json"}
    if data is not None:
        headers["x-agent-csrf"] = csrf()
    req = urllib.request.Request(BASE + path, data=data, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = resp.read()
            return json.loads(body) if body else {}
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode(errors="replace")[:500]
        raise SystemExit(f"HTTP {exc.code} {path}: {detail}")


def cmd_status(_: argparse.Namespace) -> None:
    st = call("/api/status")
    slim = {
        "adb_available": st.get("adb_available"),
        "serial": st.get("serial"),
        "mode": st.get("mode"),
        "calibrated": st.get("calibrated"),
        "board": (st.get("board") or {}).get("chip") if isinstance(st.get("board"), dict) else st.get("board"),
        "agent_state": (st.get("agent") or {}).get("state"),
        "frame": bool(st.get("frame")),
    }
    print(json.dumps(slim, ensure_ascii=False, indent=1))


def cmd_devices(_: argparse.Namespace) -> None:
    for d in call("/api/devices").get("devices", []):
        print(f"{d.get('serial')}\t{d.get('state')}\t{d.get('transport')}\t{d.get('model')}")


def cmd_select(args: argparse.Namespace) -> None:
    print(call("/api/devices/select", {"serial": args.serial}))


def cmd_frame(args: argparse.Namespace) -> None:
    with urllib.request.urlopen(BASE + "/api/frame.png", timeout=30) as resp:
        blob = resp.read()
    with open(args.out, "wb") as fh:
        fh.write(blob)
    print(f"{args.out} {len(blob)} bytes")


def cmd_action(args: argparse.Namespace) -> None:
    action = args.action
    if action == "tap":
        payload = {"action": "tap", "x": args.x, "y": args.y}
    elif action == "swipe":
        payload = {"action": "swipe", "x1": args.x1, "y1": args.y1, "x2": args.x2, "y2": args.y2}
        if args.ms:
            payload["duration_ms"] = args.ms
    elif action == "key":
        payload = {"action": "key", "key": args.key_name}
    elif action == "text":
        payload = {"action": "type", "text": args.text}
    elif action == "home":
        payload = {"action": "home"}
    elif action in {"back", "recents", "wait"}:
        payload = {"action": action}
    else:
        raise SystemExit(f"unknown action {action}")
    print(json.dumps(call("/api/action", payload), ensure_ascii=False)[:800])


def cmd_stop(_: argparse.Namespace) -> None:
    print(call("/api/stop", {}))


def cmd_task(args: argparse.Namespace) -> None:
    print(call("/api/task/start", {"goal": args.goal}))


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="action", required=True)
    sub.add_parser("status").set_defaults(func=cmd_status)
    sub.add_parser("devices").set_defaults(func=cmd_devices)
    s = sub.add_parser("select"); s.add_argument("serial"); s.set_defaults(func=cmd_select)
    s = sub.add_parser("frame"); s.add_argument("--out", default="/tmp/phone.png"); s.set_defaults(func=cmd_frame)
    s = sub.add_parser("tap"); s.add_argument("x", type=int); s.add_argument("y", type=int); s.set_defaults(func=cmd_action)
    s = sub.add_parser("swipe")
    s.add_argument("x1", type=int); s.add_argument("y1", type=int)
    s.add_argument("x2", type=int); s.add_argument("y2", type=int)
    s.add_argument("ms", type=int, nargs="?", default=None)
    s.set_defaults(func=cmd_action)
    s = sub.add_parser("key"); s.add_argument("key_name"); s.set_defaults(func=cmd_action)
    s = sub.add_parser("text"); s.add_argument("text"); s.set_defaults(func=cmd_action)
    sub.add_parser("home").set_defaults(func=cmd_action)
    sub.add_parser("back").set_defaults(func=cmd_action)
    sub.add_parser("recents").set_defaults(func=cmd_action)
    sub.add_parser("stop").set_defaults(func=cmd_stop)
    s = sub.add_parser("task"); s.add_argument("goal"); s.set_defaults(func=cmd_task)
    return p


if __name__ == "__main__":
    ns = build_parser().parse_args()
    ns.func(ns)

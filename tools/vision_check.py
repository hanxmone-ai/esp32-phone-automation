#!/usr/bin/env python3
"""Analyze a mobile screenshot using any OpenAI-compatible vision endpoint.

  python3 tools/vision_check.py ./screen.png --ask "What is the page title?"
"""
from __future__ import annotations

import argparse
import base64
import io
import json
import os
import time
import urllib.request

from PIL import Image

VISION_URL = os.environ.get("VISION_URL", "http://127.0.0.1:8420/v1/chat/completions")
MODEL = os.environ.get("VISION_MODEL", "vision-model")


def ask(path: str, question: str, max_side: int = 1280) -> tuple[str, float, dict]:
    im = Image.open(path).convert("RGB")
    im.thumbnail((max_side, max_side))
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=85)
    b64 = base64.b64encode(buf.getvalue()).decode()
    body = {
        "model": MODEL,
        "max_tokens": 300,
        "temperature": 0,
        "messages": [{
            "role": "user",
            "content": [
                {"type": "text", "text": question},
                {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + b64}},
            ],
        }],
    }
    req = urllib.request.Request(VISION_URL, data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"})
    t0 = time.time()
    with urllib.request.urlopen(req, timeout=180) as resp:
        data = json.load(resp)
    return data["choices"][0]["message"]["content"], time.time() - t0, data.get("usage", {})


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("image")
    ap.add_argument("--ask", default="Describe the screen layout and read the page title.")
    ns = ap.parse_args()
    text, secs, usage = ask(ns.image, ns.ask)
    print(f"--- {secs:.1f}s {usage}")
    print(text)


if __name__ == "__main__":
    main()

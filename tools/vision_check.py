#!/usr/bin/env python3
"""用 mac-brain 路由识别一张截图（复用现有 AI 中枢，不新增模型/服务）。

  python3 scripts/phone/vision_check.py artifacts/phone/demo-wifi.png --ask "页面标题是什么？"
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

BRAIN = os.environ.get("VISION_URL", "http://127.0.0.1:8420/v1/chat/completions")
MODEL = os.environ.get("VISION_MODEL", "mac-brain")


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
    req = urllib.request.Request(BRAIN, data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"})
    t0 = time.time()
    with urllib.request.urlopen(req, timeout=180) as resp:
        data = json.load(resp)
    return data["choices"][0]["message"]["content"], time.time() - t0, data.get("usage", {})


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("image")
    ap.add_argument("--ask", default="描述这张手机截图的页面内容，并读出标题。")
    ns = ap.parse_args()
    text, secs, usage = ask(ns.image, ns.ask)
    print(f"--- {secs:.1f}s {usage}")
    print(text)


if __name__ == "__main__":
    main()

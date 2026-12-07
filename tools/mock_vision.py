#!/usr/bin/env python3
"""Local mock vision server to test flow / vision_check without an external VLM.

  python3 tools/mock_vision.py --port 8898
  VISION_URL=http://127.0.0.1:8898/v1/chat/completions VISION_MODEL=mock \
    python3 tools/flow.py flows/check-settings.json

Returns deterministic keyword-based mock responses without analyzing images.
"""
from __future__ import annotations

import argparse
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


class Handler(BaseHTTPRequestHandler):
    def do_POST(self) -> None:  # noqa: N802
        length = int(self.headers.get("Content-Length", "0"))
        raw = self.rfile.read(length)
        try:
            body = json.loads(raw)
        except json.JSONDecodeError:
            body = {}
        text = json.dumps(body)[:4000].lower()
        if "json" in text:
            answer = '[{"name":"demo","message":"mock entry","intent":"low","contact":""}]'
        elif "page" in text or "title" in text:
            answer = "Mock page title (no model configured)."
        else:
            answer = "mock answer"
        payload = {
            "choices": [{"message": {"role": "assistant", "content": answer}}],
            "usage": {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0},
        }
        data = json.dumps(payload).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *_args) -> None:
        pass


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8898)
    ns = ap.parse_args()
    srv = ThreadingHTTPServer(("127.0.0.1", ns.port), Handler)
    print(f"mock vision on http://127.0.0.1:{ns.port}/v1/chat/completions", flush=True)
    srv.serve_forever()


if __name__ == "__main__":
    main()

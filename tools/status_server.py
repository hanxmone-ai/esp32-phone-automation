#!/usr/bin/env python3
"""Local status aggregator HTTP endpoint for ESP32 OLED hardware displays.

Usage:
  python3 tools/status_server.py --port 8899

Endpoint:
  GET /status  -> read-only JSON telemetry (LAN-only, no secrets exposed)

Security: bind LAN-only, read-only, never expose unauthenticated to public internet.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import socket
import subprocess
import threading
import time
import urllib.request
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

GATEWAY = os.environ.get("GATEWAY_URL", "")
NAS_HOST = os.environ.get("NAS_HOST", "")
NAS_PORT = int(os.environ.get("NAS_PORT", "22"))
ADB = os.environ.get("ADB_BIN") or shutil.which("adb") or "adb"
WORKBENCH = os.environ.get("WORKBENCH_BASE", "http://127.0.0.1:8890")
BRAIN = os.environ.get("BRAIN_URL", "http://127.0.0.1:8420")
GPU_HOST = os.environ.get("GPU_HOST", "")
GPU_USER = os.environ.get("GPU_USER", os.environ.get("USER", "root"))
ROUTER_LOG = os.path.expanduser(os.environ.get("ROUTER_LOG_PATH", "")) if os.environ.get("ROUTER_LOG_PATH") else ""
CACHE_TTL = 5.0

_lock = threading.Lock()
_cache: dict = {"ts": 0.0, "data": {}}
_hits: dict = {}


def _hub_key() -> str:
    if os.environ.get("GATEWAY_API_KEY"):
        return os.environ["GATEWAY_API_KEY"]
    env_file = os.environ.get("GATEWAY_ENV_FILE", "")
    if not env_file:
        return ""
    path = os.path.expanduser(env_file)
    try:
        with open(path) as fh:
            for line in fh:
                if line.startswith("GATEWAY_API_KEY="):
                    return line.split("=", 1)[1].strip().strip('"').strip("'")
    except OSError:
        pass
    return ""


def check_gateway() -> dict:
    if not GATEWAY:
        return {"ok": False, "ms": 0}
    key = _hub_key()
    url = GATEWAY.rstrip("/") + "/v1/models"
    req = urllib.request.Request(url, headers={"Authorization": "Bearer " + key} if key else {})
    start = time.monotonic()
    try:
        with urllib.request.urlopen(req, timeout=3) as resp:
            ok = resp.status == 200
        return {"ok": ok, "ms": int((time.monotonic() - start) * 1000)}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "ms": int((time.monotonic() - start) * 1000), "err": type(exc).__name__}


def check_brain() -> dict:
    """Check whether local AI router endpoint is online."""
    start = time.monotonic()
    try:
        with urllib.request.urlopen(BRAIN + "/health", timeout=3) as resp:
            ok = resp.status == 200
        return {"ok": ok, "ms": int((time.monotonic() - start) * 1000)}
    except Exception:  # noqa: BLE001
        return {"ok": False, "ms": 0}


_gpu_cache: dict = {"ts": 0.0, "data": {"ok": False, "mem": 0, "util": 0}}


def check_gpu() -> dict:
    """Remote GPU VRAM/utilization check; SSH result cached for 20s, returns zeros on failure."""
    if _gpu_cache["ts"] and time.time() - _gpu_cache["ts"] < 20:
        return _gpu_cache["data"]
    data = {"ok": False, "mem": 0, "util": 0}
    if not GPU_HOST:
        return data
    try:
        out = subprocess.run(
            ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=2", f"{GPU_USER}@{GPU_HOST}",
             "nvidia-smi --query-gpu=memory.used,utilization.gpu --format=csv,noheader,nounits"],
            capture_output=True, text=True, timeout=5,
        ).stdout.strip()
        mem, util = (int(float(v)) for v in out.split(","))
        data = {"ok": True, "mem": mem, "util": util}
    except (OSError, ValueError, subprocess.SubprocessError):
        pass
    _gpu_cache.update(ts=time.time(), data=data)
    return data


def router_stats(window: int = 300) -> dict:
    """Summarize recent AI router calls within the last `window` seconds."""
    out = {"calls": 0, "ok": 0, "fail": 0, "last": "-", "last_ms": 0, "vision": 0}
    if not ROUTER_LOG:
        return out
    try:
        with open(ROUTER_LOG, "rb") as fh:
            fh.seek(0, 2)
            size = fh.tell()
            fh.seek(max(0, size - 200_000))
            lines = fh.read().decode(errors="replace").splitlines()
    except OSError:
        return out
    cutoff = time.time() - window
    import datetime as _dt
    for line in reversed(lines):
        try:
            d = json.loads(line)
            ts = _dt.datetime.strptime(d["time"], "%Y-%m-%dT%H:%M:%S%z").timestamp()
        except (ValueError, KeyError, TypeError):
            continue
        if ts < cutoff:
            break
        out["calls"] += 1
        if d.get("status") == "ok":
            out["ok"] += 1
        else:
            out["fail"] += 1
        if out["last"] == "-":
            out["last"] = str(d.get("backend", "-"))[:10]
            out["last_ms"] = int(float(d.get("latency") or 0) * 1000)
        if (d.get("requirements") or {}).get("vision"):
            out["vision"] += 1
    return out


def check_tcp(host: str, port: int) -> bool:
    start = time.monotonic()
    try:
        with socket.create_connection((host, port), timeout=2):
            return (time.monotonic() - start) < 2
    except OSError:
        return False


def adb_devices() -> int:
    try:
        out = subprocess.run([ADB, "devices"], capture_output=True, text=True, timeout=5).stdout
    except (OSError, subprocess.SubprocessError):
        return -1
    return sum(1 for line in out.splitlines()[1:] if line.strip() and "\t" in line)


def workbench() -> dict:
    try:
        with urllib.request.urlopen(WORKBENCH + "/api/status", timeout=3) as resp:
            st = json.load(resp)
        return {
            "ok": True,
            "mode": st.get("mode") or "-",
            "state": (st.get("agent") or {}).get("state") or "-",
            "serial": st.get("serial") or "-",
        }
    except Exception:  # noqa: BLE001
        return {"ok": False, "mode": "-", "state": "-", "serial": "-"}


def collect() -> dict:
    now = datetime.now()
    gw = check_gateway()
    return {
        "ts": int(time.time()),
        "time": now.strftime("%H:%M"),
        "date": now.strftime("%m-%d"),
        "gw_ok": gw["ok"],
        "gw_ms": gw["ms"],
        "nas_ok": check_tcp(NAS_HOST, NAS_PORT),
        "brain": check_brain(),
        "router": router_stats(),
        "gpu": check_gpu(),
        "phone": adb_devices(),
        "wb": workbench(),
    }


def snapshot() -> dict:
    with _lock:
        if time.time() - _cache["ts"] < CACHE_TTL and _cache["data"]:
            return _cache["data"]
        data = collect()
        data["hits"] = sum(_hits.values())
        data["clients"] = dict(_hits)
        _cache.update(ts=time.time(), data=data)
        return data


class Handler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:  # noqa: N802
        ip = self.client_address[0]
        _hits[ip] = _hits.get(ip, 0) + 1
        if self.path.split("?")[0] != "/status":
            self.send_error(404)
            return
        body = json.dumps(snapshot(), ensure_ascii=False).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_args) -> None:
        pass


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="0.0.0.0")
    ap.add_argument("--port", type=int, default=8899)
    ns = ap.parse_args()
    srv = ThreadingHTTPServer((ns.host, ns.port), Handler)
    print(f"status server on http://{ns.host}:{ns.port}/status", flush=True)
    srv.serve_forever()


if __name__ == "__main__":
    main()

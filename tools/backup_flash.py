#!/usr/bin/env python3
"""分块备份 ESP32 的 4MB Flash（CH340 整片读取不稳定时的替代方案）。

整片 read_flash 在 CH340 + macOS 上会在 60–70% 处丢字节；分块读取可以绕开
长传输的累积错误。每块先按 256KB 读，失败则退到 4×64KB；全部成功才输出备份。

  python3 scripts/phone/backup_flash.py --port /dev/cu.usbserial-10
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
import time

BLOCK = 256 * 1024
SMALL = 64 * 1024
TOTAL = 4 * 1024 * 1024
ATTEMPTS = 3


def esptool_path() -> str:
    here = os.path.dirname(os.path.abspath(__file__))
    candidate = os.path.abspath(os.path.join(
        here, "../../hardware/esp32-phone-agent/vendor/esp32-android-agent/.venv/bin/esptool"))
    return candidate if os.path.exists(candidate) else "esptool"


def read_range(port: str, offset: int, size: int, path: str, baud: int) -> bytes | None:
    # ROM loader（--no-stub）在 CH340 上比 stub 稳定：实测同样区间 stub 丢字节、no-stub 通过
    cmd = [esptool_path(), "--port", port, "--baud", str(baud), "--no-stub",
           "read_flash", hex(offset), hex(size), path]
    out = subprocess.run(cmd, capture_output=True, text=True, timeout=150)
    if out.returncode == 0 and os.path.exists(path) and os.path.getsize(path) == size:
        with open(path, "rb") as fh:
            return fh.read()
    tail = out.stderr.strip().splitlines()[-1][:110] if out.stderr else "unknown"
    print(f"  {hex(offset)}+{size // 1024}K failed: {tail}", flush=True)
    return None


def read_block(port: str, offset: int, baud: int, tmpdir: str) -> bytes | None:
    path = os.path.join(tmpdir, f"{offset:07x}.bin")
    for attempt in range(1, ATTEMPTS + 1):
        data = read_range(port, offset, BLOCK, path, baud)
        if data:
            return data
        time.sleep(1)
    print(f"  {hex(offset)} 退到 4×64KB", flush=True)
    parts = []
    for sub in range(4):
        off = offset + sub * SMALL
        for attempt in range(1, ATTEMPTS + 1):
            data = read_range(port, off, SMALL, path, baud)
            if data:
                parts.append(data)
                break
            time.sleep(1)
        else:
            return None
    return b"".join(parts)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", required=True)
    ap.add_argument("--out", default="hardware/esp32-phone-agent/backups/factory-4mb.bin")
    ap.add_argument("--baud", type=int, default=230400)
    ns = ap.parse_args()

    os.makedirs(os.path.dirname(os.path.abspath(ns.out)), exist_ok=True)
    tmpdir = "/tmp/esp32-chunks"
    os.makedirs(tmpdir, exist_ok=True)

    started = time.time()
    with open(ns.out, "wb") as full:
        for offset in range(0, TOTAL, BLOCK):
            data = read_block(ns.port, offset, ns.baud, tmpdir)
            if data is None:
                print(json.dumps({"error": "block_failed", "offset": hex(offset)}))
                full.close()
                os.remove(ns.out)
                return 1
            full.write(data)
            print(f"{hex(offset)} ok ({len(data) // 1024}K)", flush=True)

    size = os.path.getsize(ns.out)
    digest = hashlib.sha256(open(ns.out, "rb").read()).hexdigest()
    with open(ns.out + ".sha256", "w") as fh:
        fh.write(f"{digest}  {os.path.basename(ns.out)}\n")
    print(json.dumps({"backup": ns.out, "bytes": size, "sha256": digest,
                      "seconds": round(time.time() - started, 1)}))
    return 0 if size == TOTAL else 1


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""HTTP-to-UART daemon for ESP32-S3-N16R8 USB-OTG phone controller.

Topology:
  Host PC (USB/COM /dev/ttyUSB* or /dev/serial/by-id/*)
    --> ESP32-S3-N16R8 (UART0 @ 115200)
    --> Native USB-OTG HID (TouchScreen + Keyboard + Mouse + ConsumerControl)
    --> Target Android phone (e.g. Android 9, 1080x2340)

Compatible with legacy :5007 endpoints (/status, /tap, /tap_box, /swipe, /oled)
while adding direct pixel-accurate touch, long_press, path, type, key, scroll, stop.
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

try:
    import termios
    SERIAL_ERRORS: tuple[type[BaseException], ...] = (OSError, termios.error)
except ImportError:
    SERIAL_ERRORS = (OSError,)

import serial
SERIAL_ERRORS = (serial.SerialException, *SERIAL_ERRORS)


def discover_serial_port(preferred: str | None = None) -> str:
    if preferred:
        if os.path.exists(preferred):
            return preferred
        raise FileNotFoundError(f'Preferred ESP32-S3 UART serial device not found: {preferred}')
    by_id = sorted(glob.glob('/dev/serial/by-id/usb-1a86_USB_Serial*'))
    if by_id:
        return by_id[0]
    for pattern in ('/dev/ttyUSB*', '/dev/ttyACM*', '/dev/cu.wchusbserial*', '/dev/cu.usbserial*'):
        hits = sorted(glob.glob(pattern))
        if hits:
            return hits[0]
    raise FileNotFoundError('No ESP32-S3 UART serial device found')


def discover_adb_target(preferred: str | None = None) -> str | None:
    if preferred:
        return preferred
    try:
        out = subprocess.check_output(['adb', 'devices'], text=True, timeout=3)
    except Exception:
        return None
    devices = []
    for line in out.splitlines()[1:]:
        parts = line.split()
        if len(parts) >= 2 and parts[1] == 'device':
            devices.append(parts[0])
    for d in devices:
        if ':' in d:
            return d
    return devices[0] if devices else None


class SerialBridge:
    def __init__(self, port: str | None, baud: int = 115200):
        self.preferred_port = port
        self.baud = baud
        self.active_port: str | None = None
        self.ser: serial.Serial | None = None
        self.lock = threading.Lock()
        try:
            self.connect()
        except Exception:
            self.ser = None
            self.active_port = None

    def connect(self) -> None:
        port = discover_serial_port(self.preferred_port)
        s = serial.Serial()
        s.port = port
        s.baudrate = self.baud
        s.timeout = 1.0
        s.dtr = False
        s.rts = False
        s.open()
        time.sleep(0.3)
        s.reset_input_buffer()
        self.ser = s
        self.active_port = port

    def send(self, payload: dict, timeout_s: float = 6.0) -> dict:
        with self.lock:
            for attempt in range(2):
                try:
                    if self.ser is None or not self.ser.is_open:
                        self.connect()
                    assert self.ser is not None
                    self.ser.reset_input_buffer()
                    self.ser.write((json.dumps(payload, ensure_ascii=False) + '\n').encode('utf-8'))
                    self.ser.flush()
                    deadline = time.time() + timeout_s
                    raw_lines: list[str] = []
                    while time.time() < deadline:
                        line = self.ser.readline().decode(errors='replace').strip()
                        if not line:
                            continue
                        raw_lines.append(line)
                        try:
                            data = json.loads(line)
                            if isinstance(data, dict) and data.get('event') == 'boot':
                                continue
                            return data
                        except Exception:
                            pass
                    return {'ok': False, 'err': 'timeout', 'raw': raw_lines}
                except SERIAL_ERRORS as exc:
                    try:
                        if self.ser:
                            self.ser.close()
                    except Exception:
                        pass
                    self.ser = None
                    self.active_port = None
                    if attempt == 0:
                        time.sleep(0.4)
                        continue
                    return {'ok': False, 'err': f'serial_error: {exc}'}
            return {'ok': False, 'err': 'unreachable'}


BRIDGE: SerialBridge | None = None
ADB_TARGET: str | None = None


def check_adb_online(target: str | None) -> tuple[str | None, bool]:
    resolved = discover_adb_target(target)
    if not resolved:
        return None, False
    try:
        out = subprocess.check_output(['adb', '-s', resolved, 'get-state'], text=True, timeout=2).strip()
        return resolved, out == 'device'
    except Exception:
        return resolved, False


class Handler(BaseHTTPRequestHandler):
    def _send_json(self, code: int, data: dict) -> None:
        body = json.dumps(data, ensure_ascii=False).encode('utf-8')
        self.send_response(code)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _read_json_body(self) -> dict:
        length = int(self.headers.get('Content-Length', '0') or '0')
        if length <= 0:
            return {}
        raw = self.rfile.read(min(length, 65536)).decode('utf-8', errors='replace')
        return json.loads(raw)

    def do_GET(self) -> None:
        assert BRIDGE is not None
        u = urlparse(self.path)
        qs = parse_qs(u.query)

        if u.path == '/status':
            res = BRIDGE.send({'cmd': 'status'})
            adb_id, adb_ok = check_adb_online(ADB_TARGET)
            res['serial_port'] = BRIDGE.active_port
            res['adb_target'] = adb_id
            res['adb_online'] = adb_ok
            self._send_json(200, res)
            return

        if u.path == '/tap':
            x = int(qs['x'][0])
            y = max(1, int(qs['y'][0]))
            coord = qs.get('coord', ['pixel'])[0]
            dur = int(qs.get('duration_ms', ['50'])[0])
            res = BRIDGE.send({'cmd': 'tap', 'x': x, 'y': y, 'coord': coord, 'duration_ms': dur})
            self._send_json(200, res)
            return

        if u.path == '/tap_box':
            x1, y1 = int(qs['x1'][0]), int(qs['y1'][0])
            x2, y2 = int(qs['x2'][0]), int(qs['y2'][0])
            tx = (x1 + x2) // 2
            ty = max(1, (y1 + y2) // 2)
            coord = qs.get('coord', ['pixel'])[0]
            res = BRIDGE.send({'cmd': 'tap', 'x': tx, 'y': ty, 'coord': coord})
            res['hit'] = bool(res.get('ok'))
            res['tx'] = tx
            res['ty'] = ty
            self._send_json(200, res)
            return

        if u.path == '/long_press':
            x = int(qs['x'][0])
            y = max(1, int(qs['y'][0]))
            coord = qs.get('coord', ['pixel'])[0]
            dur = int(qs.get('duration_ms', ['650'])[0])
            res = BRIDGE.send({'cmd': 'long_press', 'x': x, 'y': y, 'coord': coord, 'duration_ms': dur}, timeout_s=8.0)
            self._send_json(200, res)
            return

        if u.path == '/swipe':
            x1, y1 = int(qs['x1'][0]), max(1, int(qs['y1'][0]))
            x2, y2 = int(qs['x2'][0]), max(1, int(qs['y2'][0]))
            coord = qs.get('coord', ['pixel'])[0]
            dur = int(qs.get('duration_ms', ['300'])[0])
            res = BRIDGE.send(
                {'cmd': 'swipe', 'x1': x1, 'y1': y1, 'x2': x2, 'y2': y2, 'coord': coord, 'duration_ms': dur},
                timeout_s=max(6.0, dur / 1000.0 + 3.0),
            )
            self._send_json(200, res)
            return

        if u.path == '/scroll':
            lines = int(qs.get('lines', ['0'])[0])
            pan = int(qs.get('pan', ['0'])[0])
            res = BRIDGE.send({'cmd': 'scroll', 'lines': lines, 'pan': pan})
            self._send_json(200, res)
            return

        if u.path == '/type':
            text = qs.get('text', [''])[0]
            delay_ms = int(qs.get('delay_ms', ['12'])[0])
            timeout_s = max(6.0, len(text) * (delay_ms + 5) / 1000.0 + 3.0)
            res = BRIDGE.send({'cmd': 'type', 'text': text, 'delay_ms': delay_ms}, timeout_s=timeout_s)
            self._send_json(200, res)
            return

        if u.path == '/key':
            key = qs.get('key', [''])[0]
            mods = qs.get('mods', [])
            res = BRIDGE.send({'cmd': 'key', 'key': key, 'mods': mods})
            self._send_json(200, res)
            return

        if u.path == '/stop':
            res = BRIDGE.send({'cmd': 'stop'})
            self._send_json(200, res)
            return

        if u.path == '/config':
            payload = {'cmd': 'config'}
            if 'screen_w' in qs:
                payload['screen_w'] = int(qs['screen_w'][0])
            if 'screen_h' in qs:
                payload['screen_h'] = int(qs['screen_h'][0])
            res = BRIDGE.send(payload)
            self._send_json(200, res)
            return

        if u.path == '/oled':
            payload = {'cmd': 'oled'}
            for k in ('line1', 'line2', 'line3', 'line4'):
                if k in qs:
                    payload[k] = qs[k][0]
            res = BRIDGE.send(payload)
            self._send_json(200, res)
            return

        self._send_json(404, {'ok': False, 'err': 'not_found'})

    def do_POST(self) -> None:
        assert BRIDGE is not None
        u = urlparse(self.path)
        try:
            body = self._read_json_body()
        except Exception as exc:
            self._send_json(400, {'ok': False, 'err': f'bad_json: {exc}'})
            return

        cmd_map = {
            '/tap': 'tap',
            '/long_press': 'long_press',
            '/swipe': 'swipe',
            '/path': 'path',
            '/type': 'type',
            '/key': 'key',
            '/scroll': 'scroll',
            '/config': 'config',
            '/stop': 'stop',
        }
        if u.path not in cmd_map:
            self._send_json(404, {'ok': False, 'err': 'not_found'})
            return
        body['cmd'] = cmd_map[u.path]
        dur = int(body.get('duration_ms', 300) or 300)
        res = BRIDGE.send(body, timeout_s=max(6.0, dur / 1000.0 + 3.0))
        self._send_json(200, res)

    def log_message(self, fmt: str, *args) -> None:
        pass


def main() -> None:
    global BRIDGE, ADB_TARGET
    parser = argparse.ArgumentParser(description='ESP32-S3 USB-OTG phone controller HTTP daemon')
    parser.add_argument('--host', default=os.environ.get('ESP32_DAEMON_HOST', '127.0.0.1'))
    parser.add_argument('--port', type=int, default=int(os.environ.get('ESP32_DAEMON_PORT', '5007')))
    parser.add_argument('--serial', default=os.environ.get('ESP32_SERIAL_PORT'))
    parser.add_argument('--adb', default=os.environ.get('ADB_SERIAL'))
    args = parser.parse_args()

    ADB_TARGET = args.adb
    BRIDGE = SerialBridge(args.serial)
    srv = ThreadingHTTPServer((args.host, args.port), Handler)
    print(f'ESP32-S3 OTG daemon listening on {args.host}:{args.port} (serial={BRIDGE.active_port})', flush=True)
    srv.serve_forever()


if __name__ == '__main__':
    main()

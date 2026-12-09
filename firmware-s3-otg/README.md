# ESP32-S3 → Android Native USB HID Bridge

Make an ESP32-S3 behave as the phone's **own** touchscreen and keyboard over USB-OTG.
No root, no ADB, no accessibility service, no screen-casting overlay.

A host PC sends JSON commands over UART; the board translates them into native HID
reports that Android accepts as coming from a real input device.

```
Host PC ──UART0 115200──> ESP32-S3-N16R8 ──USB-OTG (TinyUSB)──> Android phone
         JSON lines                       Multi-Touch Digitizer
                                          + Keyboard + Consumer Control
```

## Why this is not just "send an HID mouse report"

The naive version — register a mouse, move the cursor, click — does not produce a
clean touch. On Android 9 the kernel merges it into a **pointer** device: only
`BTN_LEFT` is accepted, the system draws and accelerates a cursor, and absolute
coordinates come out scaled (`2.65x` overshoot in our first build, requiring
calibration and a "go home and retry" pass).

Android decides touchscreen-vs-pointer from the HID descriptor, not from the app:

- register as a mouse → `Touch Input Mapper (mode - pointer)`
- register a proper **Multi-Touch Digitizer** (`Contact Identifier 0x51`,
  `Contact Count 0x54`, feature `Contact Count Maximum 0x55`) → the kernel
  sets `INPUT_PROP_DIRECT` and splits it out as `mode - direct`

Only the second one gives pixel-exact taps, which is what this firmware does.
Details and the descriptor dump are in [`docs/06-s3-usb-direct-touch.md`](../docs/06-s3-usb-direct-touch.md).

## Measured result

| Item | Result |
|---|---|
| Enumeration | `hid-multitouch` splits into 3 devices: touchscreen (`Classes: 0x80000014`), keyboard, consumer control |
| Touch mode | `Touch Input Mapper (mode - direct)`, `DeviceType: touchScreen` |
| Accuracy | requested `x=540, y=1200` → `Last Cooked Touch: pointerCount=1, x=540.494, y=1200.493` |
| Latency | tap ≈ 50 ms hold, configurable; `long_press` default 650 ms |
| Cancel | a blocking gesture polls UART and aborts on `{"cmd":"stop"}` |

## Hardware

- ESP32-S3-N16R8 (16 MB flash, 8 MB OPI PSRAM) — `esp32-s3-devkitc-1` target
- UART0 on the CH340 bridge → host PC (`/dev/ttyUSB*`, `/dev/cu.wchusbserial*`)
- Native USB port → phone (OTG)
- Tested against an Android 9 device at 1080×2340

## Build

```bash
pio run -e esp32_s3_n16r8           # firmware
pio run -e esp32_s3_n16r8 -t upload # flash
```

Two things cost us a day each, both are already set in `platformio.ini`:

1. **Flash mode.** This N16R8 board loops in `ets_loader` watchdog resets under
   `QIO`. It needs `board_build.flash_mode = dio` + `memory_type = dio_opi`.
2. **USB CDC.** `ARDUINO_USB_MODE=0` and `ARDUINO_USB_CDC_ON_BOOT=0`, otherwise
   the core grabs the native USB port for serial and TinyUSB never enumerates.

If you flash a merged image manually, include `boot_app0.bin` at `0xe000` —
without it the board boots into the ROM loader.

## Command protocol (UART, one JSON object per line)

| `cmd` | Key fields | Notes |
|---|---|---|
| `status` | — | firmware version, screen size, USB mounted |
| `config` | `w`, `h` | screen resolution, persisted in NVS |
| `tap` | `x`, `y`, `hold_ms?` | direct touch, no cursor |
| `long_press` | `x`, `y`, `duration_ms` | default 650 ms |
| `swipe` | `x1,y1,x2,y2`, `duration_ms?` | interpolated |
| `path` | `points:[[x,y],…]`, `duration_ms` | multi-point gesture |
| `scroll` | `lines`, `dir` | implemented as a touch drag, not wheel |
| `type` | `text` | ASCII only; non-ASCII is rejected on purpose |
| `key` | `key`, `mods:["ctrl"]` | named keys + consumer controls |
| `stop` | — | aborts the in-flight gesture |
| `oled` | `line1`, `line2` | optional status display |

Every command answers with `{"ok":true|false, "action":…}` or
`{"ok":false,"err":"…"}`.

## Host bridge

`tools/s3_otg_daemon.py` exposes the serial link as a small HTTP API so any script
(or a phone-automation stack) can drive it:

```bash
pip install pyserial
python3 tools/s3_otg_daemon.py --port 5007 --serial /dev/ttyUSB0
```

```bash
curl 'http://127.0.0.1:5007/tap?x=540&y=1200'
curl 'http://127.0.0.1:5007/long_press?x=540&y=1200&duration_ms=1500'
curl 'http://127.0.0.1:5007/type' -d 'hello world'
curl 'http://127.0.0.1:5007/status'
```

Host, port, serial device and ADB target are all env-configurable
(`ESP32_DAEMON_HOST`, `ESP32_DAEMON_PORT`, `ESP32_SERIAL_PORT`, `ADB_SERIAL`).

## Limitations

- ASCII keyboard only — for multi-language UTF-8 input (spaces/symbols, accented Latin, emoji, non-Latin scripts) you need an IME bridge such as ADBKeyBoard on the phone side.
- `scroll` is a drag gesture; apps that distinguish wheel events won't treat it as one.
- No multi-touch >1 simultaneous contact yet: the report descriptor is there, the
  gesture layer only emits single-finger paths.
- One phone at a time; the HID descriptor is built at boot.

## Status

Working prototype, extracted from a larger phone-automation setup. Firmware and
host bridge only — the orchestration layer that consumed it is not included.

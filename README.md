# ESP32 Phone Automation Kit

A DIY kit that turns an ESP32 into a **physical control layer for your own phone** plus a **live status display** for your AI workstation.

## Free vs Packaged Kit

| Option | What you get | Best for |
| --- | --- | --- |
| **This repo (free)** | Firmware source, PlatformIO config, `firmware-s3-otg/` direct-touch driver, core Python CLI tools (`uia.py`, `flow.py`, `status_server.py`), and quick-start docs. | Makers and engineers self-assembling and debugging their own rig. |
| **[MCPmarket Packaged Kit ($19 one-time)](https://mcpmarket.com/tools/skills/mp-android-esp32-automation-kit-09bc26e4)** | Production playbook covering Flutter `&#10;` / `\u200b` sanitization & sibling retargeting, ADBKeyboard multi-language/UTF-8 & custom numeric keypad scripts, ESP32-S3 USB-OTG + BLE `0.88–0.94` calibration SOPs, vendor ROM matrix + 30 days of setup support (`hanxmone@gmail.com`). | Teams wanting tested edge-case playbooks and 30-day setup help. |
| **[Direct Checkout ($19 one-time)](https://buy.polar.sh/polar_cl_kzLGF25YaALcTOtahn6JmyrFFcD4K2mHC1c4J02X7OL)** | Same Packaged Kit v0.0.3 + 30-day setup support (`support@byteautoai.site`), instant download via [Byte Auto LLC](https://byteautoai.site/). | Direct purchase with VAT/sales-tax invoice via Polar. |

## What you get

- `firmware/` — compiled ESP32 firmware (BLE HID keyboard + mouse, plus 0.96" OLED status screen) and full source
- `firmware-s3-otg/` — **ESP32-S3 native USB-OTG build**: the board enumerates as the phone's own
  multi-touch screen + keyboard, so taps are pixel-exact with no BLE pairing and no ADB for input.
  See [`firmware-s3-otg/README.md`](firmware-s3-otg/README.md)
- `tools/` — host-side Python scripts (screenshot, tap, type, UI automation, flow runner, screenshot-to-CSV lead extraction)
- `tools/workbench.py` and `tools/estop.sh` are optional: they talk to the free open-source android_agent workbench, which is not bundled
- `docs/` — wiring, flashing, quick start, troubleshooting, limitations
- `tools/mock_vision.py` — a tiny fake vision server so you can test the pipeline without any model account
- `flows/` — ready-to-edit JSON automation flows

## What you need

- ESP32 30-pin dev board (classic ESP32, 4 MB flash, CH340 or CP2102)
- 0.96" I2C OLED (SSD1306, 4 pins: GND / VCC / SCL / SDA)
- 4 jumper wires, one USB data cable
- A computer running Python 3.10+
- **Android**: USB debugging enabled (ADB) — automation runs over ADB
- **iPhone**: pair the board over Bluetooth — keyboard input works, pointer needs AssistiveTouch

## Quick start

1. Wire the OLED: GND→GND, VCC→3V3, SCL→GPIO22, SDA→GPIO21.
2. Copy `firmware/src/config.h.example` to `config.h` and fill in your Wi-Fi and status server URL.
3. Flash: `pio run -d firmware -t upload --upload-port /dev/cu.usbserial-XXXX`
4. On your computer: `python3 tools/status_server.py --port 8899`, then open `http://<your-ip>:8899/status`.
5. The OLED cycles three pages every 21 seconds: live status (10 s), AI router calls and latency (8 s), and an animated smiley (3 s).

## Important hardware & OS limitations

- **Android + BLE keyboard does not work on some vendor ROMs.** Some heavily customized OEM Android skins (tested on Android 9 and Android 16 vendor ROMs) connect and pair but never subscribe to HID reports. Use ADB for Android.
  If you need clean touch input on Android, use `firmware-s3-otg/` instead: it skips BLE entirely and
  presents a native USB multi-touch digitizer, which Android maps to `mode - direct` (pixel-exact taps,
  no cursor). That build is what solved this limitation for us.
- **iPhone works over BLE** (keyboard verified; pointer appears with AssistiveTouch).
- One board runs one firmware: the included build does BLE + display together.
- The status screen needs a small HTTP endpoint on your computer (included).
- Wi-Fi credentials are stored in `config.h` in plain text — keep that file private.

## License

Firmware derives from the MIT-licensed ESP32 Android Agent project; host scripts are provided for personal use with this kit.
# ESP32 Phone Automation Kit - Quick Start Manual

Version 1.0 - Digital download - No hardware included

## 1. What this kit is

A small ESP32 firmware plus a set of Python tools that let you control your own phone from a computer, and show your workstation status on a 0.96 inch OLED.

- **Hands**: BLE keyboard and mouse (works on iPhone, and on many Android builds)
- **Eyes**: ADB screenshots and on-screen control lookup (Android)
- **Screen**: live gateway / GPU / AI router / NAS / phone status, with a small smiley animation

## 2. What you need

| Item | Note |
| --- | --- |
| ESP32 30-pin dev board | classic ESP32, 4 MB flash, CH340 or CP2102 |
| 0.96 inch I2C OLED | SSD1306, 4 pins |
| 4 jumper wires | female to female |
| USB data cable | charge-only cables will not work |
| Computer | Python 3.10+, PlatformIO for building |

## 3. Wiring

| OLED pin | ESP32 pin |
| --- | --- |
| GND | GND |
| VCC | 3V3 (never 5V) |
| SCL | GPIO22 |
| SDA | GPIO21 |

Most modules answer at address 0x3C. If the screen stays dark, set OLED_ADDR to 0x3D in config.h.

## 4. Configure and flash

1. Copy firmware/src/config.h.example to firmware/src/config.h.
2. Fill in your 2.4 GHz Wi-Fi name, password and the status server URL.
3. Build and upload:

```
pio run -d firmware
pio run -d firmware -t upload --upload-port /dev/cu.usbserial-XXXX
```

## 5. Run the status server

```
pip install pillow
export GATEWAY_URL=http://your-router:4000 NAS_HOST=your-nas GPU_HOST=your-gpu-host
python3 tools/status_server.py --port 8899
```

Open http://localhost:8899/status in a browser. Every field is optional: leave an environment variable empty and that probe is skipped.

## 6. Control an Android phone

1. Enable Developer options and USB debugging, then approve the computer.
2. Confirm the phone appears in adb devices.
3. Run:

```
export ADB_SERIAL=<serial>
python3 tools/uia.py dump
python3 tools/uia.py tap Settings
python3 tools/flow.py flows/check-settings.json
```

## 7. Control an iPhone

1. Pair Android Agent BLE in Settings - Bluetooth.
2. Turn on Settings - Accessibility - Touch - AssistiveTouch so the pointer appears.
3. Send keystrokes through the serial protocol documented in firmware/PROTOCOL.md.

## 8. Turn screenshots into a lead sheet

```
export VISION_URL=http://127.0.0.1:8898/v1/chat/completions VISION_MODEL=mock
python3 tools/mock_vision.py --port 8898 &
python3 tools/leads_extract.py shot.png --out leads.csv
```

tools/mock_vision.py returns canned answers so you can test the pipeline before plugging in a real vision model.

## 9. Troubleshooting

| Symptom | Fix |
| --- | --- |
| OLED dark | check 3.3 V, SDA/SCL not swapped, try 0x3D |
| NO WIFI on screen | Wi-Fi must be 2.4 GHz, check password |
| adb devices empty | data cable, USB debugging, approve prompt |
| BLE device missing on Android | some vendor ROMs do not subscribe to HID; use ADB |
| Upload fails | add --no-stub, try another USB port |

## 10. Safety and terms

Use this kit only on devices and accounts you own. Follow the terms of service of every app and platform you automate. Do not use it to bypass security controls or to operate accounts that are not yours.

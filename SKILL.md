---
name: android-esp32-automation
description: Production Android, Flutter UI, and ESP32 HID automation guide covering uiautomator2 semantic tree character verification, custom Flutter keypad interaction, ADBKeyboard Base64 Unicode injection, and ESP32 BLE/USB-OTG calibration for mobile QA.
---

# Android, Flutter UI & ESP32 HID Automation

## Core Engineering Rules

1. **Semantic UI tree is the source of truth, not screenshots**:
   - OCR and vision guesses drift across fonts, watermarks, and resolutions. Always verify field values and UI state transitions via `uiautomator2` `dump_hierarchy()` (`text` / `content-desc`).
   - **Flutter widget quirks**: Custom Flutter widgets often expose outer `View` containers with `content-desc` containing `&#10;` line breaks and `\u200b` zero-width spaces while showing `EditText count 0`. Normalize with `html.unescape()` and strip `\u200b` before string matching.
2. **Exit code 0 != state applied**:
   - `Broadcast completed: result=0` or serial `{"ok":true}` only confirms dispatch. Confirm effect by reading back the UI tree, `mInputShown=true`, or focus changes.
3. **Coordinates expire immediately**:
   - After any scroll, dialog, or soft keyboard pop-up, stale coordinates invalidate. Always compute bounding-box centers `((x1+x2)//2, (y1+y2)//2)` from a fresh `dump_hierarchy()`.
   - Row labels (e.g., `"Price"`) are often non-focusable; tap the numeric value region directly.
4. **Fail fast — never brute-force coordinates**:
   - If two consecutive taps fail to trigger the expected state transition, halt and re-dump the semantic tree rather than corrupting form fields.

## Reliable Multi-Language & UTF-8 Input (ADBKeyboard)

```bash
# 1) Verify and activate ADBKeyboard IME (most silent failures stem from system IME resets)
adb shell ime enable com.android.adbkeyboard/.AdbIME
adb shell ime set    com.android.adbkeyboard/.AdbIME

# 2) Tap target field and verify soft keyboard visibility
adb shell dumpsys input_method | grep mInputShown   # must be true

# 3) Inject Base64 UTF-8 payload (safe for English spaces/quotes, newlines, accented Latin, emoji, and international scripts)
B64=$(base64 -w0 /path/to/text.txt)
adb shell am broadcast -a ADB_INPUT_B64 --es msg "$B64"
```

## Custom Flutter Numeric Keypads

Many mobile apps implement custom Flutter numeric keypads (`content-desc="0".."9"`, `"Delete"`, `"Confirm"`) that ignore `adb shell input text`, `ADB_INPUT_B64`, and raw pointer taps. Drive them reliably by tapping key descriptions via `uiautomator2` and reading back the displayed value:

```python
import uiautomator2 as u2

d = u2.connect("<DEVICE_SERIAL>")
for key in ["2", "9", "9"]:
    d(description=key).click()
d(description="Confirm").click()
```

## ESP32 BLE Mouse Overshoot vs USB-OTG Digitizer

- **Classic ESP32 BLE Mouse**: Android `PointerVelocityControlParameters` applies cursor acceleration to fast relative deltas (measured **~2.65x overshoot**). Divide target deltas by a calibrated scale factor and verify via post-move UI hierarchy checks.
- **ESP32-S3 USB-OTG Digitizer**: Maps absolute touch coordinates (`0..32767`) directly to screen pixels `(x, y)` with zero pointer acceleration overshoot, ideal when paired with wireless ADB (`adb tcpip 5555`).

## Included Toolkit

- `tools/uia.py`: ADB UI hierarchy dump, node search, and center-coordinate tap helper.
- `tools/flow.py`: JSON-driven multi-step Android UI flow runner (examples in `flows/`).
- `tools/status_server.py`: Local HTTP status feed for the ESP32 OLED hardware monitor.
- `firmware/`: Complete PlatformIO ESP32 BLE HID + OLED source code and `config.h.example`.

## Compliance & Safety Notice

Designed strictly for developer-owned devices, hardware test labs, and authorized mobile QA automation. Never commit Wi-Fi credentials (`config.h`) or device serial numbers to public repositories.

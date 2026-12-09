# Limitations

- Android automation uses ADB input. Some apps (banking, DRM) may detect debugging.
- BLE keyboard/mouse works on iPhone and on standard Android builds, but **not** on the two vendor ROMs we tested.
- One ESP32 can run either BLE + display (included) — there is no second radio.
- Multi-language and full UTF-8 text input (English with spaces/quotes/symbols, accented Latin, emoji, and international scripts) on Android uses an extra IME app (ADBKeyBoard), since stock `adb shell input text` only accepts plain unescaped ASCII.
- Use only on devices and accounts you own, and follow each platform's terms.
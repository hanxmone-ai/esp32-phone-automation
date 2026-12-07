# Troubleshooting

| Symptom | Fix |
|---|---|
| OLED stays dark | Check VCC is 3V3, SDA/SCL not swapped, try address 0x3D |
| `adb devices` empty | Use a data cable, enable USB debugging, approve the prompt |
| BLE device not visible on Android | Some vendor ROMs cannot subscribe to HID; use ADB |
| iPhone has no pointer | Enable Settings → Accessibility → Touch → AssistiveTouch |
| Upload fails on macOS | Add `--no-stub` for CH340 boards, try another USB port |
| Screen shows NO WIFI | Fill Wi-Fi in `config.h` and reflash |
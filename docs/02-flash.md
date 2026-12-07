# Flashing

First copy `firmware/src/config.h.example` to `firmware/src/config.h` and fill in your Wi-Fi and status server URL.

```bash
pip install platformio
pio run -d firmware
pio run -d firmware -t upload --upload-port /dev/cu.usbserial-XXXX
```

Before flashing a board that already has other firmware, back up its flash:

```bash
python3 tools/backup_flash.py --port /dev/cu.usbserial-XXXX
```

Note: CH340 boards on macOS read flash more reliably with `--no-stub`.
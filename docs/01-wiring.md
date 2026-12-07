# Wiring

| OLED pin | ESP32 pin |
|---|---|
| GND | GND |
| VCC | 3V3 |
| SCL | GPIO22 |
| SDA | GPIO21 |

Use 3.3 V only. Most 0.96" modules are at I2C address 0x3C; if the screen stays dark, try 0x3D.

The board connects to your computer with a USB **data** cable (charge-only cables will not work).
#pragma once
#include <Arduino.h>

// Logical HID coordinate space for absolute Touchscreen Digitizer (0..32767)
constexpr int TOUCH_LOGICAL_MAX = 32767;

// Default target phone resolution (1080x2340 test device)
constexpr int DEFAULT_SCREEN_W = 1080;
constexpr int DEFAULT_SCREEN_H = 2340;

// Convert pixel coordinate to HID logical coordinate [0, 32767]
inline uint16_t pixelToHid(int px, int screenMax) {
    if (screenMax <= 1) return 0;
    if (px < 0) px = 0;
    if (px >= screenMax) px = screenMax - 1;
    uint32_t scaled = (uint32_t(px) * uint32_t(TOUCH_LOGICAL_MAX) + uint32_t(screenMax - 1) / 2) / uint32_t(screenMax - 1);
    if (scaled > uint32_t(TOUCH_LOGICAL_MAX)) scaled = TOUCH_LOGICAL_MAX;
    return uint16_t(scaled);
}

// Convert ASCII character to USB HID keycode + modifier mask (US QWERTY)
inline bool asciiToHidKey(char c, uint8_t &keycode, uint8_t &mods) {
    mods = 0;
    if (c >= 'a' && c <= 'z') { keycode = uint8_t(c - 'a' + 4); return true; }
    if (c >= 'A' && c <= 'Z') { keycode = uint8_t(c - 'A' + 4); mods = 0x02; return true; }
    if (c >= '1' && c <= '9') { keycode = uint8_t(c - '1' + 30); return true; }
    if (c == '0') { keycode = 39; return true; }
    if (c == '\n' || c == '\r') { keycode = 40; return true; }
    if (c == '\t') { keycode = 43; return true; }

    const char *plain = " -=[]\\;'`,./";
    const char *shifted = " _+{}|:\"~<>?";
    const uint8_t codes[] = {44, 45, 46, 47, 48, 49, 51, 52, 53, 54, 55, 56};
    for (size_t i = 0; i < 12; ++i) {
        if (c == plain[i]) { keycode = codes[i]; return true; }
        if (c == shifted[i]) { keycode = codes[i]; mods = 0x02; return true; }
    }
    const char *symbols = "!@#$%^&*()";
    for (size_t i = 0; i < 10; ++i) {
        if (c == symbols[i]) {
            keycode = (i == 9) ? 39 : uint8_t(30 + i);
            mods = 0x02;
            return true;
        }
    }
    return false;
}

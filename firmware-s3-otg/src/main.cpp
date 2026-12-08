// ESP32-S3-N16R8 Dual-USB Phone Controller
// - UART0 (CH340 COM port) <-> host PC (JSON lines @ 115200)
// - Native USB-OTG (TinyUSB HID) <-> Android Phone (TouchScreen + Keyboard + Mouse + ConsumerControl)
#include <Arduino.h>
#include <ArduinoJson.h>
#include <Preferences.h>
#include <USB.h>
#include <USBHID.h>
#include <USBHIDConsumerControl.h>
#include <USBHIDKeyboard.h>
#include <tusb.h>
#include "s3_protocol.h"

#ifndef FW_VERSION
#define FW_VERSION "s3-otg-v1.0"
#endif

constexpr uint8_t TOUCH_REPORT_ID = 6;
constexpr uint8_t TOUCH_FEATURE_REPORT_ID = 7;
constexpr size_t LINE_LIMIT = 2048;

// Standard Multi-Touch Digitizer HID Report Descriptor (0..32767)
// Includes Contact Identifier (0x51), Contact Count (0x54), and Feature Contact Count Max (0x55)
// so Linux hid-multitouch sets INPUT_PROP_DIRECT and splits TouchScreen into direct touch mode.
static const uint8_t TOUCH_REPORT_DESC[] = {
    0x05, 0x0D,        // Usage Page (Digitizers)
    0x09, 0x04,        // Usage (Touch Screen)
    0xA1, 0x01,        // Collection (Application)
    0x85, TOUCH_REPORT_ID, //   Report ID (6)
    0x09, 0x22,        //   Usage (Finger)
    0xA1, 0x02,        //   Collection (Logical)
    0x09, 0x42,        //     Usage (Tip Switch)
    0x15, 0x00,        //     Logical Minimum (0)
    0x25, 0x01,        //     Logical Maximum (1)
    0x75, 0x01,        //     Report Size (1)
    0x95, 0x01,        //     Report Count (1)
    0x81, 0x02,        //     Input (Data, Var, Abs)
    0x75, 0x07,        //     Report Size (7)
    0x95, 0x01,        //     Report Count (1)
    0x81, 0x03,        //     Input (Const, Var, Abs) - padding
    0x09, 0x51,        //     Usage (Contact Identifier)
    0x75, 0x08,        //     Report Size (8)
    0x95, 0x01,        //     Report Count (1)
    0x81, 0x02,        //     Input (Data, Var, Abs)
    0x05, 0x01,        //     Usage Page (Generic Desktop)
    0x09, 0x30,        //     Usage (X)
    0x15, 0x00,        //     Logical Minimum (0)
    0x26, 0xFF, 0x7F,  //     Logical Maximum (32767)
    0x35, 0x00,        //     Physical Minimum (0)
    0x46, 0xFF, 0x7F,  //     Physical Maximum (32767)
    0x75, 0x10,        //     Report Size (16)
    0x95, 0x01,        //     Report Count (1)
    0x81, 0x02,        //     Input (Data, Var, Abs)
    0x09, 0x31,        //     Usage (Y)
    0x81, 0x02,        //     Input (Data, Var, Abs)
    0xC0,              //   End Collection (Logical)
    0x05, 0x0D,        //   Usage Page (Digitizers)
    0x09, 0x54,        //   Usage (Contact Count)
    0x15, 0x00,        //   Logical Minimum (0)
    0x25, 0x01,        //   Logical Maximum (1)
    0x75, 0x08,        //   Report Size (8)
    0x95, 0x01,        //   Report Count (1)
    0x81, 0x02,        //   Input (Data, Var, Abs)
    0x85, TOUCH_FEATURE_REPORT_ID, //   Report ID (7)
    0x09, 0x55,        //   Usage (Contact Count Maximum)
    0x25, 0x01,        //   Logical Maximum (1)
    0x75, 0x08,        //   Report Size (8)
    0x95, 0x01,        //   Report Count (1)
    0xB1, 0x02,        //   Feature (Data, Var, Abs)
    0xC0               // End Collection (Application)
};

struct __attribute__((packed)) TouchReport {
    uint8_t tip;          // bit0: Tip Switch
    uint8_t contactId;    // 0
    uint16_t x;           // 0..32767
    uint16_t y;           // 0..32767
    uint8_t contactCount; // 1
};

class USBHIDTouchScreen : public USBHIDDevice {
public:
    USBHID hid;
    USBHIDTouchScreen() {
        static bool initialized = false;
        if (!initialized) {
            initialized = true;
            hid.addDevice(this, sizeof(TOUCH_REPORT_DESC));
        }
    }
    uint16_t _onGetDescriptor(uint8_t *dst) override {
        memcpy(dst, TOUCH_REPORT_DESC, sizeof(TOUCH_REPORT_DESC));
        return sizeof(TOUCH_REPORT_DESC);
    }
    uint16_t _onGetFeature(uint8_t report_id, uint8_t *buffer, uint16_t len) override {
        if (report_id == TOUCH_FEATURE_REPORT_ID && len >= 1) {
            buffer[0] = 1; // Contact Count Maximum = 1
            return 1;
        }
        return 0;
    }
    void begin() { hid.begin(); }
    bool ready() { return hid.ready(); }
    bool sendTouch(bool down, uint16_t x, uint16_t y) {
        TouchReport rpt;
        rpt.tip = down ? 0x01 : 0x00;
        rpt.contactId = 0;
        rpt.x = x;
        rpt.y = y;
        rpt.contactCount = 1;
        return hid.SendReport(TOUCH_REPORT_ID, &rpt, sizeof(rpt), 25);
    }
};

USBHIDTouchScreen Touch;
USBHIDKeyboard Keyboard;
USBHIDConsumerControl Consumer;
Preferences nvs;

int screenW = DEFAULT_SCREEN_W;
int screenH = DEFAULT_SCREEN_H;
String inputLine;
bool droppingLine = false;
bool stopRequested = false;
uint16_t lastTouchX = 16384;
uint16_t lastTouchY = 16384;

inline bool usbMounted() {
    return tud_mounted() && !tud_suspended();
}

void releaseAllInputs() {
    Touch.sendTouch(false, lastTouchX, lastTouchY);
    Keyboard.releaseAll();
    Consumer.release();
}

void sendResponse(JsonDocument &doc) {
    serializeJson(doc, Serial);
    Serial.println();
}

void replyError(const char *action, const char *err) {
    JsonDocument doc;
    doc["ok"] = false;
    if (action && *action) doc["action"] = action;
    doc["err"] = err;
    doc["usb_ready"] = usbMounted();
    sendResponse(doc);
}

// Convert coordinate value in pixel / norm(0..1000) / hid(0..32767) into HID 0..32767
bool mapCoord(int rawX, int rawY, const String &coordMode, uint16_t &hx, uint16_t &hy) {
    if (coordMode == "hid") {
        if (rawX < 0 || rawX > TOUCH_LOGICAL_MAX || rawY < 0 || rawY > TOUCH_LOGICAL_MAX) return false;
        hx = uint16_t(rawX);
        hy = uint16_t(rawY);
        return true;
    }
    if (coordMode == "norm") {
        if (rawX < 0 || rawX > 1000 || rawY < 0 || rawY > 1000) return false;
        hx = pixelToHid(rawX, 1001);
        hy = pixelToHid(rawY, 1001);
        return true;
    }
    // default: pixel
    if (rawX < 0 || rawX >= screenW || rawY < 0 || rawY >= screenH) return false;
    hx = pixelToHid(rawX, screenW);
    hy = pixelToHid(rawY, screenH);
    return true;
}

// Poll UART during blocking gestures so "stop" cancels immediately
bool waitWithStopCheck(uint32_t ms) {
    uint32_t start = millis();
    static String auxLine;
    while (millis() - start < ms) {
        while (Serial.available()) {
            char c = char(Serial.read());
            if (c == '\n') {
                auxLine.trim();
                if (auxLine.indexOf("\"stop\"") >= 0) {
                    stopRequested = true;
                    auxLine = "";
                    return false;
                }
                auxLine = "";
            } else if (auxLine.length() < 256) {
                auxLine += c;
            }
        }
        if (!usbMounted()) return false;
        delay(2);
    }
    return true;
}

bool performTouchTap(uint16_t hx, uint16_t hy, uint32_t holdMs) {
    stopRequested = false;
    lastTouchX = hx;
    lastTouchY = hy;
    if (!Touch.sendTouch(true, hx, hy)) return false;
    bool ok = waitWithStopCheck(holdMs);
    Touch.sendTouch(false, hx, hy);
    return ok && !stopRequested;
}

bool performTouchSwipe(uint16_t hx1, uint16_t hy1, uint16_t hx2, uint16_t hy2, uint32_t durationMs) {
    stopRequested = false;
    const uint32_t stepMs = 10;
    int steps = int(durationMs / stepMs);
    if (steps < 4) steps = 4;
    if (steps > 400) steps = 400;

    lastTouchX = hx1;
    lastTouchY = hy1;
    if (!Touch.sendTouch(true, hx1, hy1)) return false;
    if (!waitWithStopCheck(15)) {
        Touch.sendTouch(false, hx1, hy1);
        return false;
    }

    for (int i = 1; i <= steps; ++i) {
        uint16_t cx = uint16_t(int32_t(hx1) + (int32_t(hx2) - int32_t(hx1)) * i / steps);
        uint16_t cy = uint16_t(int32_t(hy1) + (int32_t(hy2) - int32_t(hy1)) * i / steps);
        lastTouchX = cx;
        lastTouchY = cy;
        if (!Touch.sendTouch(true, cx, cy) || !waitWithStopCheck(stepMs)) {
            Touch.sendTouch(false, cx, cy);
            return false;
        }
    }
    // Hold briefly at end point to prevent unintended fling when caller wants slow drag
    waitWithStopCheck(15);
    Touch.sendTouch(false, hx2, hy2);
    return !stopRequested;
}

uint8_t lookupNamedKey(const String &name, uint16_t &consumerCode) {
    consumerCode = 0;
    if (name == "enter" || name == "return") return KEY_RETURN;
    if (name == "backspace") return KEY_BACKSPACE;
    if (name == "esc" || name == "escape") return KEY_ESC;
    if (name == "tab") return KEY_TAB;
    if (name == "space") return ' ';
    if (name == "delete" || name == "del") return KEY_DELETE;
    if (name == "up") return KEY_UP_ARROW;
    if (name == "down") return KEY_DOWN_ARROW;
    if (name == "left") return KEY_LEFT_ARROW;
    if (name == "right") return KEY_RIGHT_ARROW;
    if (name == "home_key") return KEY_HOME;
    if (name == "end") return KEY_END;
    if (name == "page_up") return KEY_PAGE_UP;
    if (name == "page_down") return KEY_PAGE_DOWN;
    // Android Consumer Control navigation & media keys
    if (name == "home") { consumerCode = CONSUMER_CONTROL_HOME; return 0; }
    if (name == "back") { consumerCode = CONSUMER_CONTROL_BACK; return 0; }
    if (name == "search") { consumerCode = CONSUMER_CONTROL_SEARCH; return 0; }
    if (name == "vol_up") { consumerCode = CONSUMER_CONTROL_VOLUME_INCREMENT; return 0; }
    if (name == "vol_down") { consumerCode = CONSUMER_CONTROL_VOLUME_DECREMENT; return 0; }
    if (name == "mute") { consumerCode = CONSUMER_CONTROL_MUTE; return 0; }
    if (name == "play_pause") { consumerCode = CONSUMER_CONTROL_PLAY_PAUSE; return 0; }
    if (name == "power") { consumerCode = CONSUMER_CONTROL_POWER; return 0; }
    if (name.length() == 1) return uint8_t(name[0]);
    return 0;
}

void handleCommand(const String &line) {
    JsonDocument doc;
    if (deserializeJson(doc, line) || !doc.is<JsonObject>()) {
        replyError("", "invalid_json");
        return;
    }
    JsonObjectConst obj = doc.as<JsonObjectConst>();
    String cmd = obj["cmd"].is<const char *>() ? obj["cmd"].as<String>() : "";
    if (cmd.isEmpty() && obj["op"].is<const char *>()) {
        cmd = obj["op"].as<String>();
    }

    if (cmd == "status") {
        JsonDocument out;
        out["ok"] = true;
        out["fw"] = FW_VERSION;
        out["chip"] = "esp32s3";
        out["transport"] = "uart_to_usb_otg_hid";
        out["usb_mounted"] = usbMounted();
        out["usb_ready"] = usbMounted() && Touch.ready();
        out["screen_w"] = screenW;
        out["screen_h"] = screenH;
        out["panic"] = false;
        sendResponse(out);
        return;
    }

    if (cmd == "stop") {
        stopRequested = true;
        releaseAllInputs();
        JsonDocument out;
        out["ok"] = true;
        out["action"] = "stop";
        out["usb_ready"] = usbMounted();
        sendResponse(out);
        return;
    }

    if (cmd == "oled") {
        JsonDocument out;
        out["ok"] = true;
        out["action"] = "oled";
        out["note"] = "no_oled_on_s3";
        sendResponse(out);
        return;
    }

    if (cmd == "config") {
        int w = obj["screen_w"] | screenW;
        int h = obj["screen_h"] | screenH;
        if (w < 100 || w > 8192 || h < 100 || h > 8192) {
            replyError("config", "invalid_resolution");
            return;
        }
        screenW = w;
        screenH = h;
        nvs.putInt("screen_w", screenW);
        nvs.putInt("screen_h", screenH);
        JsonDocument out;
        out["ok"] = true;
        out["action"] = "config";
        out["screen_w"] = screenW;
        out["screen_h"] = screenH;
        sendResponse(out);
        return;
    }

    if (!usbMounted()) {
        replyError(cmd.c_str(), "usb_not_mounted");
        return;
    }

    String coordMode = obj["coord"].is<const char *>() ? obj["coord"].as<String>() : "pixel";

    if (cmd == "tap" || cmd == "long_press") {
        if (!obj["x"].is<int>() || !obj["y"].is<int>()) {
            replyError(cmd.c_str(), "missing_xy");
            return;
        }
        int x = obj["x"].as<int>();
        int y = obj["y"].as<int>();
        uint16_t hx = 0, hy = 0;
        if (!mapCoord(x, y, coordMode, hx, hy)) {
            replyError(cmd.c_str(), "coord_out_of_range");
            return;
        }
        uint32_t defaultHold = (cmd == "long_press") ? 650 : 50;
        uint32_t holdMs = obj["duration_ms"].is<uint32_t>() ? obj["duration_ms"].as<uint32_t>() : defaultHold;
        if (holdMs < 20) holdMs = 20;
        if (holdMs > 5000) holdMs = 5000;

        bool ok = performTouchTap(hx, hy, holdMs);
        JsonDocument out;
        out["ok"] = ok;
        out["action"] = cmd;
        out["x"] = x;
        out["y"] = y;
        out["hid_x"] = hx;
        out["hid_y"] = hy;
        out["coord"] = coordMode;
        if (!ok) out["err"] = stopRequested ? "stopped" : "hid_send_failed";
        sendResponse(out);
        return;
    }

    if (cmd == "swipe") {
        if (!obj["x1"].is<int>() || !obj["y1"].is<int>() || !obj["x2"].is<int>() || !obj["y2"].is<int>()) {
            replyError("swipe", "missing_coords");
            return;
        }
        int x1 = obj["x1"].as<int>(), y1 = obj["y1"].as<int>();
        int x2 = obj["x2"].as<int>(), y2 = obj["y2"].as<int>();
        uint16_t hx1 = 0, hy1 = 0, hx2 = 0, hy2 = 0;
        if (!mapCoord(x1, y1, coordMode, hx1, hy1) || !mapCoord(x2, y2, coordMode, hx2, hy2)) {
            replyError("swipe", "coord_out_of_range");
            return;
        }
        uint32_t dur = obj["duration_ms"].is<uint32_t>() ? obj["duration_ms"].as<uint32_t>() : 300;
        if (dur < 50) dur = 50;
        if (dur > 5000) dur = 5000;

        bool ok = performTouchSwipe(hx1, hy1, hx2, hy2, dur);
        JsonDocument out;
        out["ok"] = ok;
        out["action"] = "swipe";
        out["hid_x1"] = hx1; out["hid_y1"] = hy1;
        out["hid_x2"] = hx2; out["hid_y2"] = hy2;
        if (!ok) out["err"] = stopRequested ? "stopped" : "hid_send_failed";
        sendResponse(out);
        return;
    }

    if (cmd == "path") {
        if (!obj["points"].is<JsonArrayConst>()) {
            replyError("path", "missing_points");
            return;
        }
        JsonArrayConst pts = obj["points"].as<JsonArrayConst>();
        if (pts.size() < 2 || pts.size() > 32) {
            replyError("path", "invalid_points_count");
            return;
        }
        uint16_t hxs[32], hys[32];
        size_t count = 0;
        for (JsonVariantConst v : pts) {
            if (!v.is<JsonArrayConst>()) { replyError("path", "bad_point"); return; }
            JsonArrayConst p = v.as<JsonArrayConst>();
            if (p.size() != 2 || !p[0].is<int>() || !p[1].is<int>()) { replyError("path", "bad_point"); return; }
            if (!mapCoord(p[0].as<int>(), p[1].as<int>(), coordMode, hxs[count], hys[count])) {
                replyError("path", "coord_out_of_range");
                return;
            }
            ++count;
        }
        uint32_t dur = obj["duration_ms"].is<uint32_t>() ? obj["duration_ms"].as<uint32_t>() : 500;
        if (dur < 50) dur = 50;
        if (dur > 8000) dur = 8000;
        uint32_t segMs = dur / uint32_t(count - 1);
        if (segMs < 20) segMs = 20;

        stopRequested = false;
        bool ok = Touch.sendTouch(true, hxs[0], hys[0]);
        for (size_t i = 1; ok && i < count; ++i) {
            int steps = int(segMs / 10);
            if (steps < 2) steps = 2;
            for (int s = 1; s <= steps; ++s) {
                uint16_t cx = uint16_t(int32_t(hxs[i - 1]) + (int32_t(hxs[i]) - int32_t(hxs[i - 1])) * s / steps);
                uint16_t cy = uint16_t(int32_t(hys[i - 1]) + (int32_t(hys[i]) - int32_t(hys[i - 1])) * s / steps);
                lastTouchX = cx; lastTouchY = cy;
                if (!Touch.sendTouch(true, cx, cy) || !waitWithStopCheck(10)) { ok = false; break; }
            }
        }
        Touch.sendTouch(false, lastTouchX, lastTouchY);
        JsonDocument out;
        out["ok"] = ok && !stopRequested;
        out["action"] = "path";
        out["points"] = count;
        if (!ok || stopRequested) out["err"] = stopRequested ? "stopped" : "hid_send_failed";
        sendResponse(out);
        return;
    }

    if (cmd == "scroll") {
        // Scroll via touch swipe when mouse descriptor is omitted for pure TouchScreen classification
        int lines = obj["lines"] | 0;
        if (lines == 0) {
            JsonDocument out; out["ok"] = true; out["action"] = "scroll"; out["lines"] = 0; sendResponse(out); return;
        }
        int midX = screenW / 2;
        int midY = screenH / 2;
        int dy = max(-screenH / 3, min(screenH / 3, lines * 120));
        uint16_t hx1 = pixelToHid(midX, screenW), hy1 = pixelToHid(midY, screenH);
        uint16_t hx2 = pixelToHid(midX, screenW), hy2 = pixelToHid(midY + dy, screenH);
        bool ok = performTouchSwipe(hx1, hy1, hx2, hy2, 220);
        JsonDocument out;
        out["ok"] = ok;
        out["action"] = "scroll";
        out["lines"] = lines;
        sendResponse(out);
        return;
    }

    if (cmd == "type") {
        const char *text = obj["text"].as<const char *>();
        if (!text || !*text) {
            replyError("type", "empty_text");
            return;
        }
        uint32_t delayMs = obj["delay_ms"].is<uint32_t>() ? obj["delay_ms"].as<uint32_t>() : 12;
        if (delayMs > 200) delayMs = 200;
        stopRequested = false;
        size_t len = strlen(text);
        size_t sent = 0;
        for (size_t i = 0; i < len; ++i) {
            if (uint8_t(text[i]) > 127) {
                replyError("type", "non_ascii_use_adbkeyboard");
                return;
            }
        }
        for (size_t i = 0; i < len; ++i) {
            Keyboard.write(uint8_t(text[i]));
            ++sent;
            if (delayMs && !waitWithStopCheck(delayMs)) {
                Keyboard.releaseAll();
                replyError("type", "stopped");
                return;
            }
        }
        JsonDocument out;
        out["ok"] = true;
        out["action"] = "type";
        out["len"] = sent;
        sendResponse(out);
        return;
    }

    if (cmd == "key") {
        String keyName = obj["key"].is<const char *>() ? obj["key"].as<String>() : "";
        keyName.toLowerCase();
        uint16_t consumerCode = 0;
        uint8_t kc = lookupNamedKey(keyName, consumerCode);
        if (!kc && !consumerCode) {
            replyError("key", "unknown_key");
            return;
        }
        if (consumerCode) {
            Consumer.press(consumerCode);
            delay(40);
            Consumer.release();
        } else {
            if (obj["mods"].is<JsonArrayConst>()) {
                for (JsonVariantConst mv : obj["mods"].as<JsonArrayConst>()) {
                    String m = mv.as<String>();
                    m.toLowerCase();
                    if (m == "ctrl") Keyboard.press(KEY_LEFT_CTRL);
                    else if (m == "shift") Keyboard.press(KEY_LEFT_SHIFT);
                    else if (m == "alt") Keyboard.press(KEY_LEFT_ALT);
                    else if (m == "gui" || m == "win" || m == "meta") Keyboard.press(KEY_LEFT_GUI);
                }
            }
            Keyboard.press(kc);
            delay(35);
            Keyboard.releaseAll();
        }
        JsonDocument out;
        out["ok"] = true;
        out["action"] = "key";
        out["key"] = keyName;
        sendResponse(out);
        return;
    }

    replyError(cmd.c_str(), "unknown_cmd");
}

void setup() {
    // UART0 via CH340 COM port -> host PC
    Serial.begin(115200);
    inputLine.reserve(LINE_LIMIT);

    nvs.begin("s3otg", false);
    screenW = nvs.getInt("screen_w", DEFAULT_SCREEN_W);
    screenH = nvs.getInt("screen_h", DEFAULT_SCREEN_H);

    // Native USB-OTG -> Phone HID
    USB.productName("ByteAuto S3 OTG HID");
    USB.manufacturerName("ByteAuto");
    Touch.begin();
    Keyboard.begin();
    Consumer.begin();
    USB.begin();

    delay(200);
    JsonDocument boot;
    boot["event"] = "boot";
    boot["fw"] = FW_VERSION;
    boot["chip"] = "esp32s3";
    boot["screen_w"] = screenW;
    boot["screen_h"] = screenH;
    sendResponse(boot);
}

void loop() {
    for (int n = 0; n < 128 && Serial.available(); ++n) {
        char c = char(Serial.read());
        if (c == '\n') {
            if (inputLine.endsWith("\r")) inputLine.remove(inputLine.length() - 1);
            if (!droppingLine && !inputLine.isEmpty()) {
                handleCommand(inputLine);
            }
            inputLine = "";
            droppingLine = false;
        } else {
            if (inputLine.length() >= LINE_LIMIT) {
                droppingLine = true;
                inputLine = "";
            }
            if (!droppingLine) inputLine += c;
        }
    }
    delay(1);
}

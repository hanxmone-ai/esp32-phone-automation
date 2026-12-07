// Serial-to-BLE HID bridge for classic ESP32. See hardware/PROTOCOL.md.
// MIT; ESP32 Android Agent contributors.
// Pointer homing approach adapted from esp32-iphone-agent, Copyright (c) 2026 Henry Yuan.
// https://github.com/onehumanbeing/esp32-iphone-agent (see repository LICENSE / NOTICE).
#include "action_engine.h"
#include "ble_diagnostics.h"
#include <atomic>
#include <Arduino.h>
#include <ArduinoJson.h>
#include "protocol_validation.h"
#include <BLEDevice.h>
#include <BLE2902.h>
#include <BLEHIDDevice.h>
#include <BLESecurity.h>
#include <esp_system.h>

#include "config.h"
#include <ArduinoJson.h>
#include <HTTPClient.h>
#include <U8g2lib.h>
#include <WiFi.h>
#include <Wire.h>
#include <freertos/FreeRTOS.h>
#include <freertos/semphr.h>
#include <freertos/task.h>

U8G2_SSD1306_128X64_NONAME_F_HW_I2C display(U8G2_R0, U8X8_PIN_NONE);

constexpr size_t LINE_LIMIT = 1024;
BLEHIDDevice *hid;
BLECharacteristic *keyboardInput, *mouseInput;
std::atomic<bool> authenticated{false}, restartAdvertising{false};
std::atomic<bool> linkConnected{false};
std::atomic<int> authError{-1};
std::atomic<bool> reportFailed{false};
bool previousConnection = false;
String session, inputLine;
uint32_t heartbeatAt = 0, lastId = 0;
bool droppingLine = false;
uint8_t buttons = 0;

// Report 1: boot-style keyboard. Report 2: relative mouse, wheel and pan.
const uint8_t REPORT_MAP[] = {
    0x05,0x01,0x09,0x06,0xA1,0x01,0x85,0x01,0x05,0x07,
    0x19,0xE0,0x29,0xE7,0x15,0x00,0x25,0x01,0x75,0x01,0x95,0x08,0x81,0x02,
    0x95,0x01,0x75,0x08,0x81,0x01,0x95,0x06,0x75,0x08,0x15,0x00,0x25,0x65,
    0x05,0x07,0x19,0x00,0x29,0x65,0x81,0x00,
    0x05,0x08,0x19,0x01,0x29,0x05,0x95,0x05,0x75,0x01,0x91,0x02,
    0x95,0x01,0x75,0x03,0x91,0x01,0xC0,
    0x05,0x01,0x09,0x02,0xA1,0x01,0x85,0x02,0x09,0x01,0xA1,0x00,
    0x05,0x09,0x19,0x01,0x29,0x05,0x15,0x00,0x25,0x01,0x95,0x05,0x75,0x01,0x81,0x02,
    0x95,0x01,0x75,0x03,0x81,0x01,0x05,0x01,0x09,0x30,0x09,0x31,0x09,0x38,
    0x15,0x81,0x25,0x7F,0x75,0x08,0x95,0x03,0x81,0x06,
    0x05,0x0C,0x0A,0x38,0x02,0x15,0x81,0x25,0x7F,0x75,0x08,0x95,0x01,0x81,0x06,0xC0,0xC0
};

using Job = ScheduledJob<String>;
Job job;
String lastStatus, lastError;

bool subscribed(BLECharacteristic *input) {
    auto descriptor = static_cast<BLE2902 *>(input->getDescriptorByUUID(uint16_t(0x2902)));
    return descriptor && descriptor->getNotifications();
}
bool hidReady() { return authenticated && keyboardInput && mouseInput && subscribed(keyboardInput) && subscribed(mouseInput); }

void addDiagnostics(JsonDocument &doc) {
    addBleDiagnostics(doc, {linkConnected.load(), authenticated.load(),
        keyboardInput && subscribed(keyboardInput), mouseInput && subscribed(mouseInput), authError.load()});
}

void mouseReport(int x = 0, int y = 0, int wheel = 0) {
    uint8_t data[] = {buttons, uint8_t(x), uint8_t(y), uint8_t(wheel), 0};
    mouseInput->setValue(data, sizeof(data));
    if (authenticated && subscribed(mouseInput)) mouseInput->notify();
    else if (job.active) reportFailed = true;
}
void keyReport(uint8_t key = 0, uint8_t modifiers = 0) {
    uint8_t data[] = {modifiers, 0, key, 0, 0, 0, 0, 0};
    keyboardInput->setValue(data, sizeof(data));
    if (authenticated && subscribed(keyboardInput)) keyboardInput->notify();
    else if (job.active) reportFailed = true;
}
void releaseInputs() { buttons = 0; mouseReport(); keyReport(); }

void reply(uint32_t id, const char *status, const char *error = "") {
    JsonDocument doc;
    doc["v"] = 1; doc["session"] = session; doc["id"] = id;
    doc["status"] = status; doc["ble_connected"] = hidReady();
    if (!strcmp(status, "stopped")) doc["release_sent"] = hidReady() && !reportFailed;
    if (id == job.id && (!strcmp(status, "done") || !strcmp(status, "cancelled"))) {
        doc["elapsed_ms"] = job.elapsedMs; doc["button_held_ms"] = job.heldMs;
    }
    if (*error) doc["error"] = error;
    addDiagnostics(doc);
    serializeJson(doc, Serial); Serial.println();
}
void finish(const char *status, const char *error = "") {
    job.elapsedMs = millis() - job.startedAt;
    job.heldMs = job.hasPressed ? millis() - job.pressedAt : 0;
    releaseInputs();
    if (reportFailed && !strcmp(status, "done")) { status = "error"; error = "hid_report_failed"; }
    job.active = false; lastStatus = status; lastError = error;
    reply(job.id, status, error);
}
void invalidate(const char *error) {
    if (job.active) finish("error", error);
    else releaseInputs();
    session = "";
}


void consume(const String &line) {
    JsonDocument doc;
    auto parsed = deserializeJson(doc, line);
    if (parsed || !doc.is<JsonObject>()) { reply(0, "error", "invalid_json"); return; }
    JsonObjectConst obj = doc.as<JsonObjectConst>();
    uint32_t id = obj["id"].is<uint32_t>() ? obj["id"].as<uint32_t>() : 0;
    if (!validProtocolVersion(obj)) { reply(id, "error", "protocol_version"); return; }
    String op = obj["op"].is<const char *>() ? obj["op"].as<String>() : "";
    if (op == "hello") {
        if (!id) { reply(id, "error", "invalid_id"); return; }
        invalidate("new_session");
        char buffer[33]; snprintf(buffer, sizeof(buffer), "%08lx%08lx%08lx%08lx",
            (unsigned long)esp_random(), (unsigned long)esp_random(),
            (unsigned long)esp_random(), (unsigned long)esp_random());
        session = buffer; lastId = 0; lastStatus = ""; heartbeatAt = millis(); reportFailed = false;
        JsonDocument out;
        out["v"] = 1; out["session"] = session; out["id"] = id; out["status"] = "hello";
        out["chip"] = "esp32"; out["firmware"] = "0.1.4";
        out["ble_name"] = "Android Agent BLE"; out["ble_connected"] = hidReady();
        auto caps = out["capabilities"].to<JsonArray>();
        for (const char *cap : {"tap", "swipe", "path", "long_press", "scroll", "type", "key", "wait"}) caps.add(cap);
        addDiagnostics(out);
        serializeJson(out, Serial); Serial.println(); return;
    }
    if (session.isEmpty() || !obj["session"].is<const char *>() || obj["session"].as<String>() != session) {
        reply(id, "error", "stale_session"); return;
    }
    if (op == "heartbeat") { heartbeatAt = millis(); reply(id, "heartbeat"); return; }
    // Stop is always serviced even while a gesture is active.
    if (op == "stop") {
        reportFailed = false;
        if (job.active) finish("cancelled"); else releaseInputs();
        reply(id, "stopped"); return;
    }
    if (op == "status") { reply(id, "ready"); return; }
    if (op != "action" || !id) { reply(id, "error", "invalid_command"); return; }
    switch (classifyCommand(id, lastId, job.active)) {
        case CommandDisposition::Duplicate:
            reply(id, job.active ? "running" : lastStatus.c_str(), lastError.c_str()); return;
        case CommandDisposition::Old: reply(id, "error", "old_command"); return;
        case CommandDisposition::Busy: reply(id, "error", "busy"); return;
        case CommandDisposition::New: break;
    }
    if (!hidReady()) { reply(id, "error", "ble_disconnected"); return; }

    Job next;
    next.id = id; next.nextAt = millis(); next.startedAt = next.nextAt;
    if (!prepareHidAction(obj, next)) { reply(id, "error", "invalid_action"); return; }
    // Pace relative movement below typical BLE connection batching rates.
    // Homing keeps its fast saturation reports, then settles without blocking the loop.
    next.motionInterval = 50;
    next.homeSettleMs = next.homeLeft ? 600 : 0;
    if (next.kind == "move") next.interval = next.motionInterval;
    lastId = id; lastStatus = "running"; lastError = ""; next.active = true; job = next;
    reply(id, "accepted");
}

struct HidSink {
    void mouse(int x, int y, int wheel) { mouseReport(x, y, wheel); }
    void key(uint8_t key, uint8_t mods) { keyReport(key, mods); }
    void press() { buttons = 1; mouseReport(); }
    void finish() { ::finish("done"); }
} sink;

class ServerCallbacks : public BLEServerCallbacks {
    void onConnect(BLEServer *) override { linkConnected = true; }
    void onDisconnect(BLEServer *) override {
        linkConnected = false; authenticated = false; authError = -1; restartAdvertising = true;
    }
};
class SecurityCallbacks : public BLESecurityCallbacks {
    uint32_t onPassKeyRequest() override { return 0; }
    void onPassKeyNotify(uint32_t) override {}
    bool onConfirmPIN(uint32_t) override { return false; }
    bool onSecurityRequest() override { return true; }
    void onAuthenticationComplete(esp_ble_auth_cmpl_t result) override {
        authError = result.success ? -1 : result.fail_reason;
        authenticated = result.success;
    }
};
class ReportCallbacks : public BLECharacteristicCallbacks {
    void onStatus(BLECharacteristic *, Status status, uint32_t) override {
        if (status != SUCCESS_NOTIFY && status != SUCCESS_INDICATE) reportFailed = true;
    }
};


struct StatusSnap {
    char time[8] = "--:--";
    char date[8] = "--/--";
    bool gw = false; int gwMs = 0;
    bool gpu = false; int gpuMem = 0; int gpuUtil = 0;
    bool nas = false; int phone = -1;
    bool brain = false; int brainMs = 0;
    int aiCalls = 0; int aiMs = 0; int aiFail = 0;
    char wbMode[8] = "-";
};
static StatusSnap snap;
static SemaphoreHandle_t snapLock = nullptr;
static unsigned long lastDraw = 0;

static void statusTask(void *) {
    for (;;) {
        if (WiFi.status() == WL_CONNECTED) {
            HTTPClient http;
            http.setTimeout(1500);
            if (http.begin(STATUS_URL) && http.GET() == 200) {
                JsonDocument doc;
                if (!deserializeJson(doc, http.getString())) {
                    if (xSemaphoreTake(snapLock, pdMS_TO_TICKS(200)) == pdTRUE) {
                        snprintf(snap.time, sizeof(snap.time), "%s", (const char *)(doc["time"] | "--:--"));
                        snprintf(snap.date, sizeof(snap.date), "%s", (const char *)(doc["date"] | "--/--"));
                        snap.gw = doc["gw_ok"] | false; snap.gwMs = doc["gw_ms"] | 0;
                        snap.gpu = doc["gpu"]["ok"] | false;
                        snap.gpuMem = doc["gpu"]["mem"] | 0; snap.gpuUtil = doc["gpu"]["util"] | 0;
                        snap.nas = doc["nas_ok"] | false; snap.phone = doc["phone"] | -1;
                        snap.brain = doc["brain"]["ok"] | false; snap.brainMs = doc["brain"]["ms"] | 0;
                        snap.aiCalls = doc["router"]["calls"] | 0; snap.aiMs = doc["router"]["last_ms"] | 0;
                        snap.aiFail = doc["router"]["fail"] | 0;
                        snprintf(snap.wbMode, sizeof(snap.wbMode), "%s", (const char *)(doc["wb"]["mode"] | "-"));
                        xSemaphoreGive(snapLock);
                    }
                }
                http.end();
            }
        }
        vTaskDelay(pdMS_TO_TICKS(10000));
    }
}

static void drawStatus() {
    if (xSemaphoreTake(snapLock, pdMS_TO_TICKS(100)) != pdTRUE) return;
    char line[32];
    display.clearBuffer();
    display.setFont(u8g2_font_7x13B_tf);
    display.drawStr(0, 13, snap.time);
    display.setFont(u8g2_font_5x7_tf);
    display.drawStr(98, 12, snap.date);
    display.drawHLine(0, 17, 128);
    if (WiFi.status() != WL_CONNECTED) {
        display.setFont(u8g2_font_7x13B_tf);
        display.drawStr(0, 36, "NO WIFI");
        display.setFont(u8g2_font_5x7_tf);
        display.drawStr(0, 52, "edit config.h");
        display.sendBuffer();
        xSemaphoreGive(snapLock);
        return;
    }
    display.setFont(u8g2_font_6x10_tf);
    snprintf(line, sizeof(line), "GW %s %dms", snap.gw ? "OK" : "--", snap.gwMs);
    display.drawStr(0, 29, line);
    if (snap.gpu) snprintf(line, sizeof(line), "GPU %dG %d%%", snap.gpuMem / 1024, snap.gpuUtil);
    else snprintf(line, sizeof(line), "GPU --");
    display.drawStr(0, 41, line);
    snprintf(line, sizeof(line), "AI %d/5m %.1fs", snap.aiCalls, snap.aiMs / 1000.0);
    display.drawStr(0, 53, line);
    display.setFont(u8g2_font_5x7_tf);
    snprintf(line, sizeof(line), "%s PH%d %s", snap.nas ? "NAS" : "---", snap.phone,
             authenticated.load() ? "BLE" : "adb");
    display.drawStr(0, 62, line);
    display.sendBuffer();
    xSemaphoreGive(snapLock);
}

static void drawSmiley(uint8_t frame) {
    display.clearBuffer();
    display.drawCircle(64, 28, 24);
    if (frame % 2 == 0) {
        display.drawDisc(55, 22, 3);
        display.drawDisc(73, 22, 3);
    } else {
        display.drawLine(52, 22, 58, 22);
        display.drawLine(70, 22, 76, 22);
    }
    display.drawCircle(64, 32, 13);
    display.setFont(u8g2_font_5x7_tf);
    display.drawStr(45, 62, "ALL GOOD");
    display.sendBuffer();
}

void setup() {
    Serial.begin(115200); inputLine.reserve(LINE_LIMIT);
    BLEDevice::init("Android Agent BLE");
    BLEDevice::setEncryptionLevel(ESP_BLE_SEC_ENCRYPT);
    BLEDevice::setSecurityCallbacks(new SecurityCallbacks());
    auto server = BLEDevice::createServer(); server->setCallbacks(new ServerCallbacks());
    hid = new BLEHIDDevice(server);
    keyboardInput = hid->inputReport(1); mouseInput = hid->inputReport(2); hid->outputReport(1);
    keyboardInput->setCallbacks(new ReportCallbacks()); mouseInput->setCallbacks(new ReportCallbacks());
    keyboardInput->setAccessPermissions(ESP_GATT_PERM_READ_ENCRYPTED);
    mouseInput->setAccessPermissions(ESP_GATT_PERM_READ_ENCRYPTED);
    hid->manufacturer()->setValue("ESP32 Android Agent");
    hid->pnp(0x02, 0x303A, 0x4001, 0x0100); hid->hidInfo(0, 1);
    auto security = new BLESecurity();
    security->setAuthenticationMode(ESP_LE_AUTH_BOND); security->setCapability(ESP_IO_CAP_NONE);
    security->setKeySize(16); security->setInitEncryptionKey(ESP_BLE_ENC_KEY_MASK | ESP_BLE_ID_KEY_MASK);
    security->setRespEncryptionKey(ESP_BLE_ENC_KEY_MASK | ESP_BLE_ID_KEY_MASK);
    hid->reportMap(const_cast<uint8_t *>(REPORT_MAP), sizeof(REPORT_MAP)); hid->startServices();
    auto advertising = server->getAdvertising();
    advertising->setAppearance(0x03C0); advertising->addServiceUUID(hid->hidService()->getUUID());
    advertising->setScanResponse(true); advertising->start(); hid->setBatteryLevel(100);
    releaseInputs();

    snapLock = xSemaphoreCreateMutex();
    Wire.begin(OLED_SDA, OLED_SCL);
    display.setI2CAddress(OLED_ADDR << 1);
    display.begin();
    display.setFont(u8g2_font_6x10_tf);
    display.drawStr(0, 30, "booting...");
    display.sendBuffer();
    WiFi.mode(WIFI_STA);
    WiFi.begin(WIFI_SSID, WIFI_PASS);
    xTaskCreatePinnedToCore(statusTask, "status", 4096, nullptr, 1, nullptr, 1);
}
void loop() {

    if (millis() - lastDraw > 500) {
        lastDraw = millis();
        if ((millis() % 45000UL) < 3000UL) drawSmiley((uint8_t)((millis() / 400UL) % 2));
        else drawStatus();
    }
    if (previousConnection && !authenticated) invalidate("ble_disconnected");
    previousConnection = authenticated;
    if (restartAdvertising.exchange(false)) BLEDevice::startAdvertising();
    if (!session.isEmpty() && heartbeatExpired(millis(), heartbeatAt)) invalidate("heartbeat_expired");
    // Bound work per iteration so input floods cannot starve watchdog or stop.
    for (int n = 0; n < 128 && Serial.available(); ++n) {
        char c = Serial.read();
        if (c == '\n') {
            if (inputLine.endsWith("\r")) inputLine.remove(inputLine.length() - 1);
            if (!droppingLine && !inputLine.isEmpty()) consume(inputLine);
            inputLine = ""; droppingLine = false;
        } else {
            if (inputLine.length() >= LINE_LIMIT) { droppingLine = true; inputLine = ""; }
            if (!droppingLine) inputLine += c;
        }
    }
    advanceHid(job, millis(), sink); delay(1);
    if (reportFailed.exchange(false) && !session.isEmpty()) invalidate("hid_report_failed");
}

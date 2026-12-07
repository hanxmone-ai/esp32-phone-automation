---
name: android-esp32-automation
description: 真机 Android / Flutter App 与 ESP32 HID 自动化实战指南：覆盖 uiautomator2 语义树字符级校验、Flutter 自绘控件与数字键盘解法、ADBKeyboard Base64 中文输入、以及 ESP32 BLE 指针过冲闭环与 USB-OTG 触控校准。适用于合规 QA 真机测试与自有设备效率自动化。
---

# 真机 Android / Flutter 与 ESP32 HID 自动化（QA & 自有设备）

## 核心工程铁律

1. **语义树才是真证据，截图不是**：
   - 视觉识别易受水印、字体或分辨率影响。判定「输入框是否填对、状态是否变更」一律通过 `uiautomator2` `dump_hierarchy()` 读取 `text` / `content-desc`，并与源字符串做字符级比对。
   - **Flutter 控件坑点**：Flutter 自绘控件常暴露外层 `View` 与带 `&#10;`（换行）及 `\u200b`（零宽空格）的 `content-desc`，且 `EditText count 0` 属正常现象；比对前先做 `html.unescape()` 并剔除 `\u200b`。
2. **返回码 ≠ 动作生效**：
   - `Broadcast completed: result=0` 或串口 `{"ok":true}` 只说明指令发出，必须通过读回语义树、`mInputShown=true` 或焦点变化确认生效。
3. **坐标有保质期**：
   - 每次滚动、弹窗或键盘弹出后，旧坐标全部作废。点击前必须当次 `dump_hierarchy()` 重新计算 `bounds` 中心点 `((x1+x2)//2, (y1+y2)//2)`。
   - 表单行标签（如“价格”）常不可聚焦，需直接点击数值显示区域。
4. **报错即停，不盲试坐标**：
   - 连续 2 次点击未产生预期状态变化时立即停止并重新 dump 语义树，防止误触把表单改乱。

## 中文与 Unicode 文本输入（ADBKeyboard）

```bash
# 1) 确认/切换输入法（90% 的静默失败是输入法被系统切走）
adb shell ime enable com.android.adbkeyboard/.AdbIME
adb shell ime set    com.android.adbkeyboard/.AdbIME

# 2) 点击输入框并确认软键盘已拉起
adb shell dumpsys input_method | grep mInputShown   # 必须为 true

# 3) Base64 注入（避免引号、换行、emoji 转义损坏）
B64=$(base64 -w0 /path/to/text.txt)
adb shell am broadcast -a ADB_INPUT_B64 --es msg "$B64"
```

## Flutter 自绘数字键盘解法

部分 App 的价格/数量弹窗使用 Flutter 自绘数字键盘（`content-desc="0".."9"`、`"删除"`、`"确定"`），底层会拒收 `adb shell input text`、`ADB_INPUT_B64` 以及传统 BLE 鼠标点击。稳定解法是使用 `uiautomator2` 按 `description` 逐键点击并读回校验：

```python
import uiautomator2 as u2

d = u2.connect("<DEVICE_SERIAL>")
for key in ["2", "9", "9"]:
    d(description=key).click()
d(description="确定").click()
```

## ESP32 BLE HID 指针过冲 vs USB-OTG 触控

- **经典 ESP32 BLE 鼠标模式**：Android `PointerVelocityControlParameters` 对快速相对位移会施加指针加速度（实测常见约 **`2.65x` 过冲**）。需结合目标分辨率做缩比校准，并以回读状态闭环确认命中。
- **ESP32-S3 USB-OTG Digitizer 模式**：以绝对触控坐标（`0..32767`）直接映射屏幕像素 `(x, y)`，无鼠标指针加速度过冲，适合配合无线 ADB（`adb tcpip 5555`）实现稳定单次命中。

## 工具链速查（随包附带）

- `tools/uia.py`：ADB UI 层级导出、节点定位与点击；
- `tools/flow.py`：JSON 编排的多步真机自动化流程执行器（示例见 `flows/`）；
- `tools/status_server.py`：ESP32 OLED 本地状态面板 HTTP 服务；
- `firmware/`：PlatformIO ESP32 BLE HID + OLED 完整固件源码与 `config.h.example`。

## 合规与安全提示

仅用于开发者自有设备、测试机与获得授权的 QA 自动化测试；请勿将 Wi-Fi 凭据（`config.h`）或设备序列号提交到公开代码仓库。

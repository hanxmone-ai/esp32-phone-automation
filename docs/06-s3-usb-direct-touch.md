# Native "direct touch" on Android from a USB HID device

Notes from building this bridge. The interesting part is not sending coordinates —
it is getting Android to treat the device as a touchscreen instead of a mouse.

## The symptom

First build registered a mouse plus a single-contact touch screen. On Android 9:

```
$ adb shell dumpsys input
  Device 7: ByteAuto S3 OTG HID
    Classes: 0x80000004
    Touch Input Mapper:
      DeviceType: pointer
      ...
      Last Cooked Touch: pointerCount=1, x=1434.0, y=3182.0   # expected 540 / 1200
```

Two separate problems visible there:

1. `DeviceType: pointer` + only `BTN_LEFT` accepted — taps landed as clicks with a
   visible cursor, and some apps (Flutter, games) ignored them.
2. Absolute coordinates came back scaled by ~2.65× and drifted, so every script had
   to pre-divide coordinates and then verify the landing point.

Android classifies an input node from the HID report descriptor and from which
`Usage`s are present, and `hid-multitouch` only switches a node to direct input when
it sees a digitizer collection that it considers a genuine multi-touch screen.

## What fixed it

Remove the mouse entirely, and describe a standard **Multi-Touch Digitizer**:

```
0x05, 0x0D,                  // Usage Page (Digitizers)
0x09, 0x04,                  // Usage (Touch Screen)
0xA1, 0x01,                  // Collection (Application)
0x85, 6,                     //   Report ID (6)
0x09, 0x22,                  //   Usage (Finger)
0xA1, 0x02,                  //   Collection (Logical)
0x09, 0x42,                  //     Tip Switch
0x09, 0x51,                  //     Contact Identifier      <-- required
0x09, 0x54,                  //     Contact Count           <-- required
0x05, 0x01, 0x09, 0x30,      //     Generic Desktop / X
0x26, 0xFF, 0x7F,            //     Logical Maximum 32767
0x09, 0x31,                  //     Generic Desktop / Y
0x81, 0x02,                  //     ...
0xC0,                        //   End Collection
0x09, 0x55,                  //   Contact Count Maximum  (feature) <-- required
...
```

The contact-count pair is the part people leave out. Without `0x54` + `0x55` the
node stays a single-pointer device and Android keeps the pointer mapper.

Result after the change:

```
  Device 7: ByteAuto S3 OTG HID
    Classes: 0x80000014
    Touch Input Mapper:
      DeviceType: touchScreen
      mode - direct
      Last Cooked Touch: pointerCount=1, x=540.494, y=1200.493, pressure=1.000, toolType=1
```

`mode - direct` is the whole game: taps are dispatched as raw touch events with no
cursor, no acceleration, and no coordinate scaling. Requested `540` comes back as
`540.494` — that is the 16-bit logical-space rounding (`32767` max), not a calibration
error, and it is sub-pixel at any phone resolution.

## Coordinate mapping

HID logical space is `0..32767`, the phone is `0..(w-1)`:

```
hid = round(px * 32767 / (w - 1))
```

Set the real resolution once via `{"cmd":"config","w":1080,"h":2340}`; it is stored in
NVS so it survives reboots. Wrong resolution here looks exactly like "calibration
drift" — it is not drift, it is a wrong denominator.

## Scroll

`scroll` is implemented as a touch drag with realistic timing rather than a wheel
report. A wheel report from a touchscreen node is dropped by most Android views, and
the ones that accept it scroll at a different rate than a finger would.

## Gotchas that cost time

- `ARDUINO_USB_MODE=0` + `ARDUINO_USB_CDC_ON_BOOT=0` are mandatory; otherwise the
  Arduino core claims the native USB port for `Serial` and TinyUSB never enumerates.
- Flash mode `dio` (+ `dio_opi` memory type) on this N16R8 board; `QIO` resets in a loop.
- After a phone reboot the USB node comes back but `adb tcpip 5555` must be re-issued
  once — the HID side is unaffected, only the observation channel.

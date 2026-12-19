# MeRGBW BLE lamp protocol ("Sunset light", LT-06)

Reverse engineered from `MeRGBW.APK` (package `com.mergbw.android`,
SHA-256 `8906d09b9a6ba855fb6498dc01ac534eabcf10ac62d7cecdd6e66ae2a5ea0183`).
Scanning, color and scenes have been confirmed on a real Sunset light.
Each claim below is tagged:

- **[obs]**: read directly from the decompiled code.
- **[inf]**: inferred from it.
- **[?]**: open question.

## TL;DR

The lamp uses **BLE only**. The app needs no cloud and no WiFi to control it, and
there is no pairing, encryption or login for this model.

| What | Value |
|---|---|
| GATT service | `0000fff0-0000-1000-8000-00805f9b34fb` |
| Write char | `0000fff3-0000-1000-8000-00805f9b34fb` |
| Notify char | `0000fff4-0000-1000-8000-00805f9b34fb` (enable via CCCD `0x2902` = `0100`) |
| Frame | `55 CMD FF LEN <payload…> CHK` |
| Checksum | `CHK = ~(sum of all bytes before it) & 0xFF` |

Ready-made frames for the Sunset light:

| Action | Hex to write to `fff3` |
|---|---|
| On | `5501ff0601a3` |
| Off | `5501ff0600a4` |
| Red | `5503ff08ff0000a1` |
| Green | `5503ff0800ff00a1` |
| Blue | `5503ff080000ffa1` |
| White (R=G=B=255) | `5503ff08ffffffa3` |
| Orange (255,80,0) | `5503ff08ff500051` |
| Brightness 100 % | `5505ff06643c` |
| Brightness 50 % | `5505ff06326e` |
| Scene "Sunset" (134) | `5506ff068619` |
| Query status | `5500ff05a6` |
| Query firmware version | `5502ff05a4` |

## 1. Why BLE and not WiFi

- **[obs]** The manifest has BLUETOOTH, BLUETOOTH_SCAN/CONNECT and LOCATION permissions. It has INTERNET and ACCESS_WIFI_STATE, but not CHANGE_WIFI_STATE.
- **[obs]** The code contains no WiFi provisioning: no EspTouch, SmartConfig, AirKiss, UDP sockets or MQTT.
- **[obs]** The app uses the internet only for:
  - ad SDKs (Pangle/ByteDance, Google, TikTok)
  - Firebase
  - banner and product images from `http://brand.mergbw.com`
  - analytics events (device type, model, MAC)
- **[obs]** The BLE stack is the FastBle library. Its obfuscated classes are `nl`, `y42`, `gl` and `i4`.

## 2. Discovery (advertisement)

From the scan handler in `s76.java` (case 6) **[obs]**:

- **Service UUID:** the device advertises the 16-bit UUID **`0x3519`**, as AD type `0x03` (complete list of 16-bit UUIDs), raw bytes `19 35`. The app accepts only devices that advertise it.
- **Manufacturer data:** AD type `0xFF`. Offsets count from the first data byte, *including* the 2-byte company ID:

  | Offset | Meaning |
  |---|---|
  | `[10]` | **device type** (see table below) |
  | `[11..20]` | model string (ASCII, NUL padded), e.g. `LT-06`, `LT-06A`, `TG201`, `TG609`, `TG610`, `NH69-LED` |
  | `[23..26]` | factory ID, uint32 big-endian (Sunset light = 16) |

  Bleak's `manufacturer_data` strips the company ID, so subtract 2 from each offset there.

Device types. The names come from `r23.java`; the controller classes are chosen in `DeviceDetailActivity.onCreate`.

| Type | Name in app | Controller class | Color payload | Brightness payload |
|---|---|---|---|---|
| 1 | 幻彩灯带 (addressable LED strip) | `sb0` | HSV, 4 bytes | uint16 |
| 2 | RGB灯条 (RGB light bar) | `sb0` | HSV, 4 bytes | uint16 |
| 3 | 星空灯 (star projector) | `tb0` | RGB, 3 bytes | 1 byte |
| 4 | (strip variant) | `sb0` | HSV, 4 bytes | uint16 |
| **5** | **夕阳灯 Sunset light** (LT-06 / LT-06A) | **`ub0`** | **RGB, 3 bytes** | **1 byte** |
| 6 | 幻彩灯泡 (RGBW bulb) | `vb0` | RGB + white via `0x11` | 1 byte |
| 7, 8 | RGB + cold/warm white lamp | `wb0` | HSV, 4 bytes | 1 byte |

## 3. Frame format

The builder is `j73.f(payload, cmd)` **[obs]**:

```
byte 0   0x55            magic
byte 1   CMD
byte 2   0xFF            (sequence number; 0xFF = single or last packet)
byte 3   LEN             total frame length = 5 + len(payload)
byte 4.. payload
last     CHK = (~(b0 + b1 + … + b[LEN-2])) & 0xFF
```

```python
def frame(cmd, payload=b""):
    body = bytes([0x55, cmd, 0xFF, 5 + len(payload)]) + payload
    return body + bytes([~sum(body) & 0xFF])
```

**Multi-packet frames** use `j73.h(...)` and only appear in strip DIY / segment commands `0x04` and `0x09`:

- The data is split into chunks of `MTU-8` bytes.
- Byte 2 is the chunk number, counting 1, 2, …, and the last chunk carries `0xFF`.
- These frames fold the checksum with end-around carry instead of truncating it.

The Sunset light doesn't use multi-packet frames.

**Replies** arrive on `fff4` in the same frame format. Byte 1 echoes the command, and the payload starts at byte 4 (`fl.java`, notify handler) **[obs]**.

**Pacing:** the app's write queue (`kg2`) sleeps 100 ms before and after every write **[obs]**. Keep at least about 100–200 ms between writes.

## 4. Commands for the Sunset light (type 5)

| CMD | Name | Payload | Source |
|---|---|---|---|
| `0x00` | query status | none. The lamp replies with a status frame (§5) | `x21.d`, `DeviceDetailActivity` |
| `0x01` | power | `01` = on, `00` = off | `qb0`, `jc0` |
| `0x02` | firmware version | none. The reply payload is 3 ASCII chars | `ic0`/`j5` case 4 |
| `0x03` | **set color** | `RR GG BB` (0–255 each) | `ub0.j()` |
| `0x05` | **brightness** | 1 byte, **5…100** (app slider 0…95, plus 5) | `ub0.g()`, layout `sb_brightness max=95` |
| `0x06` | scene / dynamic mode | 1 byte mode ID (§6) | `ub0.m()` |
| `0x0A` | on/off timer | 8 bytes (§7). The reply payload `[4]==00` means OK | `cb0`, `ce5`, `j5` case 3 |
| `0x0C` | clock sync | `YY YY MM DD hh mm ss WD`: the year as uint16 BE, the month 1–12, WD 1 = Mon … 7 = Sun | `x21.d` |

Behavior of the app around these commands:

- **Connection handshake** (`x21.c`) **[obs]**:
  1. Enable notify on `fff4`.
  2. Send `0x00` (status).
  3. Send `0x0C` (clock sync).

  Types 2, 3 and 5 need **no bind**. Types 1, 4, 6 and 7 send `0x0E` first:
  - Types 1 and 4 send 6 bytes of phone ID. The reply byte `[4]` is `01` = OK, `02` = "press a key on the device for 3 s", `03` = fail.
  - Types 6 and 7 send no payload. The reply byte `[4]` is `00` = OK.
- **Music tab** (`nr1`) **[obs]**: for this type, the *phone* analyzes the microphone and streams `0x03` color frames. The lamp has no music mode of its own.
- **"White noise" tab** (`l43`): phone-side audio playback only **[inf]**.
- **Static scenes** such as "Ruby glow" are just a `0x03` color with fixed RGB values (§6).

### RGBW / the white LED **[?]**

For type 5, the app only ever sends 3-byte RGB. It has no separate white channel and no colour-temperature command for this model. Whether the firmware mixes in the W die (for example at `ff ff ff`) is unknown.

Two commands drive a dedicated white channel on other models:

- Bulb (type 6): `0x11 <0..100>` sets white brightness.
- Types 7/8: `0x12 [coldBr, warmBr, coldPct, warmPct]` sets cold/warm white.

Whether the LT-06 accepts them is unknown.

## 5. Status reply (`55 00 …`), type 5

From the parser `r23.a()`, case 5 **[obs]**:

| Byte | Meaning |
|---|---|
| `[4]` | power: 1 = on |
| `[5]` | brightness (5…100; the app shows `value-5` on its slider) |
| `[6..9]` | on-timer: enable, hour, minute, weekday mask |
| `[10..13]` | off-timer: enable, hour, minute, weekday mask |

The current color and mode are **not** reported for type 5.

## 6. Scenes (Sunset light, `r23.j()`)

Dynamic modes are sent with `0x06 <id>`:

| ID | Name |
|---|---|
| 134 (`0x86`) | Sunset |
| 137 (`0x89`) | Neon lights |
| 138 (`0x8A`) | Fantasy color |
| 139 (`0x8B`) | Sunrise |
| 140 (`0x8C`) | Forest |
| 141 (`0x8D`) | Ghost |
| 142 (`0x8E`) | Midsummer Sun |
| 143 (`0x8F`) | Aurora |
| 144 (`0x90`) | Dating |
| 146 (`0x92`) | Savannah Sunset |
| 149 (`0x95`) | Disco |
| 150 (`0x96`) | Alarm |

Static "scenes" are sent as `0x03 RR GG BB`:

| Name | RGB |
|---|---|
| Tropical twilight | 255, 60, 240 |
| Green prairie | 0, 255, 0 |
| Ruby glow | 255, 40, 50 |
| Lake Placid | 255, 200, 255 |
| Sundowner | 255, 160, 0 |
| Blue starry sky | 0, 0, 255 |
| Red roses | 255, 0, 0 |
| Autumn gold | 255, 90, 0 |

Command `0x0F <0..100>` sets the dynamic-scene speed. The app sends `100 - slider`, but only for some types (1/2/4/7, as `xe2`). Whether it works on type 5 is **[?]**.

## 7. Timer payload (`0x0A`)

From `DeviceAlarmActivity` / `cb0.java`:

```
[0] on-timer enable (0/1)   [1] hour  [2] minute  [3] weekday mask
[4] off-timer enable (0/1)  [5] hour  [6] minute  [7] weekday mask
```

- **Weekday mask:** bit0 = Mon, bit1 = Tue, … bit6 = Sun. This is **[inf]**, worked out from the order of the checkboxes in the view binding.
- **Example:** on at 07:30 Mon–Fri, off disabled:

  ```
  payload 01 07 1e 1f 00 00 00 00  ->  frame 550aff0d01071e1f000000004f
  ```

The lamp keeps its own clock, so send `0x0C` first.

## 8. gatttool

gatttool is deprecated but works. The characteristic *handles* differ per firmware, so look them up first:

```sh
MAC=AA:BB:CC:DD:EE:FF
sudo hcitool lescan                           # or: bluetoothctl scan on
gatttool -b $MAC --characteristics            # find "uuid = 0000fff3-…" -> its "char value handle"
gatttool -b $MAC --char-desc                  # the 2902 descriptor right after fff4 = CCCD handle
# (add -t random if connecting fails)
```

With the handles (here assumed `0x000e` for `fff3` and `0x0012` for the `fff4` CCCD; replace with yours):

```sh
gatttool -b $MAC --char-write-req -a 0x000e -n 5501ff0601a3     # on
gatttool -b $MAC --char-write-req -a 0x000e -n 5503ff08ff0000a1 # red
gatttool -b $MAC --char-write-req -a 0x000e -n 5505ff06326e     # 50 %
gatttool -b $MAC --char-write-req -a 0x000e -n 5506ff068619     # scene Sunset
gatttool -b $MAC --char-write-req -a 0x000e -n 5501ff0600a4     # off
```

Status, with notifications:

```sh
gatttool -b $MAC -I
> connect
> char-write-req 0x0012 0100          # enable notify on fff4
> char-write-cmd 0x000e 5500ff05a6    # query status
Notification handle = 0x0011 value: 55 00 …
```

The bluetoothctl alternative needs no handle lookup:

```
bluetoothctl
> connect AA:BB:CC:DD:EE:FF
> menu gatt
> select-attribute 0000fff3-0000-1000-8000-00805f9b34fb
> write "0x55 0x01 0xff 0x06 0x01 0xa3"
```

To get any other frame as hex: `./mergbw.py frame color 10 20 30`.

## 9. Python script

`mergbw.py` needs `pip install -r requirements.txt` (bleak); the `frame` sub-command works without it.

```sh
./mergbw.py scan                                     # lists devices with UUID 0x3519 + type/model
./mergbw.py -a AA:BB:CC:DD:EE:FF --sync-time on
./mergbw.py -a AA:BB:CC:DD:EE:FF color 255 80 0
./mergbw.py -a AA:BB:CC:DD:EE:FF brightness 40
./mergbw.py -a AA:BB:CC:DD:EE:FF scene 134
./mergbw.py -a AA:BB:CC:DD:EE:FF status              # prints decoded notify reply
./mergbw.py -a AA:BB:CC:DD:EE:FF raw 5511ff0664XX    # experiment (e.g. white channel)
./mergbw.py frame brightness 75                      # just print hex
```

## 10. Other commands seen (other device types, for reference)

| CMD | Meaning | Types |
|---|---|---|
| `0x03` | HSV color: `HH HH SS SS` (hue 0–360 as uint16 BE, saturation × 1000 as uint16 BE) | 1, 2, 4, 7, 8 |
| `0x04` | per-segment colors: `01` + 20 × RGB (multi-packet) | strips |
| `0x05` | brightness as uint16 BE `(slider+5)*10` | 1, 2, 4 |
| `0x06` | mode ID as uint16 BE | 1, 2, 4 |
| `0x07` | music effect ID (device mic) | strips, 7/8 |
| `0x08` | mic sensitivity `60 + pct*0.4` | strips, 7/8 |
| `0x09` | DIY animation: `01 mode speed nFrames` + frames × 20 RGB (multi-packet) | strips |
| `0x0B` | LED count uint16 BE (1–300); reply `[4]==0` = OK | strips |
| `0x0E` | bind / auth (see §4) | 1, 4, 6, 7 |
| `0x0F` | scene speed | 1, 2, 4, 7 |
| `0x10` | star brightness | 3 |
| `0x11` | motor speed (type 3); white brightness 0–100 (type 6) | 3, 6 |
| `0x12` | `[coldBr, warmBr, coldPct, warmPct]` | 7, 8 |
| OTA | service `5833ff01-9b8b-5191-6142-22a4536ef123`: chars `…ff02` (write), `…ff03` (notify), `…ff04`. The device advertises as `PPlusOTA` in OTA mode | TG201/609/610 |

## 11. Open questions

- Is the W die reachable? Try `ff ff ff`, a 4-byte `0x03` payload, and `0x11`.
- Is `0x0F` speed honored by the LT-06?
- The weekday-bit order (§7) is an inference.
- An Android HCI snoop log of the real app (Developer options → *Enable Bluetooth HCI snoop log*) would answer these.

## 12. Analysis artefacts (to resume later)

| Path | Contents |
|---|---|
| `work/jadx/sources/` | JADX 1.4.4 decompiled Java (obfuscated names) |
| `work/jadx/resources/` | decoded manifest and resources |
| `work/jadx.log` | decompile log |
| `work/rea-evidence-bundle.json` | REA evidence (APK inventory, SHA-256) |
| `tools/jadx/` | the jadx used |

The REA Android/JADX provider was not configured: it needs `REA_JADX_MCP_JAR` (jadx-headless-mcp 0.7.1) and an MCP restart. That is why decompilation used the local jadx CLI instead.

Key classes, under `work/jadx/sources/defpackage/`:

| Class | Role |
|---|---|
| `j73` | frame builder (`f` = single frame, `h` = multi-packet) |
| `y42` / `x42` | BLE manager: UUIDs, writes, notify setup |
| `fl` | notify dispatch |
| `kg2` / `lg2` | write queue and pacing |
| `r23` | type names, status parser, scene lists (`j()` = Sunset light) |
| `gj` | base device controller |
| `ub0` | Sunset light controller |
| `sb0`, `tb0`, `vb0`, `wb0` | controllers for the other types |
| `x21` | home screen: connect handshake, clock sync |
| `s76` | advertisement parser |
| `xn6.f()` | phone ID used for bind |
| `cb0` | timer payload |
| `hm` | OTA UUIDs |

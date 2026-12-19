# MeRGBW BLE lamp control

Control MeRGBW Bluetooth LE lamps without the vendor app. The main target is
the "Sunset light" (model LT-06 / LT-06A). The protocol was reverse engineered
from the Android app `com.mergbw.android`.

![MeRGBW Sunset light glowing red on a flexible tripod](images/sunset-light.jpg)

## Quick start

```sh
pip install -r requirements.txt
./mergbw.py scan                          # find lamps (they advertise UUID 0x3519)
./mergbw.py -a AA:BB:CC:DD:EE:FF on
./mergbw.py -a AA:BB:CC:DD:EE:FF color 255 80 0
./mergbw.py -a AA:BB:CC:DD:EE:FF brightness 60   # 5..100
./mergbw.py -a AA:BB:CC:DD:EE:FF scene 134       # "Sunset"
./mergbw.py -a AA:BB:CC:DD:EE:FF off
./mergbw.py frame color 255 0 0           # print the raw hex frame, e.g. for gatttool
```

## Web app

[`index.html`](index.html) controls the lamp from the browser over
Web Bluetooth. It covers power, brightness, color and scenes. It works in
Chrome or Edge (desktop and Android) and must be served over `https://` or
`http://localhost`. On Linux you may need to enable
`chrome://flags/#enable-web-bluetooth`. To host it, enable GitHub Pages with
the source set to the repository root, or run it locally:

```sh
python3 -m http.server 8000   # then open http://localhost:8000
```

## Protocol in one line

Write `55 CMD FF LEN <payload> CHK` to characteristic `0000fff3-…` (service
`fff0`). `LEN` is the total frame length and `CHK = ~sum(previous bytes) & 0xFF`.
Replies arrive as notifications on `fff4`.

See [doc.md](doc.md) for the full command list, scene IDs, timers, other lamp
types and gatttool / bluetoothctl examples.

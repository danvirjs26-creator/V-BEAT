# V-BEAT 2.1

A desktop Spotify display and controller for a Windows PC, built by **Danvir JS**. Two pixel characters dance to the sound coming through your speakers. Wave a hand over the IR sensor for a hug.

The Windows script reads Spotify's media session and analyzes the default playback device in eight frequency bands. USB serial carries the track details, lyrics and beat signals to the ESP32 and returns button presses to Windows. Other sounds on the same output can also move the bars. The PC runs Spotify throughout.

## Controls

| Gesture | Action |
|---|---|
| Tap red | Play or pause |
| Tap blue | Next track |
| Tap both together and release | Previous track |
| Hold red / blue for 0.6 seconds | Lower / raise Windows volume |
| Wave near the IR sensor | Hug animation |

## Build

Use an ESP32 DevKit V1, a 128×64 SSD1306 I²C OLED (0x3C), an HW-201 IR sensor, two momentary buttons, a breadboard, jumpers and a USB data cable. Disconnect USB before wiring.

![V-BEAT pin connections](docs/wiring.png)

| Part | Connections on the ESP32 |
|---|---|
| OLED | GND → GND, VDD → 3V3, SCK → D22, SDA → D21 |
| IR | VCC → 3V3, GND → GND, OUT → D27 |
| Red button | D25 to GND when pressed |
| Blue button | D26 to GND when pressed |

Connect ESP32 3V3 to the breadboard + rail and GND to the − rail. Share those rails with both modules. Use one continuous section of each rail. Check the printed pin labels before applying power. Place each four-leg switch across the center gap and wire diagonally opposite legs. The sketch enables internal pull-ups.

## Run on Windows

1. In Arduino IDE install the ESP32 board package by Espressif Systems and the Adafruit SSD1306 and Adafruit GFX libraries with their dependencies.
2. Open [VBeatHearts.ino](VBeatHearts/VBeatHearts.ino), select **ESP32 Dev Module** and your USB port, then upload. Close Serial Monitor.
3. In [vbeat_sync.py](vbeat_sync.py), change `PORT = "COM9"` if your board uses another port. Both ends use 115200 baud.
4. Open Spotify desktop and play a track on this PC. With Python 3.13 installed, open PowerShell in this folder and run

```powershell
py -m pip install -r requirements.txt
py vbeat_sync.py
```

You should see the track title, dancing sprites, a mirrored equalizer and pulsing hearts. Pause to check the seated pose. Stop the script with Ctrl+C.

## Optional synchronized lyrics

Use the filename printed after `Lyrics not found` and put your own UTF-8 LRC file in [lyrics](lyrics/). Check that Windows hasn't added .txt. Use one timestamp per line in the form `[00:12.50]Your text`. Stick to 21 ASCII characters per line for a full line without scrolling. Switch tracks and return to reload. Without an LRC, the screen shows track information.

The Radhimaa preset advances lyrics by 0.85 seconds. Increase RADHIMAA_LEAD if they appear late or decrease it if early. Other songs use their own timestamps unchanged.

## Troubleshooting

- **Access denied** — close Serial Monitor and any other running copies of the script.
- **Waiting for PC** — verify the port and USB data cable, then restart the script.
- **Still bars** — check the default Windows output and restart the script after switching speakers.
- **Blank display** — check power, SDA/SCK and the display address.

## Demo video

Recording coming soon. The demo will show a track change, live bars, hand interaction and both button controls.

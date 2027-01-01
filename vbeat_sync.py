import asyncio
import serial
import unicodedata
import os
import re
from pathlib import Path
from bisect import bisect_right
import pyaudiowpatch as pyaudio
import numpy as np
import threading
import time

from pynput.keyboard import Controller, Key

from winrt.windows.media.control import (
    GlobalSystemMediaTransportControlsSessionManager
    as MediaManager
)

PORT = "COM9"
RADHIMAA_LEAD = 0.85  # seconds, increase if words appear late

class SongClock:
    def __init__(self):
        self.key = self.raw = None
        self.pos = self.at = 0.0
        self.playing = False

    def read(self, key, raw, playing, now):
        if key != self.key:
            self.key, self.raw, self.pos, self.playing = key, None, 0.0, False
        if self.playing:
            self.pos += now - self.at
        self.at = now
        if raw is not None and raw != self.raw:
            if self.raw is None or abs(raw-self.pos) > 1.25 or raw < self.raw or not self.playing:
                self.pos = raw
            self.raw = raw
        self.playing = playing
        return self.pos

BAUD = 115200

keyboard = Controller()


def clean(text):
    text = unicodedata.normalize(
        "NFKD", text or ""
    )

    text = text.encode(
        "ascii", "ignore"
    ).decode()

    return " ".join(text.split())


LYRICS_FOLDER = Path(__file__).parent / "lyrics"
LYRICS_FOLDER.mkdir(exist_ok=True)

def safe_filename(text):
    return re.sub(r'[\\/:*?"<>|]', "", text).strip()


def load_lyrics(song_title):
    filename = safe_filename(song_title) + ".lrc"
    filepath = LYRICS_FOLDER / filename

    if not filepath.exists():
        print("Lyrics not found:", filename)
        return [], []

    timestamps = []
    lines = []

    with open(filepath, "r", encoding="utf-8-sig") as file:
        for line in file:
            matches = re.findall(
                r"\[(\d+):(\d+(?:\.\d+)?)\]",
                line
            )

            if not matches:
                continue

            text = re.sub(
                r"\[\d+:\d+(?:\.\d+)?\]",
                "",
                line
            ).strip()

            for minutes, seconds in matches:
                timestamp = (
                    int(minutes) * 60 + float(seconds)
                )

                timestamps.append(timestamp)
                lines.append(text)

    ordered = sorted(
        zip(timestamps, lines),
        key=lambda item: item[0]
    )

    print("Lyrics loaded:", filename)
    print("Total lyrics detected:", len(ordered))
    print("First three lines:", ordered[:3])

    return (
        [item[0] for item in ordered],
        [item[1] for item in ordered]
    )


def current_lyric(position, timestamps, lines):
    if not timestamps:
        return None

    index = bisect_right(timestamps, position) - 1

    if index < 0:
        return None

    return lines[index]
    
# V-BEAT Audio Engine

audio_level = 0
bass_level = 0
beat_id = 0
last_audio = 0.0


bands = "00000000"

def band_packet(spectrum, masks):
    energy = np.array([np.linalg.norm(spectrum[m]) for m in masks])
    db = 20*np.log10(np.maximum(energy, 1e-8))
    return "".join(format(int(v), "X") for v in np.clip((db+72)*15/54, 0, 15))

def audio_engine():
    global bands

    global audio_level
    global bass_level
    global beat_id
    global last_audio

    CHUNK = 2048

    while True:
        try:
            with pyaudio.PyAudio() as audio:

                device = audio.get_default_wasapi_loopback()

                rate = int(device["defaultSampleRate"])
                channels = int(device["maxInputChannels"])

                print("Audio Engine Connected")
                print("Device:", device["name"])

                stream = audio.open(
                    format=pyaudio.paFloat32,
                    channels=channels,
                    rate=rate,
                    input=True,
                    input_device_index=device["index"],
                    frames_per_buffer=CHUNK
                )

                frequencies = np.fft.rfftfreq(
                    CHUNK, 1 / rate
                )

                bass_range = (
                    (frequencies >= 40) &
                    (frequencies <= 180)
                )

                window = np.hanning(CHUNK)
                edges = [35, 95, 190, 380, 760, 1520, 3040, 6080, 16000]
                masks = [(frequencies >= a) & (frequencies < b)
                         for a,b in zip(edges, edges[1:])]

                average_bass = 0.01
                last_beat = 0

                while True:

                    data = stream.read(
                        CHUNK,
                        exception_on_overflow=False
                    )

                    samples = np.frombuffer(
                        data,
                        dtype=np.float32
                    )

                    samples = samples.reshape(
                        -1, channels
                    ).mean(axis=1)

                    volume = np.sqrt(
                        np.mean(samples ** 2)
                    )

                    spectrum = np.abs(
                        np.fft.rfft(samples * window)
                    ) / CHUNK

                    bands = band_packet(spectrum, masks)
                    bass = np.sqrt(
                        np.sum(spectrum[bass_range] ** 2)
                    )

                    audio_level = min(
                        100, int(volume * 500)
                    )

                    bass_level = min(
                        100, int(bass * 1000)
                    )

                    now = time.monotonic()

                    if (
                        bass > average_bass * 1.55
                        and bass > 0.004
                        and now - last_beat > 0.24
                    ):
                        beat_id = (beat_id + 1) % 256
                        last_beat = now

                    average_bass = (
                        average_bass * 0.92 +
                        bass * 0.08
                    )

                    last_audio = now

        except Exception as error:
            print("Audio error:", error)
            time.sleep(3)

async def main():
    threading.Thread(
        target=audio_engine,
        daemon=True
    ).start()

    last_audio_send = 0.0


    print("==========================")
    print("      V-BEAT V2.1")
    print("       DAN & V")
    print("==========================")

    manager = await MediaManager.request_async()

    previous_song = None
    lyric_times = []
    lyric_lines = []
    loaded_song = None
    last_display = None

    with serial.Serial(
        PORT, BAUD, timeout=0.05
    ) as esp:

        await asyncio.sleep(2)

        esp.reset_input_buffer()

        print("ESP32 Connected!")
        print("Waiting for Spotify...")

        clock = SongClock()
        next_frame = 0
        last_packet = None
        duration = 0
        lead = 0
        deadline = 0
        session = None

        try:
            while True:
                try:
                    now = asyncio.get_running_loop().time()

                    if now >= deadline:

                        deadline = now + 0.45

                        session = next(
                            (
                                s for s in manager.get_sessions()
                                if "spotify" in
                                s.source_app_user_model_id.lower()
                            ),
                            None
                        )

                        state = "S"
                        title = "Open Spotify"
                        identity = None

                        if session:

                            info = await asyncio.wait_for(
                                session.try_get_media_properties_async(),
                                2
                            )

                            playback = session.get_playback_info()

                            if int(playback.playback_status) == 4:
                                state = "P"
                            else:
                                state = "A"

                            if info.title:
                                identity = (
                                    info.title,
                                    info.artist
                                )

                            title = clean(info.title) or "Spotify"

                            artist = clean(info.artist)

                            if artist:
                                title += " - " + artist

                        changed = int(
                            bool(
                                previous_song
                                and identity
                                and previous_song != identity
                            )
                        )

                        if identity or not session:
                            previous_song = identity

                        if last_display != (state, title):

                            print("--------------------------")
                            print("Track:", title)

                            if state == "P":
                                print("Animation: Dancing")

                            elif state == "A":
                                print("Animation: Sitting")

                            else:
                                print("Animation: Sleeping")

                            if changed:
                                print("Animation: High Five")

                            last_display = (state, title)

                        if identity != loaded_song:
                            duration = 0
                            lead = RADHIMAA_LEAD if identity and "radhimaa" in identity[0].lower() else 0
                        next_frame = 0

                        if identity != loaded_song:

                            loaded_song = identity

                            lyric_times = []
                            lyric_lines = []

                            if identity:
                                lyric_times, lyric_lines = load_lyrics(
                                    identity[0]
                                )

                    tick = time.monotonic()
                    if tick >= next_frame:
                        refresh = next_frame == 0
                        next_frame = tick + 0.045
                        raw = None
                        if session:
                            try:
                                tl = session.get_timeline_properties()
                                raw = max(0.0, tl.position.total_seconds())
                                duration = max(0, int(tl.end_time.total_seconds()))
                            except Exception:
                                pass
                        position = clock.read(identity, raw, state == "P", tick)
                        lyric = current_lyric(position + lead, lyric_times, lyric_lines) if lyric_times else ""
                        display_text = clean(lyric) or title
                        packet = f"{state}{changed}|{display_text[:150]}\n"
                        if refresh or packet != last_packet:
                            esp.write(packet.encode("ascii"))
                            last_packet = packet
                            changed = 0
                        if refresh:
                            esp.write(f"T|{int(position)}|{duration}\n".encode("ascii"))
                    # Receive physical button commands

                    if esp.in_waiting:

                        cmd = esp.readline().strip()

                        if cmd == b"UP":
                            keyboard.tap(Key.media_volume_up)
                            print("Volume Up")

                        elif cmd == b"DOWN":
                            keyboard.tap(Key.media_volume_down)
                            print("Volume Down")

                        elif session and cmd in (
                            b"PLAY", b"NEXT", b"PREV"
                        ):

                            methods = {
                                b"PLAY": "try_toggle_play_pause_async",
                                b"NEXT": "try_skip_next_async",
                                b"PREV": "try_skip_previous_async"
                            }

                            method = getattr(
                                session, methods[cmd]
                            )

                            success = await asyncio.wait_for(
                                method(), 2
                            )

                            if success:
                                print("Command:", cmd.decode())
                            else:
                                print("Spotify declined command")

                            deadline = 0

                    audio_now = time.monotonic()

                    if audio_now - last_audio_send >= 0.06:

                        last_audio_send = audio_now

                        if audio_now - last_audio < 0.5:
                            volume_send = audio_level
                            bass_send = bass_level
                        else:
                            volume_send = 0
                            bass_send = 0

                        levels = bands if audio_now-last_audio < .5 else "00000000"
                        audio_packet = (
                            f"B|{volume_send}|"
                            f"{bass_send}|{beat_id}\nF{levels}\n"
                        )

                        esp.write(
                            audio_packet.encode("ascii")
                        )

                    await asyncio.sleep(0.012)

                

                except serial.SerialException:
                    raise

                except Exception as error:
                    print("Spotify Error:", error)

                    esp.write(
                        b"N0|Retrying Spotify\n"
                    )

                    await asyncio.sleep(1)
        finally:
            if esp.is_open:
                esp.write(b"X\n")
                esp.flush()


try:
    asyncio.run(main())

except KeyboardInterrupt:
    print("V-BEAT stopped.")

except serial.SerialException as error:
    print("ESP32 connection failed:", error)
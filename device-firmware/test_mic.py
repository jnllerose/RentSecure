#!/usr/bin/env python3
"""
test_mic.py — INMP441 I2S microphone test
=========================================

What this proves:
  * The mic is wired to the correct I2S pins and produces a real audio signal.

What you learn:
  * I2S uses three data pins: SCK/BCLK (bit clock), WS/LRCLK (word select),
    and SD/DOUT (the mic's data output). A fourth L/R pin selects the channel.
  * The INMP441 outputs 24-bit data in a 32-bit slot; ALSA hands us 16-bit.
  * Peak / RMS: how loud your speech registers. On this mic with default gain,
    speech from 2 m often reads very low (RMS < 300). The real Voice-SOS module
    will apply software gain — this test simulates that with --gain.

Run:
  python3 test_mic.py
  python3 test_mic.py --duration 8 --gain 4.0 --device 1
"""

import argparse
import sys
import wave

import numpy as np

from config import MIC


def main():
    try:
        import sounddevice as sd
    except ImportError:
        sys.exit("sounddevice not installed. Run: pip install sounddevice")

    ap = argparse.ArgumentParser(description="INMP441 I2S microphone test")
    ap.add_argument("--duration", type=int, default=MIC["duration_sec"])
    ap.add_argument("--rate", type=int, default=MIC["sample_rate"])
    ap.add_argument("--gain", type=float, default=MIC["gain"])
    ap.add_argument("--device", type=int, default=None)
    ap.add_argument("--out", default="mic_test.wav")
    args = ap.parse_args()

    # 1) list input devices
    print("Audio input devices:")
    input_indices = []
    for i, dev in enumerate(sd.query_devices()):
        if dev["max_input_channels"] > 0:
            input_indices.append(i)
            print("  [%d] %s (in=%d, sr=%d)" % (
                i, dev["name"], dev["max_input_channels"], int(dev["default_samplerate"])))

    # 2) pick device: explicit --device wins, else match I2S name hints
    dev = args.device
    if dev is None:
        for i in input_indices:
            name = sd.query_devices(i)["name"].lower()
            if any(h.lower() in name for h in MIC["device_hints"] if h):
                dev = i
                break
    print("\nUsing device index: %s" % (dev if dev is not None else "default"))

    # 3) record (fall back to device's native rate/channels if 16k/mono isn't accepted)
    rec_rate = args.rate
    rec_ch = MIC["channels"]
    print("Recording %ds @ %d Hz... speak 'help me' / clap / talk." % (args.duration, rec_rate))
    try:
        data = sd.rec(int(args.duration * rec_rate), samplerate=rec_rate,
                      channels=rec_ch, dtype="int16", device=dev)
        sd.wait()
        samples = data.reshape(-1)
    except Exception as e:
        info = sd.query_devices(dev) if dev is not None else sd.query_devices(kind="input")
        rec_rate = int(info["default_samplerate"])
        rec_ch = max(1, min(int(info["max_input_channels"]), 2))
        print("  (%d Hz/%dch rejected: %s — retrying at native %d Hz/%dch)"
              % (args.rate, MIC["channels"], e, rec_rate, rec_ch))
        data = sd.rec(int(args.duration * rec_rate), samplerate=rec_rate,
                      channels=rec_ch, dtype="int16", device=dev)
        sd.wait()
        # Take left channel (INMP441 L/R tied to GND = left)
        samples = data[:, 0] if data.ndim > 1 else data.reshape(-1)

    # 4) DC removal + software gain (mirrors the real Voice-SOS front-end)
    f = samples.astype(np.float32)
    f -= np.mean(f)
    f *= args.gain
    f = np.clip(f, -32768.0, 32767.0)
    processed = f.astype(np.int16)
    peak = int(np.max(np.abs(f)))
    rms = int(np.sqrt(np.mean(f * f)))

    # 5) save
    with wave.open(args.out, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)               # 16-bit
        w.setframerate(rec_rate)
        w.writeframes(processed.tobytes())

    print("\nSaved %s" % args.out)
    print("Peak = %d / 32768   RMS = %d   (gain %.1fx)" % (peak, rms, args.gain))
    print("\nInterpretation:")
    print("  * Peak~0 / RMS~0  -> no audio. Check the SD wire is on pin 38 (GPIO 20),")
    print("    NOT pin 28 (GPIO 1). See README.")
    print("  * RMS 1500-6000 @2m -> ideal level for Vosk.")
    print("  * RMS 1-300 @2m    -> mic works but weak; raise --gain or move closer.")
    print("  * Play back with: aplay %s" % args.out)


if __name__ == "__main__":
    main()

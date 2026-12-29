#!/usr/bin/env python3
"""
voice_trigger.py — detect the wake word "help" from the INMP441 mic
===================================================================

Default engine is Whisper (tuned for Raspberry Pi 4B 2 GB hardware limits):
  * Uses tiny.en, int8 quantization, cpu_threads=2 (leaves 2 cores free).
  * Automatically falls back to the mic's native rate/channels (e.g. 48 kHz/2ch
    for googlevoicehat-soundcard) and resamples to 16 kHz mono for Whisper.
  * Applies an RMS energy gate so silent chunks don't waste CPU.
  * Optional --trigger-buzzer sounds the active-low buzzer (config.BUZZER).

Supports:
  * faster-whisper (preferred)
  * pywhispercpp   (whisper.cpp fallback if faster-whisper wheel isn't available)
  * vosk           (optional streaming alternative)

Run:
    python3 voice_trigger.py                          # Whisper tiny.en
    python3 voice_trigger.py --trigger-buzzer         # buzz on 'help'
    python3 voice_trigger.py --timeout 30
    python3 voice_trigger.py --engine vosk
"""

import argparse
import json
import queue
import threading
import time

try:
    import numpy as np
except ImportError:
    np = None

from config import BUZZER, MIC, VOICE


def _pick_input_device(explicit=None):
    """Return explicit device index, or first input matching MIC['device_hints']."""
    if explicit is not None:
        return explicit
    import sounddevice as sd
    for i, dev in enumerate(sd.query_devices()):
        if dev["max_input_channels"] > 0:
            name = dev["name"].lower()
            if any(h.lower() in name for h in MIC["device_hints"] if h):
                return i
    return None


def resample_to_16k(samples, src_rate, dst_rate=16000):
    """Fast linear resampling of a 1-D float32 array to dst_rate."""
    if src_rate == dst_rate or len(samples) == 0:
        return samples
    # Exact 3x integer decimation for 48 kHz -> 16 kHz (fast + anti-alias mean)
    if src_rate % dst_rate == 0:
        factor = src_rate // dst_rate
        n = (len(samples) // factor) * factor
        return samples[:n].reshape(-1, factor).mean(axis=1).astype(np.float32)
    n_out = int(round(len(samples) * dst_rate / float(src_rate)))
    x_old = np.linspace(0.0, 1.0, len(samples), endpoint=False)
    x_new = np.linspace(0.0, 1.0, n_out, endpoint=False)
    return np.interp(x_new, x_old, samples).astype(np.float32)


def make_buzzer_trigger(duration_sec=None):
    """Return a callable that sounds the configured buzzer (active-low safe)."""
    from gpiozero import DigitalOutputDevice
    dur = VOICE.get("buzzer_alert_sec", 1.5) if duration_sec is None else duration_sec
    dev = DigitalOutputDevice(
        BUZZER["gpio"],
        active_high=BUZZER.get("active_high", False),
        initial_value=False,
    )

    def _buzz(_phrase):
        print("  -> triggering buzzer (active_high=%s) for %.1fs"
              % (BUZZER.get("active_high", False), dur))
        dev.on()   # with active_high=False, sets GPIO LOW (sounds)
        time.sleep(dur)
        dev.off()  # sets GPIO HIGH (silences)

    return _buzz, dev


class VoskTrigger:
    """Streaming full-vocabulary wake-phrase detector with RMS & confidence gates."""

    def __init__(self, model_path, phrases, sample_rate=16000, cooldown=5.0,
                 device=None, gain=None, min_conf=None, rms_gate=None):
        import collections
        from vosk import Model, KaldiRecognizer, SetLogLevel

        SetLogLevel(-1)
        self.model = Model(model_path)
        self.phrases = sorted(
            set(p.strip().lower() for p in phrases if p.strip()),
            key=len,
            reverse=True,
        )
        # Use full English vocabulary (NOT narrow 5-phrase grammar) so background
        # movie dialogue decodes as actual words instead of being forced onto SOS phrases.
        self.rec = KaldiRecognizer(self.model, sample_rate)
        self.rec.SetWords(True)
        self.sample_rate = sample_rate
        self.cooldown = cooldown
        self.device = device
        self.gain = MIC["gain"] if gain is None else gain
        self.min_conf = float(VOICE.get("vosk_min_conf", 0.78) if min_conf is None else min_conf)
        self.rms_gate = float(VOICE.get("vosk_rms_gate", 1400) if rms_gate is None else rms_gate)
        self._q = queue.Queue(maxsize=32)
        self._recent_rms = collections.deque(maxlen=8)  # ~2 s peak loudness window
        self._last = 0.0
        self._paused = threading.Event()

    def pause(self):
        """Temporarily pause recognition so camera/YOLO has full Pi CPU."""
        self._paused.set()

    def resume(self):
        self._paused.clear()

    def _callback(self, indata, frames, t, status):
        if status:
            return
        arr = indata[:, 0].astype(np.float32) if indata.ndim > 1 else indata.reshape(-1).astype(np.float32)
        arr -= arr.mean()
        arr = np.clip(arr * self.gain, -32768.0, 32767.0)
        rms = float(np.sqrt(np.mean(arr * arr))) if arr.size else 0.0
        self._recent_rms.append(rms)
        if getattr(self, "_src_rate", self.sample_rate) != self.sample_rate:
            arr = resample_to_16k(arr, self._src_rate, self.sample_rate)
        try:
            self._q.put_nowait(arr.astype(np.int16).tobytes())
        except queue.Full:
            pass

    @staticmethod
    def match_result(result_obj: dict, phrases: list[str], min_conf: float = 0.78):
        """Match a phrase in a finalized Vosk Result() dict with per-word confidence check.

        Returns (matched_phrase, avg_conf) or (None, 0.0).
        """
        words_info = result_obj.get("result") or []
        if words_info:
            tokens = [str(w.get("word", "")).strip().lower() for w in words_info]
            confs = [float(w.get("conf", 0.0)) for w in words_info]
            for phrase in phrases:
                p_words = phrase.split()
                plen = len(p_words)
                if plen == 0 or plen > len(tokens):
                    continue
                for i in range(len(tokens) - plen + 1):
                    if tokens[i:i + plen] == p_words:
                        span_confs = confs[i:i + plen]
                        if min(span_confs) >= min_conf:
                            return phrase, sum(span_confs) / float(plen)
            return None, 0.0

        # Fallback if model doesn't emit word-level timing
        text = " %s " % str(result_obj.get("text", "")).strip().lower()
        for phrase in phrases:
            if f" {phrase} " in text:
                return phrase, 1.0
        return None, 0.0

    def run(self, timeout=None, on_trigger=None):
        import sounddevice as sd
        dev = _pick_input_device(self.device)
        try:
            self._src_rate = self.sample_rate
            stream = sd.RawInputStream(
                samplerate=self.sample_rate, blocksize=4000,
                channels=1, dtype="int16", device=dev, callback=self._callback
            )
        except Exception:
            info = sd.query_devices(dev) if dev is not None else sd.query_devices(kind="input")
            self._src_rate = int(info["default_samplerate"])
            ch = max(1, min(int(info["max_input_channels"]), 2))
            stream = sd.InputStream(
                samplerate=self._src_rate, blocksize=int(self._src_rate / 4),
                channels=ch, dtype="int16", device=dev, callback=self._callback
            )
        with stream:
            print(
                "Listening (full-vocab Vosk, rms>=%.0f, conf>=%.2f) for: %s"
                % (self.rms_gate, self.min_conf, ", ".join(self.phrases))
            )
            start = time.monotonic()
            while timeout is None or (time.monotonic() - start) < timeout:
                if self._paused.is_set():
                    time.sleep(0.15)
                    continue
                try:
                    pcm = self._q.get(timeout=0.5)
                except queue.Empty:
                    continue
                if not self.rec.AcceptWaveform(pcm):
                    continue
                res_obj = json.loads(self.rec.Result())
                hit, avg_conf = self.match_result(res_obj, self.phrases, self.min_conf)
                if not hit:
                    continue
                peak_rms = max(self._recent_rms) if self._recent_rms else 0.0
                if peak_rms < self.rms_gate:
                    print(
                        "  [vosk quiet-filtered '%s' rms=%.0f<%.0f conf=%.2f]"
                        % (hit, peak_rms, self.rms_gate, avg_conf)
                    )
                    self.rec.Reset()
                    continue
                now = time.monotonic()
                if now - self._last >= self.cooldown:
                    self._last = now
                    print(
                        "TRIGGER: '%s' (rms=%.0f, conf=%.2f)"
                        % (hit, peak_rms, avg_conf)
                    )
                    self.rec.Reset()
                    if on_trigger:
                        on_trigger(hit)
                else:
                    self.rec.Reset()


class WhisperTrigger:
    """Pi-tuned Whisper wake-word detector (faster-whisper or pywhispercpp)."""

    def __init__(self, model_size=None, sample_rate=16000, phrases=None,
                 cooldown=None, device=None, rms_gate=None, gain=None,
                 cpu_threads=2):
        self.model_size = model_size or VOICE.get("whisper_model", "tiny.en")
        self.sample_rate = sample_rate
        self.phrases = sorted(set(p.lower() for p in (phrases or VOICE["phrases"])), key=len, reverse=True)
        self.cooldown = VOICE.get("cooldown_sec", 5.0) if cooldown is None else cooldown
        self.device = device
        self.rms_gate = VOICE.get("whisper_rms_gate", 180) if rms_gate is None else rms_gate
        self.gain = MIC["gain"] if gain is None else gain
        self._last = 0.0
        self._paused = threading.Event()

        # Prefer faster-whisper (int8, 2 threads); fall back to pywhispercpp
        try:
            from faster_whisper import WhisperModel
            self.backend = "faster-whisper"
            self.model = WhisperModel(
                self.model_size,
                device="cpu",
                compute_type="int8",
                cpu_threads=cpu_threads,
            )
        except ImportError:
            from pywhispercpp.model import Model as WhisperCppModel
            self.backend = "pywhispercpp"
            self.model = WhisperCppModel(self.model_size, n_threads=cpu_threads)

    def pause(self):
        """Temporarily pause Whisper chunks so camera/YOLO has full Pi CPU."""
        self._paused.set()

    def resume(self):
        self._paused.clear()

    @staticmethod
    def _is_repetition_hallucination(cleaned: str) -> bool:
        """Detect Whisper decoder loops like 'help me help me help me'."""
        words = cleaned.split()
        if len(words) < 4:
            return False
        # 3+ identical consecutive single words (e.g. "help help help")
        run = 1
        for i in range(1, len(words)):
            if words[i] == words[i - 1]:
                run += 1
                if run >= 3:
                    return True
            else:
                run = 1
        # Repeating bigram loop (e.g. "help me help me help me")
        if len(words) >= 6:
            bigrams = [f"{words[i]} {words[i + 1]}" for i in range(len(words) - 1)]
            for bg in set(bigrams):
                if bigrams.count(bg) >= 3:
                    return True
        return False

    def transcribe(self, audio_16k_float32):
        """Transcribe 16 kHz mono float32 audio in [-1, 1]. Returns (hit_phrase, text)."""
        if self.backend == "faster-whisper":
            # Do NOT pass trigger keywords in initial_prompt: tiny.en hallucinates
            # repetition loops of prompt words on background room noise.
            segments, _ = self.model.transcribe(
                audio_16k_float32,
                language="en",
                beam_size=1,
                best_of=1,
                vad_filter=False,
                without_timestamps=True,
                condition_on_previous_text=False,
                no_speech_threshold=0.6,
                compression_ratio_threshold=2.2,
                log_prob_threshold=-0.8,
            )
            kept = []
            for s in segments:
                if getattr(s, "no_speech_prob", 0.0) > 0.6:
                    continue
                if getattr(s, "compression_ratio", 0.0) > 2.2:
                    continue
                if getattr(s, "avg_logprob", 0.0) < -1.0:
                    continue
                kept.append(s.text)
            text = " ".join(kept).strip().lower()
        else:
            segments = self.model.transcribe(audio_16k_float32, language="en")
            text = " ".join(s.text for s in segments).strip().lower()

        cleaned = " " + "".join(c if c.isalnum() or c.isspace() else " " for c in text) + " "
        cleaned = " ".join(cleaned.split())
        if self._is_repetition_hallucination(cleaned):
            return None, f"<hallucination-filtered: {cleaned[:40]}>"
        padded = " %s " % cleaned
        hit = next((p for p in self.phrases if (" %s " % p) in padded), None)
        return hit, text

    def _record_16k(self, duration):
        import sounddevice as sd
        dev = _pick_input_device(self.device)
        try:
            raw = sd.rec(int(duration * self.sample_rate), samplerate=self.sample_rate,
                         channels=1, dtype="int16", device=dev)
            sd.wait()
            samples = raw.reshape(-1).astype(np.float32)
            src_rate = self.sample_rate
        except Exception:
            info = sd.query_devices(dev) if dev is not None else sd.query_devices(kind="input")
            src_rate = int(info["default_samplerate"])
            ch = max(1, min(int(info["max_input_channels"]), 2))
            raw = sd.rec(int(duration * src_rate), samplerate=src_rate,
                         channels=ch, dtype="int16", device=dev)
            sd.wait()
            samples = raw[:, 0].astype(np.float32) if raw.ndim > 1 else raw.reshape(-1).astype(np.float32)

        samples -= np.mean(samples)
        samples = np.clip(samples * self.gain, -32768.0, 32767.0)
        rms = float(np.sqrt(np.mean(samples * samples)))
        audio_16k = resample_to_16k(samples, src_rate, self.sample_rate) / 32768.0
        return audio_16k.astype(np.float32), rms

    def run(self, timeout=None, chunk_sec=None, on_trigger=None):
        chunk = VOICE.get("whisper_chunk_sec", 3.0) if chunk_sec is None else chunk_sec
        print("Whisper (%s / %s): listening in %.1fs chunks for %s (Ctrl+C to stop)"
              % (self.backend, self.model_size, chunk, ", ".join(self.phrases)))
        start = time.monotonic()
        while timeout is None or (time.monotonic() - start) < timeout:
            if self._paused.is_set():
                time.sleep(0.15)
                continue
            audio, rms = self._record_16k(chunk)
            if self._paused.is_set():
                continue
            if rms < self.rms_gate:
                print("  [quiet rms=%.0f] skipped" % rms)
                continue
            # Reject single brief impulse noises (door slam / knock) with <8% active frames
            active_ratio = float(np.mean(np.abs(audio) > 0.03))
            if active_ratio < 0.08:
                print("  [impulse rms=%.0f ratio=%.2f] skipped" % (rms, active_ratio))
                continue
            t0 = time.monotonic()
            hit, text = self.transcribe(audio)
            dt = time.monotonic() - t0
            print("  [rms=%.0f, %.2fs] heard: '%s' -> %s"
                  % (rms, dt, text or "<silence>", "HIT (%s)" % hit if hit else "no"))
            if hit:
                now = time.monotonic()
                if now - self._last >= self.cooldown:
                    self._last = now
                    print("TRIGGER: '%s'" % hit)
                    if on_trigger:
                        on_trigger(hit)


def main():
    ap = argparse.ArgumentParser(description="Detect the wake word 'help'")
    ap.add_argument("--engine", choices=["whisper", "vosk"], default=VOICE["engine"])
    ap.add_argument("--timeout", type=float, default=None,
                    help="seconds to listen (default: until Ctrl+C)")
    ap.add_argument("--vosk-model", default=VOICE["vosk_model"])
    ap.add_argument("--whisper-model", default=VOICE["whisper_model"])
    ap.add_argument("--chunk-sec", type=float, default=VOICE.get("whisper_chunk_sec", 3.0))
    ap.add_argument("--phrases", default=",".join(VOICE["phrases"]),
                    help="comma-separated phrases")
    ap.add_argument("--device", type=int, default=None, help="sounddevice input index")
    ap.add_argument("--rms-gate", type=float, default=VOICE.get("whisper_rms_gate", 180))
    ap.add_argument("--trigger-buzzer", action="store_true",
                    help="sound the active-low buzzer when a wake phrase is detected")
    args = ap.parse_args()

    phrases = [p.strip().lower() for p in args.phrases.split(",") if p.strip()]
    on_trigger = None
    buz_dev = None
    if args.trigger_buzzer:
        on_trigger, buz_dev = make_buzzer_trigger()

    try:
        if args.engine == "vosk":
            trig = VoskTrigger(args.vosk_model, phrases,
                               sample_rate=VOICE["sample_rate"],
                               cooldown=VOICE["cooldown_sec"],
                               device=args.device)
            trig.run(timeout=args.timeout, on_trigger=on_trigger)
        else:
            trig = WhisperTrigger(model_size=args.whisper_model,
                                  sample_rate=VOICE["sample_rate"],
                                  phrases=phrases,
                                  cooldown=VOICE["cooldown_sec"],
                                  device=args.device,
                                  rms_gate=args.rms_gate)
            trig.run(timeout=args.timeout, chunk_sec=args.chunk_sec, on_trigger=on_trigger)
    finally:
        if buz_dev is not None:
            try:
                buz_dev.off()
                buz_dev.close()
            except Exception:
                pass


if __name__ == "__main__":
    main()

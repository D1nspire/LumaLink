import colorsys
import math
import queue
import threading
import time

import numpy as np
import soundcard as sc


NOTE_NAMES = ("До", "До♯", "Ре", "Ре♯", "Ми", "Фа", "Фа♯", "Соль", "Соль♯", "Ля", "Ля♯", "Си")


class MusicAnalyzer(threading.Thread):
    """Analyse Windows loopback audio and emit musical lighting frames."""

    def __init__(self, events, sensitivity=1.0, accent_strength=1.6,
                 minimum_brightness=25, maximum_brightness=100):
        super().__init__(daemon=True)
        self.events = events
        self.sensitivity = float(sensitivity)
        self.accent_strength = float(accent_strength)
        self.minimum_brightness = int(minimum_brightness)
        self.maximum_brightness = int(maximum_brightness)
        self.stop_requested = threading.Event()

    def stop(self):
        self.stop_requested.set()

    def _emit(self, event):
        try:
            while self.events.qsize() > 3:
                self.events.get_nowait()
        except queue.Empty:
            pass
        self.events.put(event)

    @staticmethod
    def _band_energy(power, frequencies, low, high):
        mask = (frequencies >= low) & (frequencies < high)
        if not np.any(mask):
            return 0.0
        return float(np.mean(power[mask]))

    def run(self):
        sample_rate = 48000
        block_size = 2048
        window = np.hanning(block_size).astype(np.float32)
        frequencies = np.fft.rfftfreq(block_size, 1.0 / sample_rate)
        valid_pitch = (frequencies >= 55) & (frequencies <= 5000)
        pitch_frequencies = frequencies[valid_pitch]
        midi = np.rint(69 + 12 * np.log2(pitch_frequencies / 440.0)).astype(int)
        pitch_classes = np.mod(midi, 12)
        previous = np.zeros(len(frequencies), dtype=np.float64)
        smooth_chroma = np.ones(12, dtype=np.float64) / 12.0
        flux_average = 0.05
        level_average = 0.01
        last_beat = 0.0
        last_hue = 0.0
        smooth_brightness = float(self.minimum_brightness)
        frame_index = 0
        silence_blocks = 0

        try:
            speaker = sc.default_speaker()
            if speaker is None:
                raise RuntimeError("Не найдено устройство воспроизведения Windows")
            microphone = sc.get_microphone(speaker.id, include_loopback=True)
            if microphone is None:
                raise RuntimeError("Не удалось открыть системный звук Windows")

            self._emit({"type": "status", "text": f"Слушаю: {speaker.name}"})
            with microphone.recorder(samplerate=sample_rate,
                                     blocksize=block_size) as recorder:
                while not self.stop_requested.is_set():
                    samples = recorder.record(numframes=block_size)
                    if samples.ndim == 2:
                        mono = np.mean(samples, axis=1)
                    else:
                        mono = samples
                    if len(mono) != block_size:
                        continue

                    mono = mono.astype(np.float32, copy=False)
                    mono -= float(np.mean(mono))
                    rms = float(np.sqrt(np.mean(mono * mono) + 1e-12))
                    level_average = 0.985 * level_average + 0.015 * max(rms, 1e-5)

                    if rms < 2e-5:
                        silence_blocks += 1
                        previous *= 0.5
                        if silence_blocks % 16 == 1:
                            self._emit({"type": "status", "text": "Тишина — ожидаю музыку"})
                        continue
                    silence_blocks = 0

                    spectrum = np.abs(np.fft.rfft(mono * window))
                    power = spectrum * spectrum
                    positive_flux = np.maximum(spectrum - previous, 0.0)
                    flux = float(np.mean(positive_flux) / (np.mean(previous) + 1e-7))
                    previous = spectrum
                    flux_average = 0.96 * flux_average + 0.04 * max(flux, 1e-4)

                    bass = self._band_energy(power, frequencies, 35, 180)
                    low_mid = self._band_energy(power, frequencies, 180, 500)
                    mid = self._band_energy(power, frequencies, 500, 2200)
                    high = self._band_energy(power, frequencies, 2200, 10000)
                    total_bands = bass + low_mid + mid + high + 1e-12
                    bass_ratio = bass / total_bands
                    mid_ratio = (low_mid + mid) / total_bands
                    high_ratio = high / total_bands

                    pitch_power = np.power(spectrum[valid_pitch], 1.35)
                    chroma = np.bincount(pitch_classes, weights=pitch_power,
                                         minlength=12).astype(np.float64)
                    chroma_sum = float(np.sum(chroma))
                    if chroma_sum > 0:
                        chroma /= chroma_sum
                    smooth_chroma = 0.68 * smooth_chroma + 0.32 * chroma
                    note = int(np.argmax(smooth_chroma))
                    confidence = float(smooth_chroma[note])

                    now = time.monotonic()
                    onset_ratio = flux / max(flux_average, 1e-5)
                    # Dense orchestral music contains many simultaneous attacks.
                    # A longer refractory interval prevents those attacks from
                    # becoming an unpleasant strobe while retaining the pulse.
                    is_beat = (onset_ratio > (1.75 / max(0.75, self.sensitivity))
                               and now - last_beat > 0.24)
                    beat_strength = max(0.0, min(0.68, (onset_ratio - 1.15) / 2.8))
                    if is_beat:
                        last_beat = now
                    else:
                        beat_strength = 0.0

                    relative_level = max(0.0, min(1.0, rms / max(level_average * 2.6, 1e-5)))
                    musical_activity = max(0.0, min(1.0, confidence * 4.0))
                    dynamic = (0.30 * beat_strength * self.accent_strength + 0.25 * bass_ratio
                               + 0.21 * musical_activity + 0.09 * relative_level
                               + 0.05 * mid_ratio)
                    dynamic = max(0.0, min(1.0, dynamic * self.sensitivity))
                    target_brightness = self.minimum_brightness + \
                        (self.maximum_brightness - self.minimum_brightness) * dynamic
                    if is_beat:
                        target_brightness += ((self.maximum_brightness - self.minimum_brightness)
                                              * 0.22 * beat_strength * self.accent_strength)
                    # Slow attack and even slower release remove frame-to-frame
                    # flashes without flattening musical crescendos.
                    if is_beat:
                        smoothing = min(0.58, 0.24 + 0.18 * self.accent_strength)
                    else:
                        smoothing = 0.16 if target_brightness > smooth_brightness else 0.075
                    smooth_brightness += (target_brightness - smooth_brightness) * smoothing
                    brightness = round(smooth_brightness)

                    # Pitch class controls hue. Spectral balance gently shifts the
                    # result so bass, melody and cymbals do not look identical.
                    target_hue = (note / 12.0 + 0.035 * high_ratio - 0.025 * bass_ratio) % 1.0
                    if is_beat:
                        target_hue = (target_hue + 0.12 * self.accent_strength) % 1.0
                    delta = ((target_hue - last_hue + 0.5) % 1.0) - 0.5
                    hue_speed = min(0.50, 0.13 + (0.16 * self.accent_strength if is_beat else 0.0))
                    last_hue = (last_hue + delta * hue_speed) % 1.0
                    saturation = max(0.72, min(1.0, 0.82 + confidence + 0.10 * bass_ratio))
                    red, green, blue = colorsys.hsv_to_rgb(last_hue, saturation, 1.0)

                    if bass_ratio >= max(mid_ratio, high_ratio):
                        instrument = "бас / бочка"
                    elif high_ratio > 0.34:
                        instrument = "тарелки / высокие"
                    else:
                        instrument = "вокал / мелодия"

                    frame_index += 1
                    # Never discard a confirmed accent. Ordinary frames are
                    # throttled, but every strong beat reaches the LED queue.
                    if frame_index % 2 and not is_beat:
                        continue
                    self._emit({
                        "type": "frame",
                        "rgb": (round(red * 255), round(green * 255), round(blue * 255)),
                        "brightness": max(1, min(100, brightness)),
                        "note": NOTE_NAMES[note],
                        "instrument": instrument,
                        "beat": bool(is_beat),
                    })
        except Exception as error:
            self._emit({"type": "error", "text": str(error) or type(error).__name__})

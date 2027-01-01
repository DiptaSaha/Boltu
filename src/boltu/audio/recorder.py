"""Privacy-first in-memory microphone recorder with live waveform levels."""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable
from typing import TYPE_CHECKING

import numpy as np

if TYPE_CHECKING:
    import sounddevice as sd

_LOGGER = logging.getLogger(__name__)

SAMPLE_RATE = 16_000
CHANNELS = 1
BLOCK_SIZE = 512
WAVEFORM_BARS = 16


def compute_waveform_bars(chunk: np.ndarray, num_bars: int = WAVEFORM_BARS) -> list[float]:
    """Compute normalized [0.0..1.0] bar heights from an audio chunk for UI visualization."""
    if chunk.size == 0:
        return [0.0] * num_bars
    flat = np.abs(chunk.reshape(-1))
    # Split chunk evenly across bars to create dynamic multi-bar animation.
    slices = np.array_split(flat, num_bars)
    bars: list[float] = []
    for seg in slices:
        if seg.size == 0:
            bars.append(0.0)
            continue
        rms = float(np.sqrt(np.mean(seg * seg)))
        # Boost quiet mic speech smoothly into [0, 1] range.
        scaled = min(1.0, max(0.0, rms * 14.0))
        bars.append(round(scaled, 3))
    return bars


def trim_silence(
    audio: np.ndarray,
    threshold: float = 0.008,
    pad_samples: int = 2_400,
) -> np.ndarray:
    """Trim leading and trailing silence from a 1D float32 audio array."""
    if audio.size == 0:
        return audio
    mask = np.abs(audio) > threshold
    if not np.any(mask):
        return np.array([], dtype=np.float32)
    indices = np.flatnonzero(mask)
    start = max(0, int(indices[0]) - pad_samples)
    end = min(audio.size, int(indices[-1]) + pad_samples + 1)
    trimmed = audio[start:end].astype(np.float32, copy=False)
    peak = float(np.max(np.abs(trimmed)))
    if 0.0 < peak < 0.25:
        # Gently normalize quiet microphone captures without clipping.
        gain = min(4.0, 0.7 / peak)
        trimmed = np.clip(trimmed * gain, -1.0, 1.0).astype(np.float32, copy=False)
    return trimmed


class AudioRecorder:
    """Captures microphone audio strictly in RAM with live level callbacks."""

    def __init__(
        self,
        sample_rate: int = SAMPLE_RATE,
        max_seconds: int = 90,
        on_level: Callable[[list[float]], None] | None = None,
        on_auto_stop: Callable[[], None] | None = None,
    ) -> None:
        self.sample_rate = sample_rate
        self.max_seconds = max_seconds
        self.on_level = on_level
        self.on_auto_stop = on_auto_stop

        self._lock = threading.Lock()
        self._chunks: list[np.ndarray] = []
        self._total_samples = 0
        self._max_samples = sample_rate * max_seconds
        self._stream: sd.InputStream | None = None
        self._recording = False

    @property
    def is_recording(self) -> bool:
        with self._lock:
            return self._recording

    def set_max_seconds(self, max_seconds: int) -> None:
        with self._lock:
            self.max_seconds = max_seconds
            self._max_samples = self.sample_rate * max_seconds

    def _audio_callback(
        self,
        indata: np.ndarray,
        frames: int,
        _time_info: object,
        status: sd.CallbackFlags,
    ) -> None:
        del status
        if frames <= 0:
            return
        mono = indata[:, 0].copy()
        hit_limit = False
        with self._lock:
            if not self._recording:
                return
            remaining = self._max_samples - self._total_samples
            if remaining <= 0:
                hit_limit = True
            else:
                if mono.size > remaining:
                    mono = mono[:remaining]
                    hit_limit = True
                self._chunks.append(mono)
                self._total_samples += mono.size

        if self.on_level is not None:
            self.on_level(compute_waveform_bars(mono))

        if hit_limit and self.on_auto_stop is not None:
            self.on_auto_stop()

    def start(self) -> None:
        """Start capturing audio from the default input microphone."""
        with self._lock:
            if self._recording:
                return
            self._chunks.clear()
            self._total_samples = 0
            self._recording = True

        import sounddevice as sd

        stream = sd.InputStream(
            samplerate=self.sample_rate,
            channels=CHANNELS,
            dtype="float32",
            blocksize=BLOCK_SIZE,
            callback=self._audio_callback,
        )
        stream.start()
        with self._lock:
            self._stream = stream

    def stop(self) -> np.ndarray:
        """Stop capturing and return the trimmed 1D float32 audio buffer from RAM."""
        with self._lock:
            self._recording = False
            stream = self._stream
            self._stream = None
            chunks = list(self._chunks)
            self._chunks.clear()
            self._total_samples = 0

        if stream is not None:
            try:
                stream.stop()
                stream.close()
            except Exception as exc:
                _LOGGER.debug("Ignoring audio stream teardown error: %s", exc)

        if not chunks:
            return np.array([], dtype=np.float32)
        combined = np.concatenate(chunks).astype(np.float32, copy=False)
        return trim_silence(combined)

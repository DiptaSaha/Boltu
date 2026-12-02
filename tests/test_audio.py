"""In-memory audio DSP and waveform calculation tests."""

from __future__ import annotations

import numpy as np

from boltu.audio.recorder import WAVEFORM_BARS, compute_waveform_bars, trim_silence


def test_compute_waveform_bars_shape_and_bounds() -> None:
    empty = compute_waveform_bars(np.array([], dtype=np.float32))
    assert len(empty) == WAVEFORM_BARS
    assert all(v == 0.0 for v in empty)

    tone = np.sin(np.linspace(0, 10 * np.pi, 512)).astype(np.float32) * 0.5
    bars = compute_waveform_bars(tone)
    assert len(bars) == WAVEFORM_BARS
    assert all(0.0 <= v <= 1.0 for v in bars)
    assert max(bars) > 0.5


def test_trim_silence_handles_silence_and_speech() -> None:
    pure_silence = np.zeros(4000, dtype=np.float32)
    assert trim_silence(pure_silence).size == 0

    speech = np.concatenate(
        [
            np.zeros(6000, dtype=np.float32),
            np.full(1600, 0.1, dtype=np.float32),
            np.zeros(6000, dtype=np.float32),
        ]
    )
    trimmed = trim_silence(speech, threshold=0.01, pad_samples=400)
    assert 1600 <= trimmed.size <= 2500
    assert float(np.max(np.abs(trimmed))) <= 1.0

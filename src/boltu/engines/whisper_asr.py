"""Offline Faster-Whisper ASR engine with CPU (int8) & NVIDIA CUDA (float16) support."""

from __future__ import annotations

import threading
import time
from pathlib import Path
from typing import Literal

import numpy as np
from faster_whisper import WhisperModel

from boltu.core.device import HardwareProfile
from boltu.core.security import ALLOWED_WHISPER_MODELS, apply_offline_env, validate_model_id
from boltu.engines.base import ASRResult


def whisper_cache_dir(models_dir: Path) -> Path:
    """Return local directory for Whisper model storage."""
    return models_dir / "whisper"


def is_whisper_model_cached(model_name: str, models_dir: Path) -> bool:
    """Check whether a Whisper model appears cached locally."""
    validated = validate_model_id(model_name, ALLOWED_WHISPER_MODELS)
    cache_root = whisper_cache_dir(models_dir)
    if not cache_root.exists():
        return False
    expected_token = f"faster-whisper-{validated}"
    for entry in cache_root.iterdir():
        if entry.is_dir() and expected_token in entry.name:
            # Verify model weights exist inside snapshot directory.
            if any(entry.rglob("model.bin")):
                return True
    return False


class FasterWhisperASR:
    """Thread-safe Faster-Whisper wrapper processing in-memory float32 audio."""

    def __init__(
        self,
        model_name: str,
        hardware: HardwareProfile,
        models_dir: Path,
        offline_only: bool = False,
    ) -> None:
        self.model_name = validate_model_id(model_name, ALLOWED_WHISPER_MODELS)
        self.hardware = hardware
        self.models_dir = models_dir
        self.offline_only = offline_only
        self._lock = threading.Lock()
        self._model: WhisperModel | None = None

    def is_loaded(self) -> bool:
        with self._lock:
            return self._model is not None

    def load(self) -> None:
        """Load the Whisper model onto the resolved hardware backend."""
        with self._lock:
            if self._model is not None:
                return
            apply_offline_env(self.offline_only)
            cache_dir = whisper_cache_dir(self.models_dir)
            cache_dir.mkdir(parents=True, exist_ok=True)
            self._model = WhisperModel(
                self.model_name,
                device=self.hardware.device,
                compute_type=self.hardware.compute_type,
                cpu_threads=self.hardware.cpu_threads,
                download_root=str(cache_dir),
                local_files_only=self.offline_only,
            )

    def unload(self) -> None:
        with self._lock:
            self._model = None

    def transcribe(
        self,
        audio: np.ndarray,
        language: str,
        task: Literal["transcribe", "translate"] = "transcribe",
    ) -> ASRResult:
        """Transcribe or directly translate in-memory 16kHz float32 audio."""
        if audio.size == 0:
            return ASRResult(text="", language=language, duration_sec=0.0)

        self.load()
        started = time.perf_counter()
        with self._lock:
            model = self._model
            if model is None:
                raise RuntimeError("Whisper model failed to initialize.")
            segments, info = model.transcribe(
                audio,
                language=language,
                task=task,
                beam_size=5,
                vad_filter=True,
                vad_parameters={"min_silence_duration_ms": 350},
                condition_on_previous_text=True,
            )
            text_parts = [seg.text.strip() for seg in segments if seg.text.strip()]

        elapsed = time.perf_counter() - started
        duration = getattr(info, "duration", 0.0) or elapsed
        return ASRResult(
            text=" ".join(text_parts).strip(),
            language=getattr(info, "language", language) or language,
            duration_sec=float(duration),
        )

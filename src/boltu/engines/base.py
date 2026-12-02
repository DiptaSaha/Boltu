"""Abstract protocols and shared data models for ASR and translation engines."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal, Protocol

import numpy as np

from boltu.core.config import DirectionMode, ToneMode


@dataclass(frozen=True)
class ASRResult:
    """Output returned by a speech-to-text engine."""

    text: str
    language: str
    duration_sec: float


@dataclass(frozen=True)
class TranslationResult:
    """Final output returned by the Boltu translation pipeline."""

    source_text: str
    translated_text: str
    direction: DirectionMode
    tone_used: ToneMode
    elapsed_ms: int
    backend_label: str


class ASREngine(Protocol):
    """Interface implemented by local or future cloud speech-to-text engines."""

    def is_loaded(self) -> bool: ...

    def transcribe(
        self,
        audio: np.ndarray,
        language: str,
        task: Literal["transcribe", "translate"] = "transcribe",
    ) -> ASRResult: ...


class TranslatorEngine(Protocol):
    """Interface implemented by local or future cloud text translation engines."""

    def is_loaded(self) -> bool: ...

    def translate(self, text: str, src_lang: str, tgt_lang: str) -> str: ...

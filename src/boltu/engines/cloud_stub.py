"""Extensible interface stub for optional future cloud AI providers (e.g., Groq/Gemini).

Kept strictly disabled in offline-first builds; secrets must use OS keyring/env,
never plaintext config files.
"""

from __future__ import annotations

from abc import ABC, abstractmethod

import numpy as np

from boltu.core.config import DirectionMode, ToneMode


class BaseCloudProvider(ABC):
    """Contract for optional plug-in cloud translation providers."""

    provider_name: str = "unconfigured"

    @abstractmethod
    def is_configured(self) -> bool:
        """Return True if user credentials are present in OS keyring or env."""

    @abstractmethod
    def translate_audio(
        self,
        audio: np.ndarray,
        direction: DirectionMode,
        tone: ToneMode,
    ) -> tuple[str, str]:
        """Return (source_transcript, translated_text) using an external provider."""

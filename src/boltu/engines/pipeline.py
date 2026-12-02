"""Unified bi-directional translation pipeline and context-aware tone formatter."""

from __future__ import annotations

import re
import time

import numpy as np

from boltu.core.config import BnToEnStrategy, DirectionMode, ToneMode
from boltu.core.security import sanitize_injected_text
from boltu.engines.base import ASREngine, TranslationResult, TranslatorEngine

_MULTI_SPACE_RE = re.compile(r"[ \t]{2,}")
_FILLER_PREFIX_RE = re.compile(r"^(?:um+|uh+|ah+|so+|basically|actually)[,\s]+", re.IGNORECASE)


def format_for_tone(text: str, direction: DirectionMode, tone: ToneMode) -> str:
    """Apply lightweight, deterministic formatting suited for the target app tone."""
    cleaned = _MULTI_SPACE_RE.sub(" ", text).strip()
    if not cleaned:
        return ""

    if direction == "bn_to_en":
        if tone in ("slack", "email"):
            cleaned = _FILLER_PREFIX_RE.sub("", cleaned).strip()
        if cleaned and cleaned[0].islower():
            cleaned = cleaned[0].upper() + cleaned[1:]
        if cleaned and cleaned[-1] not in ".!?":
            cleaned += "."
    else:
        # Ensure Bangla text ends cleanly without adding ASCII period over dari.
        if cleaned and cleaned[-1] not in "।!?.,":
            cleaned += "।"

    return cleaned


class BoltuPipeline:
    """Single shared orchestrator for both BN -> EN and EN -> BN voice translation."""

    def __init__(
        self,
        asr: ASREngine,
        translator: TranslatorEngine,
        backend_label: str,
        bn_to_en_strategy: BnToEnStrategy = "whisper_direct",
    ) -> None:
        self.asr = asr
        self.translator = translator
        self.backend_label = backend_label
        self.bn_to_en_strategy = bn_to_en_strategy

    def process_audio(
        self,
        audio: np.ndarray,
        direction: DirectionMode,
        tone: ToneMode = "general",
    ) -> TranslationResult:
        """Execute speech-to-text and translation for either BN->EN or EN->BN."""
        started = time.perf_counter()

        if audio.size == 0:
            return TranslationResult(
                source_text="",
                translated_text="",
                direction=direction,
                tone_used=tone,
                elapsed_ms=0,
                backend_label=self.backend_label,
            )

        if direction == "bn_to_en":
            source_text, raw_output = self._run_bn_to_en(audio)
        elif direction == "en_to_bn":
            source_text, raw_output = self._run_en_to_bn(audio)
        else:
            raise ValueError(f"Unsupported translation direction: {direction}")

        safe_source = sanitize_injected_text(source_text)
        pre_sanitized = sanitize_injected_text(raw_output)
        safe_output = sanitize_injected_text(
            format_for_tone(pre_sanitized, direction=direction, tone=tone)
        )
        elapsed_ms = int((time.perf_counter() - started) * 1000)

        return TranslationResult(
            source_text=safe_source,
            translated_text=safe_output,
            direction=direction,
            tone_used=tone,
            elapsed_ms=elapsed_ms,
            backend_label=self.backend_label,
        )

    def _run_bn_to_en(self, audio: np.ndarray) -> tuple[str, str]:
        if self.bn_to_en_strategy == "whisper_plus_nllb":
            asr_out = self.asr.transcribe(audio, language="bn", task="transcribe")
            if not asr_out.text:
                return "", ""
            translated = self.translator.translate(asr_out.text, src_lang="bn", tgt_lang="en")
            return asr_out.text, translated

        asr_out = self.asr.transcribe(audio, language="bn", task="translate")
        return asr_out.text, asr_out.text

    def _run_en_to_bn(self, audio: np.ndarray) -> tuple[str, str]:
        asr_out = self.asr.transcribe(audio, language="en", task="transcribe")
        if not asr_out.text:
            return "", ""
        translated = self.translator.translate(asr_out.text, src_lang="en", tgt_lang="bn")
        return asr_out.text, translated

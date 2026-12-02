"""Unified 4-mode translation/dictation pipeline and context-aware tone formatter."""

from __future__ import annotations

import re
import time

import numpy as np

from boltu.core.config import BnToEnStrategy, DirectionMode, ToneMode
from boltu.core.security import sanitize_injected_text
from boltu.engines.base import ASREngine, TranslationResult, TranslatorEngine

_MULTI_SPACE_RE = re.compile(r"[ \t]{2,}")
_FILLER_PREFIX_RE = re.compile(r"^(?:um+|uh+|ah+|so+|basically|actually)[,\s]+", re.IGNORECASE)

# Single source of truth for direction -> (speech_lang, target_lang_or_none)
_DIRECTION_LANG_SPEC: dict[DirectionMode, tuple[str, str | None]] = {
    "bn_to_en": ("bn", "en"),
    "en_to_bn": ("en", "bn"),
    "bn_to_bn": ("bn", None),
    "en_to_en": ("en", None),
}


def format_for_tone(text: str, direction: DirectionMode, tone: ToneMode) -> str:
    """Apply lightweight, deterministic formatting suited for the target app tone."""
    cleaned = _MULTI_SPACE_RE.sub(" ", text).strip()
    if not cleaned:
        return ""

    if direction in ("bn_to_en", "en_to_en"):
        if tone in ("slack", "email"):
            cleaned = _FILLER_PREFIX_RE.sub("", cleaned).strip()
        if cleaned and cleaned[0].islower():
            cleaned = cleaned[0].upper() + cleaned[1:]
        if cleaned and cleaned[-1] not in ".!?":
            cleaned += "."
    else:
        if cleaned and cleaned[-1] not in "।!?.,":
            cleaned += "।"

    return cleaned


class BoltuPipeline:
    """Single shared orchestrator for BN->EN, EN->BN, BN->BN, and EN->EN."""

    def __init__(
        self,
        asr: ASREngine,
        translator: TranslatorEngine,
        backend_label: str,
        bn_to_en_strategy: BnToEnStrategy = "whisper_direct",
        prefer_translator_for_bn_en: bool = False,
    ) -> None:
        self.asr = asr
        self.translator = translator
        self.backend_label = backend_label
        self.bn_to_en_strategy = bn_to_en_strategy
        self.prefer_translator_for_bn_en = prefer_translator_for_bn_en

    def process_audio(
        self,
        audio: np.ndarray,
        direction: DirectionMode,
        tone: ToneMode = "general",
    ) -> TranslationResult:
        """Execute speech-to-text and optional translation for all 4 supported modes."""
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

        if direction not in _DIRECTION_LANG_SPEC:
            raise ValueError(f"Unsupported translation direction: {direction}")

        src_lang, tgt_lang = _DIRECTION_LANG_SPEC[direction]
        source_text, raw_output = self._execute_mode(audio, direction, src_lang, tgt_lang)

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

    def _execute_mode(
        self,
        audio: np.ndarray,
        direction: DirectionMode,
        src_lang: str,
        tgt_lang: str | None,
    ) -> tuple[str, str]:
        # Direct Whisper 1-pass translation only applies to offline BN->EN when configured.
        if (
            direction == "bn_to_en"
            and not self.prefer_translator_for_bn_en
            and self.bn_to_en_strategy == "whisper_direct"
        ):
            asr_out = self.asr.transcribe(audio, language="bn", task="translate")
            return asr_out.text, asr_out.text

        asr_out = self.asr.transcribe(audio, language=src_lang, task="transcribe")
        if not asr_out.text:
            return "", ""
        if tgt_lang is None:
            return asr_out.text, asr_out.text
        translated = self.translator.translate(asr_out.text, src_lang=src_lang, tgt_lang=tgt_lang)
        return asr_out.text, translated

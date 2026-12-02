"""Online Google Speech Recognition & Google Translate HTTPS engines (zero API key, RAM-only)."""

from __future__ import annotations

import time
from typing import Literal

import numpy as np
import requests
import speech_recognition as sr

from boltu.audio.recorder import SAMPLE_RATE
from boltu.engines.base import ASRResult

_GOOGLE_SPEECH_LOCALES: dict[str, str] = {
    "bn": "bn-BD",
    "en": "en-US",
}

_GOOGLE_TRANSLATE_ENDPOINT = "https://translate.googleapis.com/translate_a/single"
_SUPPORTED_TRANSLATE_LANGS = frozenset({"bn", "en"})


def _chunk_text(text: str, limit: int = 4000) -> list[str]:
    """Split long text cleanly along whitespace boundaries within Google Translate limits."""
    if len(text) <= limit:
        return [text]
    chunks: list[str] = []
    remaining = text
    while len(remaining) > limit:
        split_at = remaining.rfind(" ", 0, limit)
        if split_at <= 0:
            split_at = limit
        chunks.append(remaining[:split_at].strip())
        remaining = remaining[split_at:].strip()
    if remaining:
        chunks.append(remaining)
    return chunks


class GoogleSpeechASR:
    """In-memory Google Web Speech recognizer supporting Bangla (bn-BD) and English (en-US)."""

    def __init__(self, sample_rate: int = SAMPLE_RATE) -> None:
        self.sample_rate = sample_rate
        self._recognizer = sr.Recognizer()

    def is_loaded(self) -> bool:
        return True

    def transcribe(
        self,
        audio: np.ndarray,
        language: str,
        task: Literal["transcribe", "translate"] = "transcribe",
    ) -> ASRResult:
        del task
        if audio.size == 0:
            return ASRResult(text="", language=language, duration_sec=0.0)

        locale = _GOOGLE_SPEECH_LOCALES.get(language, "en-US")
        started = time.perf_counter()

        pcm_int16 = (np.clip(audio, -1.0, 1.0) * 32767.0).astype(np.int16)
        audio_data = sr.AudioData(pcm_int16.tobytes(), self.sample_rate, 2)

        try:
            text = self._recognizer.recognize_google(audio_data, language=locale)
        except sr.UnknownValueError:
            text = ""
        except sr.RequestError as exc:
            raise RuntimeError(
                f"Google Speech service unreachable (check internet connection): {exc}"
            ) from exc

        elapsed = time.perf_counter() - started
        return ASRResult(
            text=str(text).strip(),
            language=language,
            duration_sec=float(elapsed),
        )


class GoogleTextTranslator:
    """Direct HTTPS Google Translate adapter for fast, accurate Bangla <-> English translation."""

    def __init__(self, timeout_sec: float = 10.0) -> None:
        self.timeout_sec = timeout_sec

    def is_loaded(self) -> bool:
        return True

    def _translate_chunk(self, chunk: str, src_lang: str, tgt_lang: str) -> str:
        response = requests.get(
            _GOOGLE_TRANSLATE_ENDPOINT,
            params={
                "client": "gtx",
                "sl": src_lang,
                "tl": tgt_lang,
                "dt": "t",
                "q": chunk,
            },
            timeout=self.timeout_sec,
        )
        response.raise_for_status()
        payload = response.json()
        if not isinstance(payload, list) or not payload or not isinstance(payload[0], list):
            raise RuntimeError("Unexpected response format from Google Translate.")
        segments = [
            seg[0]
            for seg in payload[0]
            if isinstance(seg, list) and seg and isinstance(seg[0], str)
        ]
        return "".join(segments).strip()

    def translate(self, text: str, src_lang: str, tgt_lang: str) -> str:
        cleaned = text.strip()
        if not cleaned:
            return ""
        if src_lang not in _SUPPORTED_TRANSLATE_LANGS or tgt_lang not in _SUPPORTED_TRANSLATE_LANGS:
            raise ValueError(f"Unsupported language pair: {src_lang} -> {tgt_lang}")
        if src_lang == tgt_lang:
            return cleaned

        parts = [self._translate_chunk(chunk, src_lang, tgt_lang) for chunk in _chunk_text(cleaned)]
        return " ".join(p for p in parts if p).strip()

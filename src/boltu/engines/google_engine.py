"""Online Google Speech Recognition & resilient HTTPS translation engine (zero API key, RAM-only)."""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from typing import Literal

import numpy as np
import requests
import speech_recognition as sr

from boltu.audio.recorder import SAMPLE_RATE
from boltu.engines.base import ASRResult

_LOGGER = logging.getLogger(__name__)

_GOOGLE_SPEECH_LOCALES: dict[str, str] = {
    "bn": "bn-BD",
    "en": "en-US",
}

_CLIENTS5_T_ENDPOINT = "https://clients5.google.com/translate_a/t"
_CLIENTS5_SINGLE_ENDPOINT = "https://clients5.google.com/translate_a/single"
_GTX_SINGLE_ENDPOINT = "https://translate.googleapis.com/translate_a/single"
_MYMEMORY_ENDPOINT = "https://api.mymemory.translated.net/get"

_BROWSER_HEADERS: dict[str, str] = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept": "application/json, text/plain, */*",
}

_SUPPORTED_TRANSLATE_LANGS = frozenset({"bn", "en"})


def _chunk_text(text: str, limit: int = 4000) -> list[str]:
    """Split long text cleanly along whitespace boundaries within translation API limits."""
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


def _parse_single_payload(payload: object) -> str:
    """Parse nested list JSON returned by Google /translate_a/single endpoints."""
    if not isinstance(payload, list) or not payload or not isinstance(payload[0], list):
        raise RuntimeError("Unexpected response format from Google Translate (/single).")
    segments = [
        seg[0]
        for seg in payload[0]
        if isinstance(seg, list) and seg and isinstance(seg[0], str)
    ]
    return "".join(segments).strip()


def _parse_clients5_t_payload(payload: object) -> str:
    """Parse JSON returned by clients5.google.com/translate_a/t."""
    if isinstance(payload, list) and payload:
        first = payload[0]
        if isinstance(first, str):
            return " ".join(p.strip() for p in payload if isinstance(p, str) and p.strip()).strip()
        if isinstance(first, list) and first and isinstance(first[0], str):
            return first[0].strip()
    if isinstance(payload, dict):
        sentences = payload.get("sentences")
        if isinstance(sentences, list):
            parts = [
                s.get("trans", "")
                for s in sentences
                if isinstance(s, dict) and isinstance(s.get("trans"), str)
            ]
            joined = "".join(parts).strip()
            if joined:
                return joined
    raise RuntimeError("Unexpected response format from Google Translate (/t).")


def _parse_mymemory_payload(payload: object) -> str:
    """Parse JSON returned by MyMemory free translation API."""
    if not isinstance(payload, dict):
        raise RuntimeError("Unexpected response format from MyMemory.")
    if payload.get("quotaFinished") is True:
        raise RuntimeError("MyMemory daily quota reached.")
    data = payload.get("responseData")
    if isinstance(data, dict) and isinstance(data.get("translatedText"), str):
        return data["translatedText"].strip()
    raise RuntimeError("Missing translatedText in MyMemory response.")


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
    """Resilient HTTPS translator with automatic failover on 429 rate-limits."""

    def __init__(
        self,
        timeout_sec: float = 10.0,
        session: requests.Session | None = None,
    ) -> None:
        self.timeout_sec = timeout_sec
        self._session = session or requests.Session()
        self._session.headers.update(_BROWSER_HEADERS)

    def is_loaded(self) -> bool:
        return True

    def _call_clients5_t(self, chunk: str, src_lang: str, tgt_lang: str) -> str:
        response = self._session.get(
            _CLIENTS5_T_ENDPOINT,
            params={
                "client": "dict-chrome-ex",
                "sl": src_lang,
                "tl": tgt_lang,
                "q": chunk,
            },
            timeout=self.timeout_sec,
        )
        response.raise_for_status()
        return _parse_clients5_t_payload(response.json())

    def _call_clients5_single(self, chunk: str, src_lang: str, tgt_lang: str) -> str:
        response = self._session.get(
            _CLIENTS5_SINGLE_ENDPOINT,
            params={
                "client": "dict-chrome-ex",
                "sl": src_lang,
                "tl": tgt_lang,
                "dt": "t",
                "q": chunk,
            },
            timeout=self.timeout_sec,
        )
        response.raise_for_status()
        return _parse_single_payload(response.json())

    def _call_gtx_single(self, chunk: str, src_lang: str, tgt_lang: str) -> str:
        response = self._session.get(
            _GTX_SINGLE_ENDPOINT,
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
        return _parse_single_payload(response.json())

    def _call_mymemory(self, chunk: str, src_lang: str, tgt_lang: str) -> str:
        response = self._session.get(
            _MYMEMORY_ENDPOINT,
            params={
                "q": chunk,
                "langpair": f"{src_lang}|{tgt_lang}",
            },
            timeout=self.timeout_sec,
        )
        response.raise_for_status()
        return _parse_mymemory_payload(response.json())

    def _translate_chunk(self, chunk: str, src_lang: str, tgt_lang: str) -> str:
        providers: tuple[tuple[str, Callable[[str, str, str], str]], ...] = (
            ("clients5/t", self._call_clients5_t),
            ("clients5/single", self._call_clients5_single),
            ("gtx/single", self._call_gtx_single),
            ("mymemory", self._call_mymemory),
        )
        last_error: Exception | None = None
        for name, fn in providers:
            try:
                translated = fn(chunk, src_lang, tgt_lang)
                if translated:
                    return translated
            except Exception as exc:
                last_error = exc
                _LOGGER.debug("Translation provider '%s' failed: %s", name, exc)

        raise RuntimeError(
            f"Online translation failed across all endpoints (check internet or switch to Offline Local mode): {last_error}"
        ) from last_error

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

"""Bi-directional + same-language 4-mode pipeline, tone, window context, and hotkey tests."""

from __future__ import annotations

from typing import Literal

import numpy as np

from boltu.engines.base import ASRResult
from boltu.engines.google_engine import (
    GoogleTextTranslator,
    _chunk_text,
    _parse_clients5_t_payload,
    _parse_mymemory_payload,
    _parse_single_payload,
)
from boltu.engines.pipeline import BoltuPipeline, format_for_tone
from boltu.system.hotkeys import parse_hotkey_combo, resolve_single_vk
from boltu.system.window_context import resolve_context_tone


class _FakeASR:
    def __init__(self, responses: dict[tuple[str, str], str]) -> None:
        self.responses = responses

    def is_loaded(self) -> bool:
        return True

    def transcribe(
        self,
        audio: np.ndarray,
        language: str,
        task: Literal["transcribe", "translate"] = "transcribe",
    ) -> ASRResult:
        del audio
        return ASRResult(
            text=self.responses.get((language, task), ""),
            language=language,
            duration_sec=1.2,
        )


class _FakeTranslator:
    def __init__(self, mapping: dict[tuple[str, str], str]) -> None:
        self.mapping = mapping

    def is_loaded(self) -> bool:
        return True

    def translate(self, text: str, src_lang: str, tgt_lang: str) -> str:
        return self.mapping.get((src_lang, tgt_lang), text)


def test_pipeline_bn_to_en_google_style_and_sanitized() -> None:
    asr = _FakeASR({("bn", "transcribe"): "আমি মিটিংটা রিশিডিউল করতে চাই"})
    translator = _FakeTranslator({("bn", "en"): "basically\x00 we should reschedule the meeting"})
    pipe = BoltuPipeline(
        asr=asr,
        translator=translator,
        backend_label="Google (Online)",
        prefer_translator_for_bn_en=True,
    )

    audio = np.ones(1600, dtype=np.float32) * 0.2
    res = pipe.process_audio(audio, direction="bn_to_en", tone="slack")
    assert res.source_text == "আমি মিটিংটা রিশিডিউল করতে চাই"
    assert res.translated_text == "We should reschedule the meeting."
    assert "\x00" not in res.translated_text


def test_pipeline_en_to_bn_bidirectional() -> None:
    asr = _FakeASR({("en", "transcribe"): "Let us meet tomorrow morning"})
    translator = _FakeTranslator({("en", "bn"): "চলুন আগামীকাল সকালে দেখা করি"})
    pipe = BoltuPipeline(asr=asr, translator=translator, backend_label="Google (Online)")

    audio = np.ones(1600, dtype=np.float32) * 0.2
    res = pipe.process_audio(audio, direction="en_to_bn", tone="whatsapp")
    assert res.source_text == "Let us meet tomorrow morning"
    assert res.translated_text == "চলুন আগামীকাল সকালে দেখা করি।"


def test_pipeline_same_language_dictation_bn_and_en() -> None:
    asr = _FakeASR(
        {
            ("bn", "transcribe"): "আমি আজকে অফিসে যাব",
            ("en", "transcribe"): "um, please check the pull request",
        }
    )
    pipe = BoltuPipeline(asr=asr, translator=_FakeTranslator({}), backend_label="Google (Online)")
    audio = np.ones(1600, dtype=np.float32) * 0.2

    res_bn = pipe.process_audio(audio, direction="bn_to_bn", tone="general")
    assert res_bn.translated_text == "আমি আজকে অফিসে যাব।"

    res_en = pipe.process_audio(audio, direction="en_to_en", tone="slack")
    assert res_en.translated_text == "Please check the pull request."


def test_pipeline_empty_audio_returns_empty() -> None:
    pipe = BoltuPipeline(
        asr=_FakeASR({}),
        translator=_FakeTranslator({}),
        backend_label="CPU (int8)",
    )
    res = pipe.process_audio(np.array([], dtype=np.float32), direction="bn_to_en")
    assert res.translated_text == ""


def test_window_context_tone_detection() -> None:
    assert resolve_context_tone("auto", "general - Slack") == ("slack", "Slack")
    assert resolve_context_tone("auto", "WhatsApp") == ("whatsapp", "WhatsApp")
    assert resolve_context_tone("auto", "Inbox - user@example.com - Gmail") == ("email", "Email")
    assert resolve_context_tone("auto", "Notepad") == ("general", "Desktop")
    assert resolve_context_tone("email", "WhatsApp") == ("email", "Email")


def test_format_for_tone_hotkeys_and_chunking() -> None:
    assert format_for_tone("uh, please review the PR", "bn_to_en", "slack") == "Please review the PR."
    right_alt = parse_hotkey_combo("<alt_r>")
    assert right_alt == frozenset({"<alt_r>"})
    assert resolve_single_vk(right_alt) == 0xA5

    ctrl_space = parse_hotkey_combo("Ctrl+Space")
    assert ctrl_space == frozenset({"<ctrl>", "<space>"})
    assert resolve_single_vk(ctrl_space) is None

    chunks = _chunk_text("word " * 1000, limit=100)
    assert all(len(c) <= 100 for c in chunks)


def test_google_translator_parsers_and_429_fallback() -> None:
    assert _parse_clients5_t_payload(["Hello world"]) == "Hello world"
    assert _parse_clients5_t_payload([["Hello world", "bn"]]) == "Hello world"
    assert _parse_single_payload([[["Hello ", "হ্যালো"], ["world", "বিশ্ব"]]]) == "Hello world"
    assert _parse_mymemory_payload({"responseData": {"translatedText": "Hi"}, "quotaFinished": False}) == "Hi"

    class _FakeResponse:
        def __init__(self, status: int, payload: object) -> None:
            self._status = status
            self._payload = payload

        def raise_for_status(self) -> None:
            if self._status >= 400:
                raise RuntimeError(f"HTTP {self._status}")

        def json(self) -> object:
            return self._payload

    class _FakeSession:
        def __init__(self) -> None:
            self.headers: dict[str, str] = {}
            self.calls: list[str] = []

        def get(self, url: str, params=None, timeout=10.0) -> _FakeResponse:
            del params, timeout
            self.calls.append(url)
            if "translate_a/t" in url:
                return _FakeResponse(429, {})
            if "clients5.google.com/translate_a/single" in url:
                return _FakeResponse(200, [[["I am fine", "আমি ভালো আছি"]]])
            return _FakeResponse(500, {})

    session = _FakeSession()
    translator = GoogleTextTranslator(session=session)  # type: ignore[arg-type]
    assert translator.translate("আমি ভালো আছি", "bn", "en") == "I am fine"
    assert len(session.calls) == 2

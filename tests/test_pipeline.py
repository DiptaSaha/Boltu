"""Bi-directional pipeline, tone formatting, window context, and hotkey tests."""

from __future__ import annotations

from typing import Literal

import numpy as np

from boltu.engines.base import ASRResult
from boltu.engines.pipeline import BoltuPipeline, format_for_tone
from boltu.system.hotkeys import parse_hotkey_combo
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


def test_pipeline_bn_to_en_direct_and_sanitized() -> None:
    asr = _FakeASR({("bn", "translate"): "basically\x00 we should reschedule the meeting"})
    translator = _FakeTranslator({})
    pipe = BoltuPipeline(asr=asr, translator=translator, backend_label="CPU (int8)")

    audio = np.ones(1600, dtype=np.float32) * 0.2
    res = pipe.process_audio(audio, direction="bn_to_en", tone="slack")
    assert res.translated_text == "We should reschedule the meeting."
    assert "\x00" not in res.translated_text


def test_pipeline_en_to_bn_bidirectional() -> None:
    asr = _FakeASR({("en", "transcribe"): "Let us meet tomorrow morning"})
    translator = _FakeTranslator({("en", "bn"): "চলুন আগামীকাল সকালে দেখা করি"})
    pipe = BoltuPipeline(asr=asr, translator=translator, backend_label="CUDA (float16)")

    audio = np.ones(1600, dtype=np.float32) * 0.2
    res = pipe.process_audio(audio, direction="en_to_bn", tone="whatsapp")
    assert res.source_text == "Let us meet tomorrow morning"
    assert res.translated_text == "চলুন আগামীকাল সকালে দেখা করি।"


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


def test_format_for_tone_and_hotkeys() -> None:
    assert format_for_tone("uh, please review the PR", "bn_to_en", "slack") == "Please review the PR."
    assert parse_hotkey_combo("<ctrl>+<alt>+b") == frozenset({"<ctrl>", "<alt>", "b"})
    assert parse_hotkey_combo("Ctrl+Shift+F9") == frozenset({"<ctrl>", "<shift>", "<f9>"})

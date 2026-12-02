"""Security, allowlist, path-safety, and config validation tests."""

from __future__ import annotations

import os
from pathlib import Path

import pytest
from pydantic import ValidationError

from boltu.core.config import BoltuConfig, ConfigManager
from boltu.core.security import (
    ALLOWED_NLLB_REPOS,
    ALLOWED_WHISPER_MODELS,
    MAX_CONFIG_BYTES,
    MAX_OUTPUT_CHARS,
    apply_offline_env,
    sanitize_injected_text,
    validate_model_id,
    validate_safe_subpath,
)


def test_validate_safe_subpath_blocks_traversal(tmp_path: Path) -> None:
    safe = validate_safe_subpath(tmp_path, tmp_path / "nllb" / "model")
    assert safe == (tmp_path / "nllb" / "model").resolve()

    with pytest.raises(ValueError, match="Unsafe path"):
        validate_safe_subpath(tmp_path, tmp_path / ".." / "outside")


def test_validate_model_id_enforces_allowlist() -> None:
    assert validate_model_id("small", ALLOWED_WHISPER_MODELS) == "small"
    assert (
        validate_model_id("JustFrederik/nllb-200-distilled-600M-ct2-int8", ALLOWED_NLLB_REPOS)
        == "JustFrederik/nllb-200-distilled-600M-ct2-int8"
    )

    for bad in ("evil/model", "../local", "http://evil.com/model", "a\\b"):
        with pytest.raises(ValueError):
            validate_model_id(bad, ALLOWED_WHISPER_MODELS)


def test_sanitize_injected_text_strips_control_chars_and_bounds_length() -> None:
    dirty = "Hello\x00\x07 \x1b[31mWorld\x7f\nআমি বাংলায় বলছি\tOK"
    cleaned = sanitize_injected_text(dirty)
    assert "\x00" not in cleaned
    assert "\x07" not in cleaned
    assert "\x1b" not in cleaned
    assert "\x7f" not in cleaned
    assert "আমি বাংলায় বলছি" in cleaned
    assert "\n" in cleaned and "\t" in cleaned

    huge = "a" * (MAX_OUTPUT_CHARS + 500)
    assert len(sanitize_injected_text(huge)) == MAX_OUTPUT_CHARS


def test_config_rejects_unknown_fields_and_bad_bounds(tmp_path: Path) -> None:
    with pytest.raises(ValidationError):
        BoltuConfig.model_validate({"unknown_key": 123})

    with pytest.raises(ValidationError):
        BoltuConfig(max_recording_seconds=999)

    with pytest.raises(ValidationError):
        BoltuConfig(whisper_model="untrusted-model")  # type: ignore[arg-type]

    cfg_path = tmp_path / "config.json"
    mgr = ConfigManager(cfg_path)
    cfg = BoltuConfig(whisper_model="base", offline_only=True, engine_mode="offline_local")
    mgr.save(cfg)
    loaded = mgr.load()
    assert loaded.whisper_model == "base"
    assert loaded.offline_only is True
    assert loaded.engine_mode == "offline_local"


def test_config_migrates_deprecated_keys_safely(tmp_path: Path) -> None:
    cfg_path = tmp_path / "config.json"
    cfg_path.write_text('{"hotkey_bn_to_en": "<ctrl>+<alt>+b", "whisper_model": "base"}', encoding="utf-8")
    loaded = ConfigManager(cfg_path).load()
    assert loaded.whisper_model == "base"
    assert loaded.hotkey_primary == "<alt_r>"
    assert loaded.auto_start_windows is True
    assert loaded.hud_x is None and loaded.hud_y is None


def test_config_rejects_oversized_file(tmp_path: Path) -> None:
    cfg_path = tmp_path / "config.json"
    cfg_path.write_text("{" + (" " * (MAX_CONFIG_BYTES + 10)) + "}", encoding="utf-8")
    mgr = ConfigManager(cfg_path)
    with pytest.raises(ValueError, match="exceeds maximum"):
        mgr.load()


def test_apply_offline_env_sets_flags() -> None:
    apply_offline_env(True)
    assert os.environ.get("HF_HUB_OFFLINE") == "1"
    assert os.environ.get("HF_HUB_DISABLE_TELEMETRY") == "1"
    apply_offline_env(False)
    assert "HF_HUB_OFFLINE" not in os.environ

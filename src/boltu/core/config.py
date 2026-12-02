"""Validated configuration schema and atomic JSON persistence."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from boltu.core.security import (
    ALLOWED_NLLB_REPOS,
    ALLOWED_WHISPER_MODELS,
    MAX_CONFIG_BYTES,
    validate_model_id,
)

WhisperModelName = Literal[
    "tiny",
    "base",
    "small",
    "medium",
    "large-v3",
    "large-v3-turbo",
]
DevicePreference = Literal["auto", "cpu", "cuda"]
ComputeTypePreference = Literal["auto", "int8", "float16", "float32"]
DirectionMode = Literal["bn_to_en", "en_to_bn"]
BnToEnStrategy = Literal["whisper_direct", "whisper_plus_nllb"]
TriggerMode = Literal["toggle", "push_to_talk"]
ToneMode = Literal["auto", "general", "slack", "whatsapp", "email"]


def default_app_data_dir() -> Path:
    """Return per-user local data directory for Boltu configuration and models."""
    local_app_data = os.environ.get("LOCALAPPDATA")
    if local_app_data:
        return Path(local_app_data) / "Boltu"
    return Path.home() / ".boltu"


class BoltuConfig(BaseModel):
    """Strictly validated runtime configuration for Boltu."""

    model_config = ConfigDict(extra="forbid", validate_assignment=True)

    whisper_model: WhisperModelName = "small"
    nllb_repo: str = "JustFrederik/nllb-200-distilled-600M-ct2-int8"
    device_preference: DevicePreference = "auto"
    compute_type: ComputeTypePreference = "auto"
    default_direction: DirectionMode = "bn_to_en"
    bn_to_en_strategy: BnToEnStrategy = "whisper_direct"
    hotkey_bn_to_en: str = "<ctrl>+<alt>+b"
    hotkey_en_to_bn: str = "<ctrl>+<alt>+e"
    trigger_mode: TriggerMode = "toggle"
    tone_mode: ToneMode = "auto"
    offline_only: bool = False
    auto_paste: bool = True
    restore_clipboard: bool = True
    save_history_to_disk: bool = False
    max_recording_seconds: int = Field(default=90, ge=5, le=120)
    cpu_threads: int = Field(default=0, ge=0, le=64)
    models_dir: str = Field(default_factory=lambda: str(default_app_data_dir() / "models"))

    @field_validator("whisper_model")
    @classmethod
    def _check_whisper_model(cls, value: WhisperModelName) -> WhisperModelName:
        validate_model_id(value, ALLOWED_WHISPER_MODELS)
        return value

    @field_validator("nllb_repo")
    @classmethod
    def _check_nllb_repo(cls, value: str) -> str:
        return validate_model_id(value, ALLOWED_NLLB_REPOS)

    @field_validator("hotkey_bn_to_en", "hotkey_en_to_bn")
    @classmethod
    def _check_hotkey(cls, value: str) -> str:
        cleaned = value.strip().lower()
        if not cleaned or len(cleaned) > 64:
            raise ValueError("Hotkey string must be between 1 and 64 characters.")
        return cleaned

    @field_validator("models_dir")
    @classmethod
    def _check_models_dir(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned or ".." in Path(cleaned).parts:
            raise ValueError("Invalid models_dir path.")
        return str(Path(cleaned).resolve())


class ConfigManager:
    """Safely loads and atomically persists BoltuConfig as JSON."""

    def __init__(self, config_path: Path | None = None) -> None:
        self.config_path = config_path or (default_app_data_dir() / "config.json")

    def load(self) -> BoltuConfig:
        """Load configuration from disk or return validated defaults."""
        if not self.config_path.exists():
            return BoltuConfig()
        size = self.config_path.stat().st_size
        if size > MAX_CONFIG_BYTES:
            raise ValueError(
                f"Config file exceeds maximum allowed size ({MAX_CONFIG_BYTES} bytes)."
            )
        raw_text = self.config_path.read_text(encoding="utf-8")
        data = json.loads(raw_text)
        return BoltuConfig.model_validate(data)

    def save(self, config: BoltuConfig) -> None:
        """Persist configuration atomically using UTF-8 JSON."""
        self.config_path.parent.mkdir(parents=True, exist_ok=True)
        payload = config.model_dump_json(indent=2)
        tmp_path = self.config_path.with_suffix(".tmp")
        tmp_path.write_text(payload, encoding="utf-8")
        os.replace(tmp_path, self.config_path)

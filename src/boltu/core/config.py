"""Validated configuration schema and atomic JSON persistence."""

from __future__ import annotations

import json
import os
import sys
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
EngineMode = Literal["online_google", "offline_local"]
DirectionMode = Literal["bn_to_en", "en_to_bn", "bn_to_bn", "en_to_en"]
BnToEnStrategy = Literal["whisper_direct", "whisper_plus_nllb"]
TriggerMode = Literal["push_to_talk", "toggle"]
ToneMode = Literal["auto", "general", "slack", "whatsapp", "email"]

DIRECTION_LABELS: dict[DirectionMode, str] = {
    "bn_to_en": "বাংলা → English",
    "en_to_bn": "English → বাংলা",
    "bn_to_bn": "বাংলা → বাংলা",
    "en_to_en": "English → English",
}

DIRECTION_SHORT_LABELS: dict[DirectionMode, str] = {
    "bn_to_en": "BN → EN",
    "en_to_bn": "EN → BN",
    "bn_to_bn": "BN → BN",
    "en_to_en": "EN → EN",
}

DIRECTION_ORDER: tuple[DirectionMode, ...] = (
    "bn_to_en",
    "en_to_bn",
    "bn_to_bn",
    "en_to_en",
)


def default_app_data_dir(platform: str | None = None) -> Path:
    """Return per-user local data directory for Boltu on Windows, macOS, and Linux."""
    plat = platform or sys.platform
    if plat == "win32":
        local_app_data = os.environ.get("LOCALAPPDATA")
        if local_app_data:
            return Path(local_app_data) / "Boltu"
        return Path.home() / "AppData" / "Local" / "Boltu"
    if plat == "darwin":
        return Path.home() / "Library" / "Application Support" / "Boltu"
    xdg_data = os.environ.get("XDG_DATA_HOME")
    if xdg_data:
        return Path(xdg_data) / "boltu"
    return Path.home() / ".local" / "share" / "boltu"


class BoltuConfig(BaseModel):
    """Strictly validated runtime configuration for Boltu."""

    model_config = ConfigDict(extra="forbid", validate_assignment=True)

    engine_mode: EngineMode = "online_google"
    whisper_model: WhisperModelName = "small"
    nllb_repo: str = "JustFrederik/nllb-200-distilled-600M-ct2-int8"
    device_preference: DevicePreference = "auto"
    compute_type: ComputeTypePreference = "auto"
    default_direction: DirectionMode = "bn_to_en"
    bn_to_en_strategy: BnToEnStrategy = "whisper_direct"
    hotkey_primary: str = "<alt_r>"
    hotkey_switch_mode: str = "<f9>"
    trigger_mode: TriggerMode = "push_to_talk"
    suppress_primary_key: bool = True
    tone_mode: ToneMode = "auto"
    offline_only: bool = False
    auto_paste: bool = True
    restore_clipboard: bool = True
    always_show_hud: bool = True
    hud_x: int | None = None
    hud_y: int | None = None
    auto_start_windows: bool = True
    prompted_pc_install: bool = False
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

    @field_validator("hotkey_primary", "hotkey_switch_mode")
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
        if not isinstance(data, dict):
            raise ValueError("Configuration root must be a JSON object.")
        # Gracefully migrate older config files by dropping deprecated keys only when loading.
        allowed_fields = set(BoltuConfig.model_fields.keys())
        if any(k not in allowed_fields for k in data):
            data = {k: v for k, v in data.items() if k in allowed_fields}
        return BoltuConfig.model_validate(data)

    def save(self, config: BoltuConfig) -> None:
        """Persist configuration atomically using UTF-8 JSON."""
        self.config_path.parent.mkdir(parents=True, exist_ok=True)
        payload = config.model_dump_json(indent=2)
        tmp_path = self.config_path.with_suffix(".tmp")
        tmp_path.write_text(payload, encoding="utf-8")
        os.replace(tmp_path, self.config_path)

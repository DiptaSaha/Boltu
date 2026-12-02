"""Security, privacy, and input/path validation utilities."""

from __future__ import annotations

import os
import re
from collections.abc import Set as AbstractSet
from pathlib import Path

ALLOWED_WHISPER_MODELS: frozenset[str] = frozenset(
    {
        "tiny",
        "base",
        "small",
        "medium",
        "large-v3",
        "large-v3-turbo",
    }
)

ALLOWED_NLLB_REVISIONS: dict[str, str] = {
    "JustFrederik/nllb-200-distilled-600M-ct2-int8": "302d78f00e6fdb50a1064059df7c392b735e9d05",
    "osa911/nllb-200-distilled-600M-ct2-int8": "46858753dbaf8eb5e21bb6f0037c3b90851e090a",
}

ALLOWED_NLLB_REPOS: frozenset[str] = frozenset(ALLOWED_NLLB_REVISIONS.keys())

MAX_CONFIG_BYTES = 64 * 1024  # 64 KB cap against oversized JSON DoS
MAX_OUTPUT_CHARS = 20_000

# Strip ASCII control chars (0x00-0x1F, 0x7F) except newline (\n) and tab (\t).
_CONTROL_CHAR_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def validate_safe_subpath(base_dir: Path, target_path: Path) -> Path:
    """Resolve target_path and guarantee it stays within base_dir."""
    resolved_base = base_dir.resolve()
    resolved_target = target_path.resolve()
    try:
        resolved_target.relative_to(resolved_base)
    except ValueError as exc:
        raise ValueError(
            f"Unsafe path '{resolved_target}' escapes allowed base '{resolved_base}'."
        ) from exc
    return resolved_target


def validate_model_id(model_id: str, allowlist: AbstractSet[str]) -> str:
    """Ensure a model identifier is strictly in the verified allowlist."""
    cleaned = model_id.strip()
    if not cleaned or ".." in cleaned or "\\" in cleaned:
        raise ValueError(f"Invalid model identifier format: '{model_id}'.")
    if cleaned not in allowlist:
        allowed = ", ".join(sorted(allowlist))
        raise ValueError(
            f"Model '{cleaned}' is not in the security allowlist ({allowed})."
        )
    return cleaned


def sanitize_injected_text(text: str) -> str:
    """Remove unsafe control characters and bound length before clipboard/paste."""
    if not text:
        return ""
    cleaned = _CONTROL_CHAR_RE.sub("", text).strip()
    if len(cleaned) > MAX_OUTPUT_CHARS:
        cleaned = cleaned[:MAX_OUTPUT_CHARS].rstrip()
    return cleaned


def apply_offline_env(offline_only: bool) -> None:
    """Configure Hugging Face Hub offline flags and silence Windows symlink noise."""
    os.environ["HF_HUB_DISABLE_SYMLINKS_WARNING"] = "1"
    os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"
    if offline_only:
        os.environ["HF_HUB_OFFLINE"] = "1"
        os.environ["TRANSFORMERS_OFFLINE"] = "1"
    else:
        os.environ.pop("HF_HUB_OFFLINE", None)
        os.environ.pop("TRANSFORMERS_OFFLINE", None)

"""Unified CPU and NVIDIA CUDA hardware detector shared by all inference engines."""

from __future__ import annotations

import os
from dataclasses import dataclass

import ctranslate2

from boltu.core.config import ComputeTypePreference, DevicePreference


@dataclass(frozen=True)
class HardwareProfile:
    """Resolved execution target and compute precision for inference."""

    device: str
    compute_type: str
    cuda_available: bool
    cuda_device_count: int
    cpu_threads: int

    @property
    def badge_text(self) -> str:
        """Short UI pill label indicating active compute backend."""
        if self.device == "cuda":
            return f"CUDA ({self.compute_type})"
        return f"CPU ({self.compute_type})"


def detect_cuda_device_count() -> int:
    """Return number of usable NVIDIA CUDA devices without raising on CPU-only PCs."""
    try:
        return int(ctranslate2.get_cuda_device_count())
    except Exception:
        return 0


def resolve_hardware(
    preference: DevicePreference = "auto",
    compute_override: ComputeTypePreference = "auto",
    cpu_threads: int = 0,
) -> HardwareProfile:
    """Resolve optimal device and compute_type for both NVIDIA GPU and CPU systems."""
    cuda_count = detect_cuda_device_count()
    cuda_available = cuda_count > 0

    if preference == "cuda" and cuda_available:
        device = "cuda"
    elif preference == "cpu":
        device = "cpu"
    else:
        device = "cuda" if cuda_available else "cpu"

    if compute_override != "auto":
        # Prevent invalid float16 selection on CPU unless user understands fallback.
        if device == "cpu" and compute_override == "float16":
            compute_type = "int8"
        else:
            compute_type = compute_override
    else:
        compute_type = "float16" if device == "cuda" else "int8"

    if cpu_threads > 0:
        resolved_threads = cpu_threads
    else:
        logical_cores = os.cpu_count() or 4
        resolved_threads = max(2, min(logical_cores, 8))

    return HardwareProfile(
        device=device,
        compute_type=compute_type,
        cuda_available=cuda_available,
        cuda_device_count=cuda_count,
        cpu_threads=resolved_threads,
    )

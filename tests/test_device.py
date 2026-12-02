"""Hardware resolution tests covering both NVIDIA CUDA and CPU-only systems."""

from __future__ import annotations

from boltu.core import device as device_mod


def test_resolve_hardware_auto_cuda(monkeypatch) -> None:
    monkeypatch.setattr(device_mod, "detect_cuda_device_count", lambda: 1)
    hw = device_mod.resolve_hardware(preference="auto", compute_override="auto", cpu_threads=4)
    assert hw.device == "cuda"
    assert hw.compute_type == "float16"
    assert hw.cuda_available is True
    assert hw.badge_text == "CUDA (float16)"


def test_resolve_hardware_auto_cpu(monkeypatch) -> None:
    monkeypatch.setattr(device_mod, "detect_cuda_device_count", lambda: 0)
    hw = device_mod.resolve_hardware(preference="auto", compute_override="auto", cpu_threads=4)
    assert hw.device == "cpu"
    assert hw.compute_type == "int8"
    assert hw.cuda_available is False
    assert hw.badge_text == "CPU (int8)"


def test_resolve_hardware_prevents_float16_on_cpu(monkeypatch) -> None:
    monkeypatch.setattr(device_mod, "detect_cuda_device_count", lambda: 1)
    hw = device_mod.resolve_hardware(preference="cpu", compute_override="float16", cpu_threads=4)
    assert hw.device == "cpu"
    assert hw.compute_type == "int8"

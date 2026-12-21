# -*- coding: utf-8 -*-
"""
core/hardware_profiler.py - Cross-Platform Hardware Auto-Profiler (Windows / macOS / Linux)
==========================================================================================
Automatically assigns the optimal runtime tier:
  - LITE     : <= 8 GB RAM or <= 2 physical cores, no discrete GPU (Cloud-Hybrid)
  - BALANCED : 12-16 GB RAM or Apple Silicon base (Hybrid Local + Cloud)
  - ULTRA    : >= 16 GB RAM + NVIDIA GPU (>= 4 GB VRAM) or Apple Silicon >= 24 GB
"""

import os
import platform
import shutil
import subprocess
from dataclasses import asdict, dataclass
from typing import Any


@dataclass(frozen=True)
class HardwareProfile:
    os_name: str
    arch: str
    cpu_cores_physical: int
    cpu_cores_logical: int
    ram_total_gb: float
    ram_available_gb: float
    gpu_vendor: str
    gpu_name: str
    gpu_vram_gb: float
    tier: str
    vision_interval_s: float
    vision_max_dim: int
    use_local_stt: bool
    use_local_llm: bool

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _detect_os() -> str:
    sys_name = platform.system().lower()
    if "windows" in sys_name:
        return "windows"
    if "darwin" in sys_name:
        return "macos"
    return "linux"


def _detect_ram_and_cpu() -> tuple[int, int, float, float]:
    logical = os.cpu_count() or 2
    physical = max(1, logical // 2)
    total_gb = 8.0
    avail_gb = 4.0
    try:
        import psutil
        physical = psutil.cpu_count(logical=False) or physical
        logical = psutil.cpu_count(logical=True) or logical
        vm = psutil.virtual_memory()
        total_gb = round(vm.total / (1024 ** 3), 2)
        avail_gb = round(vm.available / (1024 ** 3), 2)
    except Exception:
        pass
    return physical, logical, total_gb, avail_gb


def _detect_gpu(os_name: str, arch: str, ram_total_gb: float) -> tuple[str, str, float]:
    smi = shutil.which("nvidia-smi")
    if smi:
        try:
            proc = subprocess.run(
                [smi, "--query-gpu=name,memory.total", "--format=csv,noheader,nounits"],
                capture_output=True,
                text=True,
                timeout=3,
                check=False,
            )
            if proc.returncode == 0 and proc.stdout.strip():
                line = proc.stdout.strip().splitlines()[0]
                parts = [p.strip() for p in line.split(",")]
                name = parts[0] if parts else "NVIDIA GPU"
                vram_mb = float(parts[1]) if len(parts) > 1 and parts[1].replace(".", "", 1).isdigit() else 0.0
                return "nvidia", name, round(vram_mb / 1024.0, 2)
        except Exception:
            pass

    if os_name == "macos" and ("arm" in arch.lower() or "aarch64" in arch.lower()):
        return "apple_silicon", "Apple Silicon (MPS)", round(ram_total_gb * 0.65, 2)

    return "none", "Integrated / CPU Only", 0.0


_CACHED_PROFILE: HardwareProfile | None = None


def get_hardware_profile(force_refresh: bool = False) -> HardwareProfile:
    global _CACHED_PROFILE
    if _CACHED_PROFILE is not None and not force_refresh:
        return _CACHED_PROFILE

    os_name = _detect_os()
    arch = platform.machine() or "unknown"
    phys, logi, ram_tot, ram_avail = _detect_ram_and_cpu()
    gpu_vendor, gpu_name, gpu_vram = _detect_gpu(os_name, arch, ram_tot)

    if (gpu_vendor == "nvidia" and gpu_vram >= 4.0 and ram_tot >= 15.0) or (
        gpu_vendor == "apple_silicon" and ram_tot >= 23.0
    ):
        tier = "ULTRA"
        vision_interval_s = 12.0
        vision_max_dim = 640
        use_local_stt = True
        use_local_llm = True
    elif (ram_tot >= 12.0 and phys >= 4) or (gpu_vendor == "apple_silicon" and ram_tot >= 15.0):
        tier = "BALANCED"
        vision_interval_s = 18.0
        vision_max_dim = 512
        use_local_stt = True
        use_local_llm = False
    else:
        tier = "LITE"
        vision_interval_s = 30.0
        vision_max_dim = 384
        use_local_stt = False
        use_local_llm = False

    _CACHED_PROFILE = HardwareProfile(
        os_name=os_name,
        arch=arch,
        cpu_cores_physical=phys,
        cpu_cores_logical=logi,
        ram_total_gb=ram_tot,
        ram_available_gb=ram_avail,
        gpu_vendor=gpu_vendor,
        gpu_name=gpu_name,
        gpu_vram_gb=gpu_vram,
        tier=tier,
        vision_interval_s=vision_interval_s,
        vision_max_dim=vision_max_dim,
        use_local_stt=use_local_stt,
        use_local_llm=use_local_llm,
    )
    return _CACHED_PROFILE


if __name__ == "__main__":
    import json
    print(json.dumps(get_hardware_profile().to_dict(), indent=2))

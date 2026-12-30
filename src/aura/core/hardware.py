"""Hardware capability detection for local-model recommendations.

Values are best-effort. Unknown values are represented as None/False and are
surfaced as unknown, never guessed. Detection is conservative:

* NVIDIA is only called CUDA when ``nvidia-smi`` actually answers.
* Qualcomm Adreno is never classified as NVIDIA/CUDA.
* Windows WMI ``AdapterRAM=0`` means "unknown", not "no GPU memory"; shared
  system-memory GPUs are flagged separately from dedicated VRAM.
"""
from __future__ import annotations

import json
import os
import platform
import shutil
import struct
import subprocess
import sys
from dataclasses import asdict, dataclass, field
from typing import Any

_ARM_MACHINES = {"arm64", "aarch64", "arm", "armv8", "armv8l"}

@dataclass
class HardwareSnapshot:
    os: str = ""
    cpu: str = ""
    cpu_model: str = ""
    cpu_cores: int | None = None
    ram_total_bytes: int | None = None
    ram_available_bytes: int | None = None
    disk_free_bytes: int | None = None
    gpus: list[dict[str, Any]] = field(default_factory=list)
    gpu_name: str = ""
    gpu_vram_bytes: int | None = None
    gpu_vendor: str = ""
    gpu_shared_memory: bool | None = None
    gpu_shared_memory_bytes: int | None = None
    acceleration: str = "unknown"  # cuda/rocm/metal/cpu/unknown (legacy values preserved)
    acceleration_capable: bool = False
    architecture: str = ""
    machine: str = ""
    platform_system: str = ""
    python_executable: str = ""
    python_architecture: str = ""
    python_bits: int | None = None
    is_arm64: bool = False
    is_windows_arm64: bool = False
    notes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @property
    def ram_total_gb(self) -> float | None:
        return self.ram_total_bytes / (1024 ** 3) if self.ram_total_bytes else None

    @property
    def ram_available_gb(self) -> float | None:
        return self.ram_available_bytes / (1024 ** 3) if self.ram_available_bytes else None

def detect_hardware(path: str | None = None) -> HardwareSnapshot:
    try:
        machine = platform.machine() or ""
    except Exception:
        machine = ""
    try:
        system = platform.system() or ""
    except Exception:
        system = ""
    try:
        os_name = platform.platform()
    except Exception:
        os_name = system
    snap = HardwareSnapshot(
        os=os_name,
        cpu=platform.processor() or machine,
        cpu_cores=os.cpu_count(),
        disk_free_bytes=_disk_free(path or os.getcwd()),
        machine=machine,
        platform_system=system,
        architecture=_architecture(machine, system),
        is_arm64=_is_arm64(machine, system),
    )
    snap.is_windows_arm64 = snap.is_arm64 and system.lower() == "windows"
    snap.cpu_model = _cpu_model(machine)
    snap.cpu = snap.cpu_model or snap.cpu
    snap.python_executable = sys.executable
    snap.python_bits = struct.calcsize("P") * 8
    try:
        snap.python_architecture = platform.architecture()[0] or f"{snap.python_bits}-bit"
    except Exception:
        snap.python_architecture = f"{snap.python_bits}-bit"
    if snap.is_arm64 and snap.python_bits == 32:
        snap.notes.append("32-bit Python on ARM64; use a native ARM64 Python for local inference.")
    _fill_memory(snap)
    _fill_gpu(snap)
    _fill_acceleration(snap)
    return snap

def _architecture(machine: str, system: str) -> str:
    lowered = (machine or "").lower()
    if lowered in _ARM_MACHINES or lowered.startswith(("arm", "aarch")):
        return "arm64" if lowered in {"arm64", "aarch64", "armv8", "armv8l"} else "arm"
    if lowered in {"amd64", "x86_64", "x64"}:
        return "x86_64"
    if lowered in {"i386", "i686", "x86"}:
        return "x86"
    if not lowered and system.lower() == "windows":
        return "x86_64"
    return lowered or "unknown"

def _is_arm64(machine: str, system: str = "") -> bool:
    lowered = (machine or "").lower()
    if lowered in {"arm64", "aarch64", "armv8", "armv8l"}:
        return True
    if system.lower() == "windows" and lowered.startswith("arm"):
        return True
    try:
        return platform.architecture()[0] == "64bit" and "arm" in lowered
    except Exception:
        return False

def _disk_free(path: str) -> int | None:
    try:
        return shutil.disk_usage(path).free
    except Exception:
        return None

def _cpu_model(machine: str = "") -> str:
    system = platform.system()
    if system == "Windows":
        try:
            import winreg

            key = winreg.OpenKey(
                winreg.HKEY_LOCAL_MACHINE,
                r"HARDWARE\DESCRIPTION\System\CentralProcessor\0",
            )
            try:
                value, _ = winreg.QueryValueEx(key, "ProcessorNameString")
                if isinstance(value, str) and value.strip():
                    return " ".join(value.split())
            finally:
                winreg.CloseKey(key)
        except Exception:
            pass
        ident = os.environ.get("PROCESSOR_IDENTIFIER", "").strip()
        if ident:
            return ident
    elif system == "Darwin":
        try:
            proc = subprocess.run(
                ["sysctl", "-n", "machdep.cpu.brand_string"],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=3,
                check=False,
            )
            value = (proc.stdout or "").strip()
            if value:
                return value
        except Exception:
            pass
    elif system == "Linux":
        try:
            with open("/proc/cpuinfo", encoding="utf-8", errors="replace") as handle:
                for line in handle:
                    if line.lower().startswith("model name"):
                        value = line.split(":", 1)[1].strip()
                        if value:
                            return value
        except Exception:
            pass
    try:
        value = platform.processor()
        if value:
            return value
    except Exception:
        pass
    return machine or ""

def _fill_memory(snap: HardwareSnapshot) -> None:
    try:
        import ctypes

        class MEMORYSTATUSEX(ctypes.Structure):
            _fields_ = [
                ("dwLength", ctypes.c_ulong),
                ("dwMemoryLoad", ctypes.c_ulong),
                ("ullTotalPhys", ctypes.c_ulonglong),
                ("ullAvailPhys", ctypes.c_ulonglong),
                ("ullTotalPageFile", ctypes.c_ulonglong),
                ("ullAvailPageFile", ctypes.c_ulonglong),
                ("ullTotalVirtual", ctypes.c_ulonglong),
                ("ullAvailVirtual", ctypes.c_ulonglong),
                ("sullAvailExtendedVirtual", ctypes.c_ulonglong),
            ]

        stat = MEMORYSTATUSEX()
        stat.dwLength = ctypes.sizeof(MEMORYSTATUSEX)
        if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(stat)):
            snap.ram_total_bytes = int(stat.ullTotalPhys)
            snap.ram_available_bytes = int(stat.ullAvailPhys)
            return
    except Exception:
        pass
    try:
        with open("/proc/meminfo", encoding="utf-8", errors="replace") as handle:
            values: dict[str, int] = {}
            for line in handle:
                if ":" not in line:
                    continue
                key, raw = line.split(":", 1)
                parts = raw.strip().split()
                if parts and parts[0].isdigit():
                    values[key.strip()] = int(parts[0]) * 1024
            if values.get("MemTotal"):
                snap.ram_total_bytes = values["MemTotal"]
                snap.ram_available_bytes = values.get("MemAvailable") or values.get("MemFree")
                return
    except Exception:
        pass
    try:
        pages = os.sysconf("SC_PHYS_PAGES")
        page_size = os.sysconf("SC_PAGE_SIZE")
        snap.ram_total_bytes = int(pages * page_size)
    except Exception:
        snap.notes.append("RAM size unavailable")

def _fill_gpu(snap: HardwareSnapshot) -> None:
    nvidia = shutil.which("nvidia-smi")
    if nvidia:
        snap.gpus.extend(_probe_nvidia(nvidia))
    if os.name == "nt":
        snap.gpus.extend(_probe_windows_gpus())
    elif platform.system() == "Darwin":
        snap.gpus.extend(_probe_macos_gpus())
    if snap.gpus:
        best = _select_primary_gpu(snap.gpus)
        snap.gpu_name = str(best.get("name") or "")
        vendor = str(best.get("vendor") or _vendor_from_name(snap.gpu_name))
        snap.gpu_vendor = vendor
        vram = best.get("vram_bytes")
        snap.gpu_vram_bytes = int(vram) if isinstance(vram, int) and vram > 0 else None
        shared = best.get("shared_memory")
        snap.gpu_shared_memory = bool(shared) if shared is not None else None
        shared_bytes = best.get("shared_memory_bytes")
        snap.gpu_shared_memory_bytes = (
            int(shared_bytes) if isinstance(shared_bytes, int) and shared_bytes > 0 else None
        )
        if snap.gpu_vram_bytes is None and snap.gpu_shared_memory:
            snap.notes.append(
                "GPU uses shared system memory; no dedicated VRAM was reported. "
                "Model load competes with Windows and KALI for RAM."
            )
        elif snap.gpu_vram_bytes is None:
            snap.notes.append("GPU VRAM unavailable; integrated/shared memory may still exist.")
        if "adreno" in snap.gpu_name.lower() or vendor == "Qualcomm":
            snap.notes.append(
                "Qualcomm Adreno GPU detected (ARM64). It is not NVIDIA CUDA; "
                "local inference runs on CPU/shared memory."
            )

def _probe_nvidia(binary: str) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    try:
        proc = subprocess.run(
            [binary, "--query-gpu=name,memory.total", "--format=csv,noheader,nounits"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=5,
            check=False,
        )
        for line in (proc.stdout or "").splitlines():
            line = line.strip()
            if not line:
                continue
            parts = [p.strip() for p in line.split(",")]
            name = parts[0] if parts else "NVIDIA GPU"
            vram = None
            if len(parts) > 1 and parts[1]:
                try:
                    vram = int(float(parts[1]) * 1024 * 1024)
                except Exception:
                    vram = None
            out.append(
                {
                    "name": name,
                    "vram_bytes": vram,
                    "vendor": "NVIDIA",
                    "dedicated": True,
                    "shared_memory": False,
                }
            )
    except Exception:
        pass
    return out

def _probe_windows_gpus() -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    try:
        proc = subprocess.run(
            [
                "powershell",
                "-NoProfile",
                "-Command",
                "Get-CimInstance Win32_VideoController "
                "| Select-Object Name,AdapterRAM,AdapterCompatibility "
                "| ConvertTo-Json -Depth 4",
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=8,
            check=False,
        )
        raw = (proc.stdout or "").strip()
        if not raw:
            return out
        data = json.loads(raw)
        items = data if isinstance(data, list) else [data]
        for item in items:
            record = _windows_gpu_record(item)
            if record is not None:
                out.append(record)
    except Exception:
        pass
    return out

def _windows_gpu_record(item: Any) -> dict[str, Any] | None:
    """Normalize one Win32_VideoController record without trusting AdapterRAM=0."""
    if not isinstance(item, dict):
        return None
    name = str(item.get("Name") or "")
    compatibility = str(item.get("AdapterCompatibility") or "")
    vendor = _vendor_from_name(f"{name} {compatibility}")
    ram = item.get("AdapterRAM")
    # WMI AdapterRAM is capped/0 for many integrated GPUs; 0 means unknown,
    # never proof that the GPU has no shared system memory.
    adapter_bytes = int(ram) if isinstance(ram, int) and ram > 0 else None
    if adapter_bytes is not None and adapter_bytes < 0:
        adapter_bytes = None
    shared = _is_shared_gpu(name, vendor)
    dedicated = adapter_bytes if (vendor in {"NVIDIA", "AMD"} and not shared) else None
    return {
        "name": name,
        "vram_bytes": dedicated,
        "adapter_ram_bytes": adapter_bytes,
        "vendor": vendor,
        "dedicated": bool(dedicated),
        "shared_memory": shared if shared else (None if adapter_bytes is None else False),
    }

def _probe_macos_gpus() -> list[dict[str, Any]]:
    name = "Apple GPU" if _is_arm64(platform.machine()) else ""
    if not name:
        return []
    return [
        {
            "name": name,
            "vram_bytes": None,
            "vendor": "Apple",
            "dedicated": False,
            "shared_memory": True,
        }
    ]

def _select_primary_gpu(gpus: list[dict[str, Any]]) -> dict[str, Any]:
    for gpu in gpus:
        vram = gpu.get("vram_bytes")
        if isinstance(vram, int) and vram > 0:
            return gpu
    return gpus[0]

def _is_shared_gpu(name: str, vendor: str) -> bool:
    lowered = (name or "").lower()
    if vendor in {"Qualcomm", "Intel", "Apple"}:
        return True
    if any(token in lowered for token in ("adreno", "qualcomm", "uhd", "iris", "integrated", "apple")):
        return True
    if vendor == "AMD" and ("radeon graphics" in lowered or "apu" in lowered):
        return True
    return False

def _vendor_from_name(name: str) -> str:
    n = (name or "").lower()
    if "nvidia" in n:
        return "NVIDIA"
    if "amd" in n or "radeon" in n:
        return "AMD"
    if "intel" in n:
        return "Intel"
    if "apple" in n:
        return "Apple"
    if "qualcomm" in n or "adreno" in n or "snapdragon" in n:
        return "Qualcomm"
    return ""

def _fill_acceleration(snap: HardwareSnapshot) -> None:
    vendors = {str(g.get("vendor") or _vendor_from_name(str(g.get("name") or ""))) for g in snap.gpus}
    if "NVIDIA" in vendors and shutil.which("nvidia-smi") and snap.gpu_vram_bytes:
        snap.acceleration = "cuda"
        snap.acceleration_capable = True
        return
    if platform.system() == "Darwin" and snap.is_arm64:
        snap.acceleration = "metal"
        snap.acceleration_capable = True
        return
    if "AMD" in vendors:
        if platform.system() == "Linux" and shutil.which("rocminfo"):
            snap.acceleration = "rocm"
            snap.acceleration_capable = True
        else:
            snap.acceleration = "rocm-or-cpu"
            snap.acceleration_capable = False
        return
    if snap.is_windows_arm64:
        snap.acceleration = "cpu-or-unknown"
        snap.acceleration_capable = False
        if "Qualcomm" in vendors or "adreno" in snap.gpu_name.lower():
            snap.notes.append(
                "Windows ARM64: CUDA is unavailable; Ollama uses CPU inference. "
                "Keep models small enough to fit alongside Windows and KALI."
            )
        return
    snap.acceleration = "cpu-or-unknown"
    snap.acceleration_capable = False


def platform_cpu_only() -> bool:
    """True on platforms where Ollama has no hardware acceleration path."""
    import platform

    return platform.system() == "Windows" and platform.machine().lower() in {
        "arm64",
        "aarch64",
        "armv8",
        "armv8l",
    }

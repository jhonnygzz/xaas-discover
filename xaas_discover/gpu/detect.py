"""
xaas_discover.gpu.detect — Runtime GPU detection for NVIDIA and AMD.

Queries the local management tools (nvidia-smi / rocm-smi), enriches
the raw hardware data with capability profiles from xaas_discover.gpu.profiles,
and returns a structured dict ready for JSON serialisation.

Public API
----------
    probe_gpu() → dict   — always returns a safe dict, even with no GPU
"""

from __future__ import annotations

import json
from pathlib import Path
import re
import subprocess
from typing import Any

from .profiles import get_profile, get_recommendation


# ---------------------------------------------------------------------------
# NVIDIA path
# ---------------------------------------------------------------------------

# Compute capability by product name, used only when neither nvidia-smi
# (drivers before R510 have no compute_cap field) nor the CUDA driver API
# can report it.  Longest names first, so "A100" is not matched by "A10".
_CC_BY_NAME: list[tuple[str, str]] = [
    ("RTX 6000 Ada", "8.9"), ("L40", "8.9"), ("L4", "8.9"),
    ("H100", "9.0"), ("H200", "9.0"),
    ("A100", "8.0"), ("A30", "8.0"),
    ("RTX A6000", "8.6"), ("A40", "8.6"), ("A10", "8.6"),
    ("V100", "7.0"), ("Quadro RTX", "7.5"), ("T4", "7.5"),
    ("P100", "6.0"), ("P40", "6.1"), ("P4", "6.1"),
    ("M40", "5.2"), ("M60", "5.2"), ("K80", "3.7"),
]


def _cc_from_name(name: str) -> str | None:
    for key, cap in _CC_BY_NAME:
        if key.lower() in name.lower():
            return cap
    return None


def _bus_key(bus_id: str) -> str:
    """Normalize a PCI bus id: '00000000:04:00.0' and '0000:04:00.0' -> '04:00.0'."""
    return bus_id.strip().lower()[-7:]


def _cc_from_cuda_driver() -> dict[str, str]:
    """
    Ask the CUDA driver (libcuda) for each device's compute capability,
    keyed by PCI bus id.  Standard library only (ctypes); returns {} on any
    failure, e.g. no libcuda on a login node.
    """
    import ctypes
    try:
        lib = ctypes.CDLL("libcuda.so.1")
        if lib.cuInit(0) != 0:
            return {}
        n = ctypes.c_int()
        if lib.cuDeviceGetCount(ctypes.byref(n)) != 0:
            return {}
        out: dict[str, str] = {}
        for i in range(n.value):
            dev = ctypes.c_int()
            major, minor = ctypes.c_int(), ctypes.c_int()
            buf = ctypes.create_string_buffer(32)
            if (lib.cuDeviceGet(ctypes.byref(dev), i) != 0
                    or lib.cuDeviceGetAttribute(ctypes.byref(major), 75, dev) != 0
                    or lib.cuDeviceGetAttribute(ctypes.byref(minor), 76, dev) != 0
                    or lib.cuDeviceGetPCIBusId(buf, 32, dev) != 0):
                continue
            out[_bus_key(buf.value.decode())] = f"{major.value}.{minor.value}"
        return out
    except (OSError, AttributeError):
        return {}


def _nvidia_entry(idx: str, name: str, cap: str | None, mem: str,
                  driver: str, cap_source: str) -> dict[str, Any]:
    entry: dict[str, Any] = {
        "index":             int(idx),
        "name":              name,
        "vendor":            "NVIDIA",
        "compute_cap":       cap,
        "compute_cap_source": cap_source,
        "memory":            mem,
        "driver_version":    driver,
    }
    profile = get_profile(cap) if cap else None
    if profile:
        ratio = profile["fp64_fp32_ratio"]
        penalty = int(round(1.0 / ratio)) if ratio > 0 else 0
        entry.update({
            "architecture":        profile["architecture"],
            "fp64_fp32_ratio":     f"1:{penalty}",
            "fp64_fp32_ratio_f":   ratio,
            "has_tensor_cores":    profile["has_tensor_cores"],
            "tensor_core_formats": profile["tensor_core_formats"],
            "fp_recommendation":   get_recommendation("NVIDIA", cap),
        })
    else:
        entry["fp_recommendation"] = (
            f"UNKNOWN: compute cap '{cap}' not in profile table. "
            "Consult the hardware datasheet."
        )
    return entry


def _probe_nvidia() -> list[dict[str, Any]]:
    """
    Query nvidia-smi and return one capability dict per GPU.

    Drivers older than R510 (for example 470, the last for the K80) reject
    the compute_cap field.  Then the query is repeated without it and the
    compute capability comes from the CUDA driver API, or failing that
    from the product name; compute_cap_source records which.

    Raises FileNotFoundError if nvidia-smi is absent.
    Raises subprocess.CalledProcessError if nvidia-smi fails both ways.
    """
    proc = subprocess.run(
        [
            "nvidia-smi",
            "--query-gpu=index,name,compute_cap,memory.total,driver_version",
            "--format=csv,noheader",
        ],
        capture_output=True, text=True,
    )
    gpus: list[dict[str, Any]] = []
    if proc.returncode == 0:
        for line in proc.stdout.strip().splitlines():
            parts = [p.strip() for p in line.split(",")]
            if len(parts) < 5:
                continue
            gpus.append(_nvidia_entry(parts[0], parts[1], parts[2], parts[3],
                                      parts[4], "nvidia-smi"))
        return gpus

    # Older driver: no compute_cap field.
    proc = subprocess.run(
        [
            "nvidia-smi",
            "--query-gpu=index,name,pci.bus_id,memory.total,driver_version",
            "--format=csv,noheader",
        ],
        capture_output=True, text=True, check=True,
    )
    by_bus = _cc_from_cuda_driver()
    for line in proc.stdout.strip().splitlines():
        parts = [p.strip() for p in line.split(",")]
        if len(parts) < 5:
            continue
        idx, name, bus, mem, driver = parts[:5]
        cap = by_bus.get(_bus_key(bus))
        source = "cuda_driver"
        if cap is None:
            cap, source = _cc_from_name(name), "name_table"
        gpus.append(_nvidia_entry(idx, name, cap, mem, driver, source))
    return gpus


# ---------------------------------------------------------------------------
# AMD path
# ---------------------------------------------------------------------------

def _amd_arch_from_name(name: str) -> str:
    """
    Heuristic: map a ROCm product name to our AMD profile key.
    Extend as new hardware is encountered.
    """
    name_lower = name.lower()
    if any(x in name_lower for x in ("mi250", "mi210")):
        return "cdna2"
    if "mi100" in name_lower:
        return "cdna1"
    if any(x in name_lower for x in ("7900", "7800", "7700", "7600")):
        return "rdna3"
    return "unknown_amd"


# LLVM AMDGPU target names (gfx IP versions) -> profile key.  The gfx name is
# what ROCm compilers target, so it is a fact about the device, unlike the
# marketing name, which depends on the installed pci.ids database.
_GFX_TO_ARCH = {
    "gfx908": "cdna1",                       # MI100
    "gfx90a": "cdna2",                       # MI210, MI250, MI250X
    "gfx1100": "rdna3", "gfx1101": "rdna3", "gfx1102": "rdna3",
}


def _amd_arch_from_gfx(gfx: str) -> str:
    gfx = (gfx or "").strip().lower()
    return _GFX_TO_ARCH.get(gfx, f"unknown_amd({gfx})" if gfx else "unknown_amd")


def _ci_get(info: dict, *keys: str, default=None):
    """Case-insensitive dict lookup; rocm-smi versions differ in key case."""
    low = {str(k).lower(): v for k, v in info.items()}
    for k in keys:
        if k.lower() in low and low[k.lower()] not in (None, "", "N/A"):
            return low[k.lower()]
    return default


def _gfx_from_rocminfo() -> list[str]:
    """gfx names of the GPU agents, in rocminfo order; [] if unavailable."""
    try:
        proc = subprocess.run(["rocminfo"], capture_output=True, text=True, check=False)
    except (FileNotFoundError, OSError):
        return []
    if proc.returncode != 0:
        return []
    found = re.findall(r"^\s*Name:\s*(gfx[0-9a-f]+)\s*$", proc.stdout, re.MULTILINE)
    return found


_KFD_NODES = Path("/sys/class/kfd/kfd/topology/nodes")


def _gfx_from_kfd_sysfs(nodes_dir: Path = _KFD_NODES) -> list[str]:
    """
    gfx names of the GPU nodes in the amdgpu driver's KFD topology, in node
    order.  These files are world-readable, so this works for a user who is
    not in the render group (rocminfo then fails).  gfx_target_version
    encodes major*10000 + minor*100 + stepping, e.g. 90008 -> gfx908,
    90010 -> gfx90a; CPU nodes report 0 and are skipped.
    """
    out: list[str] = []
    try:
        nodes = sorted(nodes_dir.iterdir(), key=lambda p: int(p.name))
    except (OSError, ValueError):
        return out
    for node in nodes:
        try:
            props = (node / "properties").read_text()
        except OSError:
            continue
        m = re.search(r"^gfx_target_version\s+(\d+)\s*$", props, re.MULTILINE)
        if not m or int(m.group(1)) == 0:
            continue
        v = int(m.group(1))
        major, minor, step = v // 10000, (v // 100) % 100, v % 100
        out.append(f"gfx{major}{minor:x}{step:x}")
    return out


def _parse_rocm_smi_json(text: str) -> dict:
    """rocm-smi may print warnings before the JSON object; skip them."""
    i = text.find("{")
    if i < 0:
        raise ValueError("rocm-smi printed no JSON")
    return json.loads(text[i:])


def _probe_amd() -> list[dict[str, Any]]:
    """
    Query rocm-smi and return one capability dict per AMD GPU.

    The architecture comes from the gfx target name when rocm-smi or rocminfo
    reports it (``arch_source`` = "gfx_version", "kfd_sysfs" or "rocminfo"), otherwise from
    the product name (``arch_source`` = "product_name").

    Raises FileNotFoundError if rocm-smi is absent.
    """
    proc = subprocess.run(
        ["rocm-smi", "--showproductname", "--showmeminfo", "vram", "--json"],
        capture_output=True, text=True, check=True,
    )
    raw = _parse_rocm_smi_json(proc.stdout)
    cards = [k for k in raw if re.match(r"card\d+", str(k))]
    rocminfo_gfx: list[str] | None = None
    sysfs_gfx: list[str] | None = None

    gpus: list[dict[str, Any]] = []
    for pos, key in enumerate(cards):
        info = raw[key]
        name = _ci_get(info, "Card series", "Card Series", "Card model",
                       "Card Model", default="Unknown AMD GPU")
        gfx = _ci_get(info, "GFX Version", "gfx_version", default="")
        arch_source = "gfx_version"
        if not gfx:
            if sysfs_gfx is None:
                sysfs_gfx = _gfx_from_kfd_sysfs()
            if pos < len(sysfs_gfx):
                gfx, arch_source = sysfs_gfx[pos], "kfd_sysfs"
        if not gfx:
            if rocminfo_gfx is None:
                rocminfo_gfx = _gfx_from_rocminfo()
            if pos < len(rocminfo_gfx):
                gfx, arch_source = rocminfo_gfx[pos], "rocminfo"
        if gfx:
            arch_key = _amd_arch_from_gfx(gfx)
        else:
            arch_key, arch_source = _amd_arch_from_name(str(name)), "product_name"

        entry: dict[str, Any] = {
            "index":       int(re.sub(r"\D", "", key) or 0),
            "name":        name,
            "vendor":      "AMD",
            "compute_cap": arch_key,
            "gfx":         gfx or None,
            "arch_source": arch_source,
            "memory":      _ci_get(info, "VRAM Total Memory (B)", default="unknown"),
        }

        profile = get_profile(arch_key)
        if profile:
            ratio = profile["fp64_fp32_ratio"]
            penalty = int(round(1.0 / ratio)) if ratio > 0 else 1
            entry.update({
                "architecture":        profile["architecture"],
                "fp64_fp32_ratio":     f"1:{penalty}",
                "fp64_fp32_ratio_f":   ratio,
                "has_tensor_cores":    profile["has_tensor_cores"],
                "tensor_core_formats": profile["tensor_core_formats"],
                "fp_recommendation":   get_recommendation("AMD", arch_key),
            })
        else:
            entry["fp_recommendation"] = (
                f"UNKNOWN: AMD arch '{arch_key}' not in profile table."
            )

        gpus.append(entry)

    return gpus


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def probe_gpu() -> dict[str, Any]:
    """
    Detect GPU(s) on the current system.

    Tries NVIDIA first, then AMD.  Returns a report dict that is always
    safe to serialise as JSON, even if no GPU is present.
    """
    # --- NVIDIA ---
    try:
        gpus = _probe_nvidia()
        return {"status": "ok", "vendor": "NVIDIA", "gpus": gpus}
    except FileNotFoundError:
        pass
    except subprocess.CalledProcessError as exc:
        return {
            "status": "error",
            "vendor": "NVIDIA",
            "error":  f"nvidia-smi failed: {(exc.stderr or exc.stdout or '').strip()}",
        }

    # --- AMD ---
    try:
        gpus = _probe_amd()
        return {"status": "ok", "vendor": "AMD", "gpus": gpus}
    except FileNotFoundError:
        pass
    except (subprocess.CalledProcessError, json.JSONDecodeError, KeyError) as exc:
        return {
            "status": "error",
            "vendor": "AMD",
            "error":  f"rocm-smi failed: {exc}",
        }

    return {"status": "no_gpu", "note": "Neither nvidia-smi nor rocm-smi found."}

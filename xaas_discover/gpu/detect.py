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
import re
import subprocess
from typing import Any

from .profiles import get_profile, get_recommendation


# ---------------------------------------------------------------------------
# NVIDIA path
# ---------------------------------------------------------------------------

def _probe_nvidia() -> list[dict[str, Any]]:
    """
    Query nvidia-smi and return one capability dict per GPU.

    Raises FileNotFoundError if nvidia-smi is absent.
    Raises subprocess.CalledProcessError on nvidia-smi failure.
    """
    proc = subprocess.run(
        [
            "nvidia-smi",
            "--query-gpu=index,name,compute_cap,memory.total,driver_version",
            "--format=csv,noheader",
        ],
        capture_output=True, text=True, check=True,
    )

    gpus: list[dict[str, Any]] = []
    for line in proc.stdout.strip().splitlines():
        parts = [p.strip() for p in line.split(",")]
        if len(parts) < 5:
            continue
        idx, name, cap, mem, driver = parts[0], parts[1], parts[2], parts[3], parts[4]

        entry: dict[str, Any] = {
            "index":          int(idx),
            "name":           name,
            "vendor":         "NVIDIA",
            "compute_cap":    cap,
            "memory":         mem,
            "driver_version": driver,
        }

        profile = get_profile(cap)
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

        gpus.append(entry)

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


def _probe_amd() -> list[dict[str, Any]]:
    """
    Query rocm-smi and return one capability dict per AMD GPU.

    Raises FileNotFoundError if rocm-smi is absent.
    """
    proc = subprocess.run(
        ["rocm-smi", "--showproductname", "--showmeminfo", "vram", "--json"],
        capture_output=True, text=True, check=True,
    )
    raw = json.loads(proc.stdout)

    gpus: list[dict[str, Any]] = []
    for key, info in raw.items():
        if not re.match(r"card\d+", key):
            continue
        name = info.get("Card series", info.get("Card model", "Unknown AMD GPU"))
        arch_key = _amd_arch_from_name(name)

        entry: dict[str, Any] = {
            "index":       int(re.sub(r"\D", "", key) or 0),
            "name":        name,
            "vendor":      "AMD",
            "compute_cap": arch_key,
            "memory":      info.get("VRAM Total Memory (B)", "unknown"),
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
            "error":  f"nvidia-smi failed: {exc.stderr.strip()}",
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

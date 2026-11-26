"""
xaas_discover.probe — Unified deploy-time hardware specialization probe.

Assembles the full system report by calling the cpu, gpu, and mpi sub-probes
and serialises the result as JSON.

Can also be run as a module:
    python -m xaas_discover [--pretty] [--check-gpu]
"""

from __future__ import annotations

import platform
from typing import Any

from .cpu.detect import detect_cpu
from .gpu.detect import probe_gpu
from .mpi.detect import probe_mpi


# ---------------------------------------------------------------------------
# CPU probe
# ---------------------------------------------------------------------------

def probe_cpu() -> dict[str, Any]:
    """
    Detect the host CPU using llvmlite (primary) or flag-table (fallback).

    Returns a dict with LLVM target-cpu / target-features strings that
    cpu.retarget can use to rewrite XaaS IR bitcode.
    """
    try:
        info = detect_cpu()
        return {
            "status":        "ok",
            "vendor":        info.vendor,
            "model_name":    info.model_name,
            "architecture":  info.architecture,
            "llvm_cpu":      info.llvm_cpu,
            "llvm_features": info.llvm_features,
            "detection_source": info.detection_source,
            "table_cpu_crosscheck": info.table_cpu,
            "paths_agree": info.table_cpu == info.llvm_cpu,
            **({"fallback_reason": info.fallback_reason}
               if info.fallback_reason else {}),
        }
    except Exception as exc:  # pragma: no cover
        return {"status": "error", "error": str(exc)}


# probe_mpi is imported from xaas_discover.mpi.detect above and re-exported
# via __init__.py.  No wrapper needed here — generate_report() calls it directly.


# ---------------------------------------------------------------------------
# Report assembly
# ---------------------------------------------------------------------------

def generate_report() -> dict[str, Any]:
    """Assemble the full system probe report."""
    return {
        "schema_version": "1.1",
        "hostname":        platform.node(),
        "os":              f"{platform.system()} {platform.release()}",
        "python":          platform.python_version(),
        "cpu":             probe_cpu(),
        "gpu":             probe_gpu(),
        "mpi":             probe_mpi(),
    }

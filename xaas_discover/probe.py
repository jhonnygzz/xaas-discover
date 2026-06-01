"""
xaas_discover.probe — Unified deploy-time hardware specialization probe.

Assembles the full system report by calling the cpu, gpu, and mpi sub-probes
and serialises the result as JSON.

Can also be run as a module:
    python -m xaas_discover [--pretty] [--check-gpu]
"""

from __future__ import annotations

import platform
import subprocess
from typing import Any

from .cpu.detect import detect_cpu
from .gpu.detect import probe_gpu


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
        }
    except Exception as exc:  # pragma: no cover
        return {"status": "error", "error": str(exc)}


# ---------------------------------------------------------------------------
# MPI probe
# ---------------------------------------------------------------------------

def probe_mpi() -> dict[str, Any]:
    """
    Detect MPI installation on the current system.

    Returns version strings and a UCX/RDMA availability flag.
    Process-binding and fabric topology detection are future work.
    """
    result: dict[str, Any] = {}

    for mpi_bin in ("mpirun", "mpiexec", "orterun", "srun"):
        try:
            proc = subprocess.run(
                [mpi_bin, "--version"],
                capture_output=True, text=True, timeout=5,
            )
            output = (proc.stdout + proc.stderr).strip()
            version_line = next(
                (line for line in output.splitlines() if line.strip()), ""
            )
            result["implementation"] = mpi_bin
            result["version_string"] = version_line

            vl = version_line.lower()
            if "open mpi" in vl or "openmpi" in vl:
                result["flavour"] = "OpenMPI"
            elif "mpich" in vl:
                result["flavour"] = "MPICH"
            elif "mvapich" in vl:
                result["flavour"] = "MVAPICH"
            elif "intel" in vl:
                result["flavour"] = "IntelMPI"
            elif "slurm" in vl or "srun" in mpi_bin:
                result["flavour"] = "Slurm/PMIx"
            else:
                result["flavour"] = "unknown"
            break
        except FileNotFoundError:
            continue
        except subprocess.TimeoutExpired:
            continue

    if not result:
        return {
            "status": "no_mpi",
            "note":   "No MPI launcher found (mpirun/mpiexec/srun).",
        }

    result["status"] = "ok"

    try:
        import os
        result["cpu_count"] = os.cpu_count()
    except Exception:
        pass

    for ucx_bin in ("ucx_info", "ucx-info"):
        try:
            subprocess.run(
                [ucx_bin, "-v"],
                capture_output=True, check=True, timeout=5,
            )
            result["ucx_available"] = True
            break
        except (FileNotFoundError, subprocess.CalledProcessError,
                subprocess.TimeoutExpired):
            pass
    else:
        result["ucx_available"] = False

    return result


# ---------------------------------------------------------------------------
# Report assembly
# ---------------------------------------------------------------------------

def generate_report() -> dict[str, Any]:
    """Assemble the full system probe report."""
    return {
        "schema_version": "1.0",
        "hostname":        platform.node(),
        "os":              f"{platform.system()} {platform.release()}",
        "python":          platform.python_version(),
        "cpu":             probe_cpu(),
        "gpu":             probe_gpu(),
        "mpi":             probe_mpi(),
    }

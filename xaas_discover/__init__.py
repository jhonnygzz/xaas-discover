"""
xaas_discover — Deploy-time specialization discovery for XaaS IR containers.

Sub-packages
------------
    xaas_discover.cpu   — CPU ISA detection and LLVM bitcode retargeting
    xaas_discover.gpu   — GPU floating-point capability detection

Entry point
-----------
    python -m xaas_discover         # run the full system probe (JSON output)
    python -m xaas_discover --pretty
    python -m xaas_discover --check-gpu
"""

from .probe import generate_report, probe_cpu, probe_gpu, probe_mpi

__all__ = ["generate_report", "probe_cpu", "probe_gpu", "probe_mpi"]
__version__ = "0.1.0"

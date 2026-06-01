"""xaas_discover.mpi — MPI implementation detection and ABI compatibility."""

from .detect import MpiInfo, check_abi_compatibility, detect_mpi, probe_mpi

__all__ = [
    "MpiInfo",
    "detect_mpi",
    "check_abi_compatibility",
    "probe_mpi",
]

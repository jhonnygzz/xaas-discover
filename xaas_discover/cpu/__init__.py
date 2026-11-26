"""xaas_discover.cpu — CPU ISA detection and LLVM bitcode retargeting."""

from .detect import CpuInfo, detect_cpu, detect_cpu_from_flags
from .retarget import (
    retarget_bitcode,
    retarget_bitcode_file,
    retarget_ir_file,
    retarget_ir_text,
)

__all__ = [
    "CpuInfo",
    "detect_cpu",
    "detect_cpu_from_flags",
    "retarget_bitcode",
    "retarget_bitcode_file",
    "retarget_ir_file",
    "retarget_ir_text",
]

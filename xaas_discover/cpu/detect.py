"""
xaas_discover.cpu.detect — CPU detection for deploy-time specialization.

Reads /proc/cpuinfo, maps CPU flags to an LLVM target-cpu string via a
lookup table (informed by archspec's x86 microarchitecture definitions),
and optionally queries llvmlite for the authoritative host CPU name.

Primary path (current host):
    llvmlite.binding.get_host_cpu_name() + get_host_cpu_features()

Fallback path (cross-targeting or no llvmlite):
    flag-based lookup table → CPU name → feature string from table

Public API
----------
    detect_cpu()                    → CpuInfo
    detect_cpu_from_flags(...)      → CpuInfo
"""

from __future__ import annotations

import platform
from dataclasses import dataclass, field


# ---------------------------------------------------------------------------
# Lookup table: (frozenset of required /proc/cpuinfo flags, LLVM cpu name)
# Ordered most-specific → least-specific within each vendor section.
# Based on archspec's x86 microarchitecture definitions and LLVM's own list.
# ---------------------------------------------------------------------------

# Feature names here follow /proc/cpuinfo "Flags" spellings.

_INTEL_TABLE: list[tuple[frozenset[str], str]] = [
    # Granite / Sapphire Rapids — AMX tile matrix extensions
    (frozenset({"avx512f", "avx512vnni", "amx_tile"}), "sapphirerapids"),
    # Ice Lake Server — AVX-512VNNI without AMX
    (frozenset({"avx512f", "avx512vl", "avx512bw", "avx512dq", "avx512vnni"}), "icelake-server"),
    # Ice Lake Client — IFMA / VBMI
    (frozenset({"avx512f", "avx512vl", "avx512ifma"}), "icelake-client"),
    # Cascade Lake / Cooper Lake — VNNI, no AMX
    (frozenset({"avx512f", "avx512vnni"}), "cascadelake"),
    # Skylake-AVX512 (Skylake-X / Purley)
    (frozenset({"avx512f", "avx512vl", "avx512bw", "avx512dq"}), "skylake-avx512"),
    # Skylake (client) — MPX present on SKL but not BDW
    (frozenset({"avx2", "fma", "bmi", "bmi2", "mpx", "adx"}), "skylake"),
    # Broadwell — ADX but no MPX in the flag set on many kernels
    (frozenset({"avx2", "fma", "bmi", "bmi2", "adx"}), "broadwell"),
    # Haswell — AVX2 + FMA + BMI/BMI2, no ADX
    (frozenset({"avx2", "fma", "bmi", "bmi2"}), "haswell"),
    # Ivy Bridge — AVX + RDRAND
    (frozenset({"avx", "rdrnd"}), "ivybridge"),
    # Sandy Bridge — AVX only
    (frozenset({"avx"}), "sandybridge"),
    # Westmere / Nehalem — SSE4.2
    (frozenset({"sse4_2"}), "nehalem"),
    # Core 2 — SSE4.1
    (frozenset({"sse4_1"}), "core2"),
    # Baseline 64-bit
    (frozenset({"sse2"}), "x86-64"),
]

_AMD_TABLE: list[tuple[frozenset[str], str]] = [
    # Zen 4 — AVX-512F
    (frozenset({"avx512f", "avx2", "bmi", "bmi2"}), "znver4"),
    # Zen 3 — AVX2 + VAES + VPCLMULQDQ (no AVX-512)
    (frozenset({"avx2", "vaes", "vpclmulqdq", "bmi", "bmi2"}), "znver3"),
    # Zen 2 — AVX2 + RDPRU (no VAES on most kernels)
    (frozenset({"avx2", "rdpru", "bmi", "bmi2"}), "znver2"),
    # Zen 1 — AVX2 + CLZERO but no RDPRU
    (frozenset({"avx2", "clzero"}), "znver1"),
    # Excavator (Family 15h Model 60h+) — AVX2, no Zen markers
    (frozenset({"avx2", "fma4"}), "bdver4"),
    # Steamroller — AVX + FMA4
    (frozenset({"avx", "fma4", "tbm"}), "bdver3"),
    # Piledriver — AVX + FMA4 + F16C
    (frozenset({"avx", "fma4", "f16c"}), "bdver2"),
    # Bulldozer — AVX + FMA4
    (frozenset({"avx", "fma4"}), "bdver1"),
    # Barcelona / Shanghai — SSE4a
    (frozenset({"sse4a"}), "barcelona"),
    # Baseline
    (frozenset({"sse2"}), "x86-64"),
]

# ---------------------------------------------------------------------------
# Known LLVM feature strings for common target CPUs.
# Used when llvmlite is querying a *different* machine than the current host.
# For the current host, get_host_cpu_features() is authoritative.
# ---------------------------------------------------------------------------

_KNOWN_FEATURES: dict[str, str] = {
    "x86-64": "+cmov,+cx8,+fxsr,+mmx,+sse,+sse2,+x87",
    "core2": "+cmov,+cx8,+cx16,+fxsr,+mmx,+sahf,+sse,+sse2,+sse3,+ssse3,+x87",
    "nehalem": "+cmov,+cx8,+cx16,+fxsr,+mmx,+popcnt,+sahf,+sse,+sse2,+sse3,+sse4.1,+sse4.2,+ssse3,+x87",
    "sandybridge": "+avx,+cmov,+cx8,+cx16,+fxsr,+mmx,+pclmul,+popcnt,+sahf,+sse,+sse2,+sse3,+sse4.1,+sse4.2,+ssse3,+x87,+xsave,+xsaveopt",
    "ivybridge": "+avx,+cmov,+cx8,+cx16,+f16c,+fsgsbase,+fxsr,+mmx,+pclmul,+popcnt,+rdrnd,+sahf,+sse,+sse2,+sse3,+sse4.1,+sse4.2,+ssse3,+x87,+xsave,+xsaveopt",
    "haswell": "+avx,+avx2,+bmi,+bmi2,+cmov,+cx8,+cx16,+f16c,+fma,+fsgsbase,+fxsr,+invpcid,+lzcnt,+mmx,+movbe,+pclmul,+popcnt,+rdrnd,+sahf,+sse,+sse2,+sse3,+sse4.1,+sse4.2,+ssse3,+x87,+xsave,+xsaveopt",
    "broadwell": "+adx,+avx,+avx2,+bmi,+bmi2,+cmov,+cx8,+cx16,+f16c,+fma,+fsgsbase,+fxsr,+invpcid,+lzcnt,+mmx,+movbe,+pclmul,+popcnt,+prfchw,+rdrnd,+rdseed,+sahf,+sse,+sse2,+sse3,+sse4.1,+sse4.2,+ssse3,+x87,+xsave,+xsaveopt",
    "skylake": "+adx,+avx,+avx2,+bmi,+bmi2,+clflushopt,+cmov,+cx8,+cx16,+f16c,+fma,+fsgsbase,+fxsr,+invpcid,+lzcnt,+mmx,+movbe,+pclmul,+popcnt,+prfchw,+rdrnd,+rdseed,+sahf,+sse,+sse2,+sse3,+sse4.1,+sse4.2,+ssse3,+x87,+xsave,+xsavec,+xsaveopt,+xsaves",
    "skylake-avx512": "+adx,+avx,+avx2,+avx512bw,+avx512cd,+avx512dq,+avx512f,+avx512vl,+bmi,+bmi2,+clflushopt,+clwb,+cmov,+cx8,+cx16,+f16c,+fma,+fsgsbase,+fxsr,+invpcid,+lzcnt,+mmx,+movbe,+pclmul,+popcnt,+prfchw,+rdrnd,+rdseed,+sahf,+sse,+sse2,+sse3,+sse4.1,+sse4.2,+ssse3,+x87,+xsave,+xsavec,+xsaveopt,+xsaves",
    "cascadelake": "+adx,+avx,+avx2,+avx512bw,+avx512cd,+avx512dq,+avx512f,+avx512vl,+avx512vnni,+bmi,+bmi2,+clflushopt,+clwb,+cmov,+cx8,+cx16,+f16c,+fma,+fsgsbase,+fxsr,+invpcid,+lzcnt,+mmx,+movbe,+pclmul,+popcnt,+prfchw,+rdrnd,+rdseed,+sahf,+sse,+sse2,+sse3,+sse4.1,+sse4.2,+ssse3,+x87,+xsave,+xsavec,+xsaveopt,+xsaves",
    "icelake-server": "+adx,+aes,+avx,+avx2,+avx512bw,+avx512cd,+avx512dq,+avx512f,+avx512ifma,+avx512vbmi,+avx512vbmi2,+avx512vl,+avx512vnni,+avx512vpopcntdq,+bmi,+bmi2,+clflushopt,+clwb,+cmov,+cx8,+cx16,+f16c,+fma,+fsgsbase,+fxsr,+gfni,+invpcid,+lzcnt,+mmx,+movbe,+pclmul,+popcnt,+prfchw,+rdpid,+rdrnd,+rdseed,+sahf,+sha,+sse,+sse2,+sse3,+sse4.1,+sse4.2,+ssse3,+vaes,+vpclmulqdq,+x87,+xsave,+xsavec,+xsaveopt,+xsaves",
    "sapphirerapids": "+adx,+amx-bf16,+amx-int8,+amx-tile,+avx,+avx2,+avx512bf16,+avx512bw,+avx512cd,+avx512dq,+avx512f,+avx512fp16,+avx512ifma,+avx512vbmi,+avx512vbmi2,+avx512vl,+avx512vnni,+avx512vpopcntdq,+bmi,+bmi2,+clflushopt,+clwb,+cmov,+cx8,+cx16,+f16c,+fma,+fsgsbase,+fxsr,+gfni,+invpcid,+lzcnt,+mmx,+movbe,+pclmul,+popcnt,+prfchw,+rdpid,+rdrnd,+rdseed,+sahf,+serialize,+sha,+sse,+sse2,+sse3,+sse4.1,+sse4.2,+ssse3,+tsxldtrk,+uintr,+vaes,+vpclmulqdq,+x87,+xsave,+xsavec,+xsaveopt,+xsaves",
    "znver1": "+adx,+aes,+avx,+avx2,+bmi,+bmi2,+clflushopt,+clzero,+cmov,+cx8,+cx16,+f16c,+fma,+fsgsbase,+fxsr,+lzcnt,+mmx,+movbe,+mwaitx,+pclmul,+popcnt,+prfchw,+rdrnd,+rdseed,+sahf,+sse,+sse2,+sse3,+sse4.1,+sse4.2,+ssse3,+x87,+xsave,+xsavec,+xsaveopt,+xsaves",
    "znver2": "+adx,+aes,+avx,+avx2,+bmi,+bmi2,+clflushopt,+clwb,+clzero,+cmov,+cx8,+cx16,+f16c,+fma,+fsgsbase,+fxsr,+lzcnt,+mmx,+movbe,+mwaitx,+pclmul,+popcnt,+prfchw,+rdpid,+rdpru,+rdrnd,+rdseed,+sahf,+sse,+sse2,+sse3,+sse4.1,+sse4.2,+ssse3,+wbnoinvd,+x87,+xsave,+xsavec,+xsaveopt,+xsaves",
    "znver3": "+adx,+aes,+avx,+avx2,+bmi,+bmi2,+clflushopt,+clwb,+clzero,+cmov,+cx8,+cx16,+f16c,+fma,+fsgsbase,+fxsr,+invpcid,+lzcnt,+mmx,+movbe,+mwaitx,+pclmul,+pku,+popcnt,+prfchw,+rdpid,+rdpru,+rdrnd,+rdseed,+sahf,+sse,+sse2,+sse3,+sse4.1,+sse4.2,+ssse3,+vaes,+vpclmulqdq,+wbnoinvd,+x87,+xsave,+xsavec,+xsaveopt,+xsaves",
    "znver4": "+adx,+aes,+avx,+avx2,+avx512bf16,+avx512bw,+avx512cd,+avx512dq,+avx512f,+avx512ifma,+avx512vbmi,+avx512vbmi2,+avx512vl,+avx512vnni,+avx512vpopcntdq,+bmi,+bmi2,+clflushopt,+clwb,+clzero,+cmov,+cx8,+cx16,+f16c,+fma,+fsgsbase,+fxsr,+invpcid,+lzcnt,+mmx,+movbe,+mwaitx,+pclmul,+pku,+popcnt,+prfchw,+rdpid,+rdpru,+rdrnd,+rdseed,+sahf,+sse,+sse2,+sse3,+sse4.1,+sse4.2,+ssse3,+vaes,+vpclmulqdq,+wbnoinvd,+x87,+xsave,+xsavec,+xsaveopt,+xsaves",
}


# ---------------------------------------------------------------------------
# Data structures
# ---------------------------------------------------------------------------

@dataclass
class CpuInfo:
    """All the CPU information needed to retarget bitcode."""

    vendor: str = ""          # "GenuineIntel" | "AuthenticAMD" | ...
    model_name: str = ""      # e.g. "AMD EPYC 7763 64-Core Processor"
    architecture: str = ""    # e.g. "x86_64"
    proc_flags: frozenset[str] = field(default_factory=frozenset)
    llvm_cpu: str = ""        # LLVM target-cpu string, e.g. "znver3"
    llvm_features: str = ""   # LLVM target-features string, e.g. "+avx2,+bmi,..."

    def __str__(self) -> str:
        return (
            f"CpuInfo(vendor={self.vendor!r}, model={self.model_name!r}, "
            f"arch={self.architecture!r}, llvm_cpu={self.llvm_cpu!r})"
        )


# ---------------------------------------------------------------------------
# /proc/cpuinfo parsing
# ---------------------------------------------------------------------------

def _read_proc_cpuinfo(path: str = "/proc/cpuinfo") -> dict[str, str]:
    """Return a dict of the *first* processor block in /proc/cpuinfo."""
    data: dict[str, str] = {}
    with open(path) as fh:
        for line in fh:
            if not line.strip():
                break
            if ":" in line:
                key, _, value = line.partition(":")
                data[key.strip().lower()] = value.strip()
    return data


def _parse_proc_cpuinfo(path: str = "/proc/cpuinfo") -> tuple[str, str, str, frozenset[str]]:
    """
    Parse /proc/cpuinfo and return (vendor_id, model_name, architecture, flags).
    """
    info = _read_proc_cpuinfo(path)
    vendor = info.get("vendor_id", "")
    model_name = info.get("model name", "")
    raw_flags = info.get("flags", info.get("features", ""))
    flags = frozenset(raw_flags.lower().split())
    arch = platform.machine()
    return vendor, model_name, arch, flags


# ---------------------------------------------------------------------------
# Lookup-table-based CPU name resolution
# ---------------------------------------------------------------------------

def _lookup_cpu_name(vendor: str, flags: frozenset[str]) -> str:
    """
    Map CPU flags and vendor to the best matching LLVM target-cpu string.
    """
    table = _AMD_TABLE if "AuthenticAMD" in vendor else _INTEL_TABLE
    for required, cpu_name in table:
        if required <= flags:
            return cpu_name
    return "x86-64"


def _lookup_feature_string(cpu_name: str) -> str:
    """Return a known feature string for *cpu_name*, or a minimal baseline."""
    return _KNOWN_FEATURES.get(cpu_name, _KNOWN_FEATURES["x86-64"])


# ---------------------------------------------------------------------------
# llvmlite-based host detection
# ---------------------------------------------------------------------------

def _detect_via_llvmlite() -> tuple[str, str]:
    """
    Ask LLVM directly for the current host CPU name and feature string.

    Returns (cpu_name, feature_string).
    Raises ImportError if llvmlite is not installed.
    """
    import llvmlite.binding as llvm  # type: ignore[import]

    llvm.initialize_native_target()
    llvm.initialize_native_asmprinter()

    cpu_name = llvm.get_host_cpu_name()
    feats = llvm.get_host_cpu_features()
    enabled = sorted(k for k, v in feats.items() if v)
    feature_string = "+" + ",+".join(enabled) if enabled else ""
    return cpu_name, feature_string


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def detect_cpu(cpuinfo_path: str = "/proc/cpuinfo") -> CpuInfo:
    """
    Detect the current host CPU and return a populated CpuInfo.

    Strategy:
      1. Parse /proc/cpuinfo for vendor, model, flags.
      2. Try llvmlite's get_host_cpu_name / get_host_cpu_features.
      3. Fall back to the flag-based lookup table if llvmlite is unavailable.
    """
    vendor, model_name, arch, proc_flags = _parse_proc_cpuinfo(cpuinfo_path)

    try:
        llvm_cpu, llvm_features = _detect_via_llvmlite()
    except (ImportError, RuntimeError):
        llvm_cpu = _lookup_cpu_name(vendor, proc_flags)
        llvm_features = _lookup_feature_string(llvm_cpu)

    return CpuInfo(
        vendor=vendor,
        model_name=model_name,
        architecture=arch,
        proc_flags=proc_flags,
        llvm_cpu=llvm_cpu,
        llvm_features=llvm_features,
    )


def detect_cpu_from_flags(
    vendor: str,
    flags: frozenset[str],
    *,
    model_name: str = "",
    architecture: str = "x86_64",
) -> CpuInfo:
    """
    Build a CpuInfo for a remote or known CPU described only by its
    /proc/cpuinfo flags.  Uses the lookup table; does NOT call llvmlite host
    APIs.  Useful for cross-targeting.
    """
    llvm_cpu = _lookup_cpu_name(vendor, flags)
    llvm_features = _lookup_feature_string(llvm_cpu)
    return CpuInfo(
        vendor=vendor,
        model_name=model_name,
        architecture=architecture,
        proc_flags=flags,
        llvm_cpu=llvm_cpu,
        llvm_features=llvm_features,
    )

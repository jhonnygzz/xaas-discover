#!/usr/bin/env python3
"""
test_cpu_retarget.py — Smoke-test for xaas.source.cpu_retarget on LULESH bitcode.

What this tests
---------------
1. detect_cpu() reads /proc/cpuinfo and returns a valid CpuInfo with llvm_cpu
   populated.
2. The lookup-table fallback produces the correct cpu for the current host.
3. retarget_bitcode() successfully rewrites all target-cpu / target-features /
   tune-cpu attribute groups in a real LULESH BC file and the result round-trips
   through LLVM's parser without errors.
4. Every attribute group that had target-cpu before the patch has the new value
   after; no attribute group is left with the old baseline value.

Usage
-----
    python3 tests/test_cpu_retarget.py

Requires: llvmlite installed (pip install llvmlite).
"""

import re
import sys
import textwrap
from pathlib import Path

# Locate the repo root so this script can be run directly from tests/.
_REPO_ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(_REPO_ROOT))

from xaas_discover.cpu.detect import (  # noqa: E402
    CpuInfo,
    detect_cpu,
    detect_cpu_from_flags,
    _lookup_cpu_name,
)
from xaas_discover.cpu.retarget import (  # noqa: E402
    retarget_bitcode,
    _rewrite_ir_attributes,
)

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

PASS = "\033[32mPASS\033[0m"
FAIL = "\033[31mFAIL\033[0m"
_failures: list[str] = []


def check(name: str, condition: bool, detail: str = "") -> None:
    if condition:
        print(f"  {PASS}  {name}")
    else:
        msg = f"  {FAIL}  {name}" + (f": {detail}" if detail else "")
        print(msg)
        _failures.append(name)


def section(title: str) -> None:
    print(f"\n{'=' * 60}\n{title}\n{'=' * 60}")


# ---------------------------------------------------------------------------
# Test 1 — detect_cpu() on the current host
# ---------------------------------------------------------------------------

section("1. Host CPU detection via llvmlite + /proc/cpuinfo")

cpu = detect_cpu()
print(f"  Detected: {cpu}")

check("vendor non-empty", bool(cpu.vendor), f"got {cpu.vendor!r}")
check("model_name non-empty", bool(cpu.model_name))
check("architecture non-empty", bool(cpu.architecture))
check("proc_flags non-empty", len(cpu.proc_flags) > 0, f"got {len(cpu.proc_flags)} flags")
check("llvm_cpu non-empty", bool(cpu.llvm_cpu), f"got {cpu.llvm_cpu!r}")
check("llvm_features starts with +", cpu.llvm_features.startswith("+"),
      f"got {cpu.llvm_features[:40]!r}")
check("sse2 in features", "sse2" in cpu.llvm_features or "sse2" in cpu.proc_flags)

# ---------------------------------------------------------------------------
# Test 2 — Lookup table smoke-tests
# ---------------------------------------------------------------------------

section("2. Lookup table — known CPU flag sets")

_cases = [
    # (vendor, flags, expected_cpu)
    ("GenuineIntel", frozenset({"avx2", "fma", "bmi", "bmi2"}), "haswell"),
    ("GenuineIntel", frozenset({"avx2", "fma", "bmi", "bmi2", "adx"}), "broadwell"),
    ("GenuineIntel", frozenset({"avx512f", "avx512vl", "avx512bw", "avx512dq"}), "skylake-avx512"),
    ("GenuineIntel", frozenset({"avx", "rdrnd", "f16c"}), "ivybridge"),
    ("AuthenticAMD", frozenset({"avx2", "vaes", "vpclmulqdq", "bmi", "bmi2", "clzero"}), "znver3"),
    ("AuthenticAMD", frozenset({"avx2", "rdpru", "bmi", "bmi2", "clzero"}), "znver2"),
    ("AuthenticAMD", frozenset({"avx2", "clzero"}), "znver1"),
    ("AuthenticAMD", frozenset({"avx512f", "avx2", "bmi", "bmi2", "clzero"}), "znver4"),
]

for vendor, flags, expected in _cases:
    result = _lookup_cpu_name(vendor, flags)
    check(
        f"  {vendor.replace('Genuine','Intel ').replace('Authentic','')} "
        f"flags→{expected}",
        result == expected,
        f"got {result!r}",
    )

# ---------------------------------------------------------------------------
# Test 2b — Real /proc/cpuinfo spellings
# ---------------------------------------------------------------------------
# Linux prints bmi1, rdrand and avx512_vnni where LLVM says bmi, rdrnd and
# avx512vnni.  Test 2 used LLVM spellings, so it passed while every real
# Zen 2/3/4 host fell to znver1 and every real Haswell to sandybridge.
# These cases use the kernel's spellings.  Replace or extend them with
# flag lines captured from the thesis nodes (tests/fixtures/cpuinfo/).

section("2b. Lookup table — real /proc/cpuinfo flag spellings")

from pathlib import Path as _P
_FIX = _P(__file__).parent / "fixtures" / "cpuinfo"
_real_cases = []
for _f in sorted(_FIX.glob("*.flags")):
    # file name: <vendor>__<expected_llvm_cpu>__<label>.flags
    _vendor, _expected, _label = _f.stem.split("__", 2)
    _real_cases.append((_vendor, frozenset(_f.read_text().split()), _expected, _label))

check("fixture files found", len(_real_cases) > 0, f"looked in {_FIX}")
for vendor, flags, expected, label in _real_cases:
    result = _lookup_cpu_name(vendor, flags)
    check(f"  {label} -> {expected}", result == expected, f"got {result!r}")

# ---------------------------------------------------------------------------
# Test 3 — detect_cpu_from_flags cross-targeting
# ---------------------------------------------------------------------------

section("3. Cross-target: detect_cpu_from_flags")

znver3_flags = frozenset({"avx2", "vaes", "vpclmulqdq", "bmi", "bmi2", "clzero",
                           "rdpru", "wbnoinvd", "pku"})
remote = detect_cpu_from_flags("AuthenticAMD", znver3_flags, model_name="AMD EPYC 7763",
                                architecture="x86_64")
check("cross-target llvm_cpu = znver3", remote.llvm_cpu == "znver3", f"got {remote.llvm_cpu!r}")
check("cross-target features contains avx2", "avx2" in remote.llvm_features)

# ---------------------------------------------------------------------------
# Test 4 — IR text attribute rewriting (no file I/O)
# ---------------------------------------------------------------------------

section("4. _rewrite_ir_attributes — synthetic IR")

SYNTHETIC_IR = textwrap.dedent("""\
    ; ModuleID = 'test.cc'
    target triple = "x86_64-unknown-linux-gnu"

    attributes #0 = { "target-cpu"="x86-64" "target-features"="+sse2" "tune-cpu"="generic" }
    attributes #1 = { nounwind "target-cpu"="x86-64" "target-features"="+sse2" "tune-cpu"="generic" }
""")

mock_cpu = CpuInfo(
    vendor="AuthenticAMD", model_name="test", architecture="x86_64",
    proc_flags=frozenset(),
    llvm_cpu="znver3",
    llvm_features="+avx2,+bmi,+bmi2",
)

patched = _rewrite_ir_attributes(SYNTHETIC_IR, mock_cpu)
check('target-cpu rewritten to znver3', '"target-cpu"="znver3"' in patched)
check('target-features rewritten', '"target-features"="+avx2,+bmi,+bmi2"' in patched)
check('tune-cpu rewritten to znver3', '"tune-cpu"="znver3"' in patched)
check('old target-cpu gone', '"target-cpu"="x86-64"' not in patched)
check('header lines unchanged', 'target triple = "x86_64-unknown-linux-gnu"' in patched)

# ---------------------------------------------------------------------------
# Test 5 — Full round-trip on a real LULESH BC file
# ---------------------------------------------------------------------------

section("5. Full bitcode round-trip on LULESH lulesh.cc.bc")

_LULESH_BC_DIR = (
    Path("/home/cc/lulesh-builds/irs/CMakeFiles/lulesh2.0.dir/lulesh.cc.o")
)
# Pick the first subdirectory that contains a .bc file
_bc_candidates = sorted(_LULESH_BC_DIR.glob("*/0/lulesh.cc.bc"))

if not _bc_candidates:
    print("  SKIP — no LULESH BC file found at expected path")
else:
    bc_path = _bc_candidates[0]
    print(f"  Using: {bc_path}")

    original_bc = bc_path.read_bytes()

    # Disassemble original to check baseline value
    import llvmlite.binding as llvm
    llvm.initialize_native_target()
    llvm.initialize_native_asmprinter()
    orig_mod = llvm.parse_bitcode(original_bc)
    orig_ir = str(orig_mod)
    orig_cpu_values = set(
        m.group(1) for m in re.finditer(r'"target-cpu"="([^"]+)"', orig_ir)
    )
    print(f"  Original target-cpu values: {orig_cpu_values}")

    # Retarget
    new_bc = retarget_bitcode(original_bc, cpu)

    # Verify new bitcode by parsing it back
    new_mod = llvm.parse_bitcode(new_bc)
    new_ir = str(new_mod)
    new_cpu_values = set(
        m.group(1) for m in re.finditer(r'"target-cpu"="([^"]+)"', new_ir)
    )
    new_tune_values = set(
        m.group(1) for m in re.finditer(r'"tune-cpu"="([^"]+)"', new_ir)
    )
    print(f"  New target-cpu values:      {new_cpu_values}")

    check(
        "new bitcode parses without error",
        True,  # we'd have raised above if parsing failed
    )
    check(
        f"all target-cpu rewritten to {cpu.llvm_cpu}",
        new_cpu_values == {cpu.llvm_cpu},
        f"got {new_cpu_values}",
    )
    check(
        f"all tune-cpu rewritten to {cpu.llvm_cpu}",
        new_tune_values == {cpu.llvm_cpu},
        f"got {new_tune_values}",
    )
    check(
        "bitcode is non-empty",
        len(new_bc) > 1000,
        f"got {len(new_bc)} bytes",
    )
    check(
        "original value not present in new IR",
        not any(v in new_ir.split('"target-cpu"="')[1:]
                for v in orig_cpu_values - {cpu.llvm_cpu}),
    )

    # Write out a retargeted copy alongside the original for comparison
    out_path = bc_path.parent / "lulesh.cc.retargeted.bc"
    out_path.write_bytes(new_bc)
    print(f"  Written retargeted BC → {out_path}")

# ---------------------------------------------------------------------------
# Summary
# ---------------------------------------------------------------------------

section("Summary")
total = sum(1 for line in _failures) + (
    # count passed tests by looking at the sections above — simpler: just track
    0
)
if _failures:
    print(f"\n{len(_failures)} test(s) FAILED:")
    for f in _failures:
        print(f"  - {f}")
    sys.exit(1)
else:
    print("All tests passed.")
    sys.exit(0)

"""
xaas_discover.cpu.retarget — LLVM bitcode IR attribute rewriting.

Takes a CpuInfo (from xaas_discover.cpu.detect) and rewrites the
target-cpu / target-features / tune-cpu attributes in LLVM bitcode
files so the IR is specialised for the deployment host.

The round-trip goes through llvmlite's LLVM parser, which guarantees
the output is valid IR (unlike a sed-based approach).

Public API
----------
    retarget_bitcode(bc_bytes, cpu_info)              → bytes
    retarget_bitcode_file(path, cpu_info, output_path) → None
"""

from __future__ import annotations

import re
from pathlib import Path

from .detect import CpuInfo


# Regex that matches a quoted attribute value, e.g. "target-cpu"="x86-64"
_ATTR_RE = re.compile(
    r'"(target-cpu|target-features|tune-cpu)"="([^"]*)"'
)


def _rewrite_ir_attributes(ir_text: str, cpu_info: CpuInfo) -> str:
    """
    Replace every occurrence of target-cpu / target-features / tune-cpu
    in *ir_text* with values from *cpu_info*.

    Only rewrites inside function attribute groups (lines starting with
    'attributes #') to avoid touching debug metadata or other strings.
    """
    lines = ir_text.splitlines(keepends=True)
    result: list[str] = []

    for line in lines:
        if not line.lstrip().startswith("attributes #"):
            result.append(line)
            continue

        def _replace(m: re.Match) -> str:  # noqa: ANN202
            key = m.group(1)
            if key == "target-cpu":
                return f'"target-cpu"="{cpu_info.llvm_cpu}"'
            if key == "target-features":
                return f'"target-features"="{cpu_info.llvm_features}"'
            if key == "tune-cpu":
                return f'"tune-cpu"="{cpu_info.llvm_cpu}"'
            return m.group(0)  # unreachable

        result.append(_ATTR_RE.sub(_replace, line))

    return "".join(result)


def retarget_bitcode(bc_bytes: bytes, cpu_info: CpuInfo) -> bytes:
    """
    Parse *bc_bytes* as LLVM bitcode, rewrite the target-cpu /
    target-features / tune-cpu attributes using *cpu_info*, and return
    the rewritten bitcode.

    Requires llvmlite.
    """
    import llvmlite.binding as llvm  # type: ignore[import]

    llvm.initialize_native_target()
    llvm.initialize_native_asmprinter()

    mod = llvm.parse_bitcode(bc_bytes)
    ir_text = str(mod)

    patched_ir = _rewrite_ir_attributes(ir_text, cpu_info)

    patched_mod = llvm.parse_assembly(patched_ir)
    patched_mod.verify()
    return patched_mod.as_bitcode()


def retarget_bitcode_file(
    path: str | Path,
    cpu_info: CpuInfo,
    output_path: str | Path | None = None,
) -> None:
    """
    Retarget the LLVM bitcode file at *path* in-place (or write to
    *output_path* when provided).
    """
    path = Path(path)
    bc_bytes = path.read_bytes()
    new_bc = retarget_bitcode(bc_bytes, cpu_info)
    dest = Path(output_path) if output_path else path
    dest.write_bytes(new_bc)

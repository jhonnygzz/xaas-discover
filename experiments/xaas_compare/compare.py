#!/usr/bin/env python3
"""compare.py RESULT_DIR: side-by-side table of what each discovery reported."""
import json, sys
from pathlib import Path

d = Path(sys.argv[1])
try:
    x = json.loads((d / "xaas_system_info.json").read_text())
except (OSError, ValueError):
    x = {}
o = json.loads((d / "xaas_discover.json").read_text())

cpu_x = x.get("CPU Info", {}) if isinstance(x.get("CPU Info"), dict) else {}
acc = (x.get("Accelerators") or {}).get("Accelerators", {})
acc = acc if isinstance(acc, dict) else {}
mpi_x = x.get("Parallel Libraries", {})
c, g, m = o.get("cpu", {}), o.get("gpu", {}), o.get("mpi", {})

gpus = g.get("gpus", [])
rows = [
    ("CPU model", cpu_x.get("Model Name"), c.get("model_name")),
    ("CPU target for the compiler", "not reported",
     f'{c.get("llvm_cpu")} ({c.get("detection_source")})'),
    ("Vector extensions", ", ".join(cpu_x.get("Supported Vectorizations", [])) or None,
     f'{len(c.get("llvm_features", "").split(","))} LLVM features'),
    ("NVIDIA GPUs (nvidia-smi)", json.dumps(acc.get("nvidia")) if "nvidia" in acc else "none",
     "; ".join(f'{i.get("name")} cc {i.get("compute_cap")} via {i.get("compute_cap_source")}'
               for i in gpus if i.get("vendor") == "NVIDIA") or "none"),
    ("AMD GPUs", json.dumps(acc.get("amd")) if "amd" in acc else "none",
     "; ".join(f'{i.get("name")} {i.get("gfx")} via {i.get("arch_source")}'
               for i in gpus if i.get("vendor") == "AMD") or "none"),
    ("GPU listed by lspci", len(acc.get("lspci", [])), "--"),
    ("fp64:fp32 ratio", "not reported",
     ", ".join(sorted({str(i.get("fp64_fp32_ratio")) for i in gpus})) or "n/a"),
    ("MPI found", json.dumps(mpi_x)[:120],
     f'{m.get("implementation")} {m.get("version")} at {m.get("mpirun_path")}'),
    ("MPI ABI family", "not reported", m.get("abi_family")),
    ("InfiniBand devices", "not reported", ", ".join(m.get("ib_devices", [])) or "none"),
    ("Open MPI PML setting", "not reported",
     f'{m.get("ompi_pml_setting")} ({m.get("ompi_pml_source")})'),
]
w = max(len(r[0]) for r in rows)
print(f'{"fact":<{w}}  | XaaS system_discovery | xaas-discover')
for name, a, b in rows:
    print(f"{name:<{w}}  | {a} | {b}")

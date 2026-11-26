#!/usr/bin/env python3
"""retarget_ll.py IN.ll OUT.ll — rewrite IR target attributes for this host.

Prints the chosen LLVM CPU and which detection path produced it, so the
experiment log records whether LLVM or the flag-table fallback answered.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from xaas_discover.cpu import detect_cpu, retarget_ir_file  # noqa: E402

if len(sys.argv) != 3:
    sys.exit("usage: retarget_ll.py IN.ll OUT.ll")
cpu = detect_cpu()
retarget_ir_file(sys.argv[1], cpu, sys.argv[2])
print(f"target-cpu={cpu.llvm_cpu} source={cpu.detection_source} "
      f"table_crosscheck={cpu.table_cpu}")

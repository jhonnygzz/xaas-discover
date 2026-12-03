#!/usr/bin/env bash
# run_amd_probe.sh — exercise the AMD GPU detection path on real hardware (MI100 node).
# Installs Ubuntu's rocm-smi and rocminfo (no full ROCm needed), saves the raw
# tool output next to the library's answer, and runs the mocked GPU tests.
# Usage: ./experiments/gpu_amd_probe/run_amd_probe.sh
set -uo pipefail
cd "$(dirname "$0")/../.."
OUT="results/gpu_amd_probe/$(hostname -s)_$(date -u +%Y%m%dT%H%M%SZ)"
mkdir -p "$OUT/raw"
if ! command -v rocm-smi >/dev/null || ! command -v rocminfo >/dev/null; then
  sudo apt-get update -qq && sudo apt-get install -y rocm-smi rocminfo >"$OUT/raw/apt.txt" 2>&1
fi
./tools/collect_env.sh "$OUT" >/dev/null 2>&1 || echo "collect_env.sh failed (continuing)"
# The tools need the kernel driver and access to /dev/kfd and /dev/dri.
{ lsmod | grep -E '^amdgpu' || echo "amdgpu module NOT loaded"; ls -l /dev/kfd /dev/dri 2>&1; id; } >"$OUT/raw/driver.txt"
lspci -nn | grep -iE 'amd|ati' | grep -iE 'display|processing|vga|3d' >"$OUT/raw/lspci.txt" 2>&1
dpkg -l rocm-smi rocminfo 2>/dev/null | tail -2 >"$OUT/raw/versions.txt"

run() { local f=$1; shift; { echo "\$ $*"; "$@"; echo "exit=$?"; } >"$OUT/raw/$f" 2>&1; }
for n in /sys/class/kfd/kfd/topology/nodes/*/; do echo "== $n"; cat "$n/properties" 2>&1; done >"$OUT/raw/kfd_topology.txt" 2>&1
run rocm_smi_product.json  rocm-smi --showproductname --showmeminfo vram --json
run rocm_smi_product.txt   rocm-smi --showproductname
run rocminfo.txt           rocminfo
# If the tools need group membership, also try with sudo so the raw output exists.
grep -q "exit=0" "$OUT/raw/rocm_smi_product.json" || run rocm_smi_product_sudo.json sudo rocm-smi --showproductname --showmeminfo vram --json

python3 -m xaas_discover --pretty >"$OUT/xaas_probe.json" 2>"$OUT/xaas_probe.stderr"
python3 - "$OUT/xaas_probe.json" >"$OUT/summary.txt" <<'PY'
import json, sys
d = json.load(open(sys.argv[1]))
g = d.get("gpu", {})
print("gpu status:", g.get("status"), "| vendor:", g.get("vendor"), "|", g.get("error", ""))
for x in g.get("gpus", []):
    print(f'  card{x.get("index")}: {x.get("name")} | gfx={x.get("gfx")} | arch={x.get("compute_cap")} '
          f'({x.get("arch_source")}) | ratio={x.get("fp64_fp32_ratio")} | {x.get("fp_recommendation")}')
PY
python3 tests/test_gpu.py >"$OUT/test_gpu.txt" 2>&1; echo "test_gpu exit=$?" >>"$OUT/summary.txt"
cat "$OUT/summary.txt"; echo "results in $OUT"

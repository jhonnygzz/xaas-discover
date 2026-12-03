#!/usr/bin/env bash
# run_compare.sh — run XaaS's own system discovery and xaas-discover on the same node and
# record both answers side by side (thesis Chapter 6, comparison with XaaS).
#
# XaaS's discovery is downloaded at a pinned commit of the authors' public
# repository (BSD-3-Clause) into a temporary directory and run there with
# python3 -I; it is not copied into this repository.  It only reads the
# system (lscpu, lspci, nvidia-smi, rocminfo, ldconfig, module list, compiler
# --version).  Run as your normal user, as a deployment would.
#
# Usage: ./experiments/xaas_compare/run_compare.sh
set -uo pipefail
cd "$(dirname "$0")/../.."
REPO="$PWD"
XAAS_URL="https://github.com/spcl/xaas-containers.git"
XAAS_COMMIT="ff57adf07151538a47a1026406ed0222ee82519d"   # 2026-06-29
OUT="$REPO/results/xaas_compare/$(hostname -s)_$(date -u +%Y%m%dT%H%M%SZ)"
mkdir -p "$OUT"
./tools/collect_env.sh "$OUT" >/dev/null 2>&1 || echo "collect_env.sh failed (continuing)"

WORK="$(mktemp -d)"; trap 'rm -rf "$WORK"' EXIT
git clone -q "$XAAS_URL" "$WORK/xaas" && git -C "$WORK/xaas" checkout -q "$XAAS_COMMIT" \
  || { echo "FAIL: could not fetch XaaS at $XAAS_COMMIT"; exit 1; }
echo "$XAAS_URL $XAAS_COMMIT" > "$OUT/xaas_version.txt"

# XaaS writes system_info.json into its working directory.
( cd "$WORK" && timeout 300 python3 -I "$WORK/xaas/xaas/source/system_discovery.py" ) \
  > "$OUT/xaas_stdout.txt" 2>&1; echo "exit=$?" >> "$OUT/xaas_stdout.txt"
cp "$WORK/system_info.json" "$OUT/xaas_system_info.json" 2>/dev/null \
  || echo "XaaS produced no system_info.json" >> "$OUT/xaas_stdout.txt"

python3 -m xaas_discover --pretty > "$OUT/xaas_discover.json" 2> "$OUT/xaas_discover.stderr"
python3 "$REPO/experiments/xaas_compare/compare.py" "$OUT" | tee "$OUT/summary.txt"
echo "results in $OUT"

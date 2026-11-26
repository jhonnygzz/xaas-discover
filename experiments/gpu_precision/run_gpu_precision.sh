#!/usr/bin/env bash
# run_gpu_precision.sh — thesis experiment E2 (Chapter 4, GPU precision)
#
# On one NVIDIA GPU node: records the environment, builds Rodinia lava-md in
# four precision variants (fp64, fp32, ds = the thesis's partial
# double-single kernel, dsfull = full double-single with double-single-libm),
# counts SASS instructions, measures the cuBLAS GEMM fp64:fp32 ratio, times
# lava-md in a randomized interleaved order, and computes accuracy against
# fp64 on identical binary32 inputs.
#
# Usage (defaults shown):
#   ARCH=sm_52 LIBMDS_DIR=$HOME/double-single-libm-main \
#   BOXES="10 20" ROUNDS=10 REPS=5 \
#   ./experiments/gpu_precision/run_gpu_precision.sh
# Without LIBMDS_DIR the dsfull variant is skipped.
set -euo pipefail
REPO="$(cd "$(dirname "$0")/../.." && pwd)"
ARCH="${ARCH:-sm_52}"; BOXES="${BOXES:-10 20}"; ROUNDS="${ROUNDS:-10}"; REPS="${REPS:-5}"
LIBMDS_DIR="${LIBMDS_DIR:-}"
HOST="$(hostname -s)"; STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
OUT="${OUT:-$REPO/results/gpu_precision/${HOST}_${STAMP}}"
mkdir -p "$OUT/outputs"
"$REPO/tools/collect_env.sh" "$OUT" >/dev/null
GPU="$(nvidia-smi --query-gpu=name --format=csv,noheader | sed -n '1p' | tr ' ,' '__')"
LOG="$OUT/build_commands.log"; : > "$LOG"
L="$REPO/benchmarks/rodinia_lavamd"

# ---- build ---------------------------------------------------------------
VARIANTS="fp64 fp32 ds"
make -C "$L" clean >> "$LOG" 2>&1
if [ -n "$LIBMDS_DIR" ]; then
  VARIANTS="$VARIANTS dsfull"
  make -C "$L" ARCH="$ARCH" LIBMDS_DIR="$LIBMDS_DIR" all4 >> "$LOG" 2>&1
else
  make -C "$L" ARCH="$ARCH" all >> "$LOG" 2>&1
fi
nvcc -O3 -arch="$ARCH" -o "$L/build/gemm_fp64" "$REPO/benchmarks/benchmark_precision.cu" -lcublas -DUSE_DOUBLE >> "$LOG" 2>&1
nvcc -O3 -arch="$ARCH" -o "$L/build/gemm_fp32" "$REPO/benchmarks/benchmark_precision.cu" -lcublas >> "$LOG" 2>&1

# ---- SASS instruction counts (did the compiler keep the DS arithmetic?) --
echo "variant,DFMA,DADD,DMUL,FFMA,FADD,FMUL,MUFU" > "$OUT/sass_counts.csv"
for v in $VARIANTS; do
  cuobjdump -sass "$L/build/lavaMD_$v" > "$OUT/sass_$v.txt" 2>&1 || true
  printf "%s" "$v" >> "$OUT/sass_counts.csv"
  for op in DFMA DADD DMUL FFMA FADD FMUL MUFU; do
    printf ",%s" "$(grep -cE "[[:space:]]$op[ .]" "$OUT/sass_$v.txt" || true)" >> "$OUT/sass_counts.csv"
  done
  echo >> "$OUT/sass_counts.csv"
done

# ---- cuBLAS GEMM ratio ---------------------------------------------------
echo "host,gpu,precision,run,tflops" > "$OUT/gemm.csv"
for r in $(seq 1 10); do
  for p in fp32 fp64; do
    t=$("$L/build/gemm_$p" | awk '/^TFLOPS/{print $2}')
    echo "$HOST,$GPU,$p,$r,$t" >> "$OUT/gemm.csv"
  done
done

# ---- lava-md timing, interleaved -----------------------------------------
echo "host,gpu,boxes1d,variant,round,rep,kernel_ms,utc" > "$OUT/runs.csv"
for b in $BOXES; do
  for r in $(seq 1 "$ROUNDS"); do
    for v in $(printf '%s\n' $VARIANTS | shuf); do
      "$L/build/lavaMD_$v" -boxes1d "$b" -reps "$REPS" -seed 42 \
        | awk -v h="$HOST" -v g="$GPU" -v b="$b" -v v="$v" -v r="$r" -v t="$(date -u +%H:%M:%S)" \
          '/^KERNEL_MS/{split($2,a,"="); split($3,m,"="); print h","g","b","v","r","a[2]","m[2]","t}' \
          >> "$OUT/runs.csv"
    done
  done
done

# ---- accuracy on identical inputs (boxes1d=10) ----------------------------
for v in $VARIANTS; do
  "$L/build/lavaMD_$v" -boxes1d 10 -reps 1 -seed 42 -out "$OUT/outputs/${v}_b10.txt" > /dev/null
done
python3 "$REPO/experiments/gpu_precision/analyze_gpu_precision.py" "$OUT" | tee "$OUT/summary.txt"
xz -9 -T0 "$OUT"/outputs/*.txt
echo "results in $OUT"

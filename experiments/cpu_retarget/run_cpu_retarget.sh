#!/usr/bin/env bash
# run_cpu_retarget.sh — thesis experiment E1 (Chapter 4, CPU retargeting)
#
# Builds LULESH five ways from the same source and runs them in a
# randomized, interleaved order with warm-up runs:
#   A   generic IR, optimized at build time for x86-64, lowered with llc
#   A2  generic IR, optimization delayed, opt -O3 + llc for x86-64
#   B1  A's IR retargeted by xaas-discover, then llc only (no re-optimization)
#   B2  A2's IR retargeted by xaas-discover, then opt -O3 + llc
#       (optimization delayed until the target is known, as XaaS recommends)
#   C   native build: clang++ -O3 -march=native
# B1 against B2 tests whether retargeting helps only when the optimizer
# runs after the target is set.  C bounds what any retargeting can reach.
#
# Usage (defaults shown):
#   LULESH_DIR=$HOME/LULESH  ROUNDS=25  WARMUP=3 \
#   CONFIGS="1:30:100 12:60:40" \
#   ./experiments/cpu_retarget/run_cpu_retarget.sh
# CONFIGS is a list of THREADS:SIZE:ITERATIONS triples.
# Set LLVM_SUFFIX=-18 if the tools are named clang++-18, opt-18, ...
set -euo pipefail
REPO="$(cd "$(dirname "$0")/../.." && pwd)"
SFX="${LLVM_SUFFIX:-}"
CXX="clang++$SFX"; OPT="opt$SFX"; LLC="llc$SFX"; DIS="llvm-dis$SFX"
LULESH_DIR="${LULESH_DIR:-$HOME/LULESH}"
ROUNDS="${ROUNDS:-25}"; WARMUP="${WARMUP:-3}"
CONFIGS="${CONFIGS:-1:30:100 12:60:40}"
OMPFLAGS="${OMPFLAGS:--fopenmp}"
HOST="$(hostname -s)"; STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
OUT="${OUT:-$REPO/results/cpu_retarget/${HOST}_${STAMP}}"
mkdir -p "$OUT/build"
"$REPO/tools/collect_env.sh" "$OUT" >/dev/null
[ -d "$LULESH_DIR" ] || git clone --depth 1 https://github.com/LLNL/LULESH.git "$LULESH_DIR"
git -C "$LULESH_DIR" rev-parse HEAD > "$OUT/lulesh_commit.txt" 2>/dev/null || true

B="$OUT/build"; LOG="$OUT/build_commands.log"; : > "$LOG"
r() { echo "+ $*" >> "$LOG"; "$@" >> "$LOG" 2>&1; }
SRCS="lulesh lulesh-comm lulesh-viz lulesh-util lulesh-init"
CF="-DUSE_MPI=0 $OMPFLAGS -I$LULESH_DIR"
LF="--relocation-model=pic"

for n in $SRCS; do
  s="$LULESH_DIR/$n.cc"
  r $CXX -O3 -march=x86-64 $CF -emit-llvm -c "$s" -o "$B/$n.pre.bc"
  r $CXX -O3 -march=x86-64 $CF -Xclang -disable-llvm-optzns -emit-llvm -c "$s" -o "$B/$n.unopt.bc"
  r $DIS "$B/$n.pre.bc" -o "$B/$n.pre.ll"
  r $DIS "$B/$n.unopt.bc" -o "$B/$n.unopt.ll"
  r python3 "$REPO/tools/retarget_ll.py" "$B/$n.pre.ll" "$B/$n.pre.rt.ll"
  r python3 "$REPO/tools/retarget_ll.py" "$B/$n.unopt.ll" "$B/$n.unopt.rt.ll"
  r $OPT -passes=verify -disable-output "$B/$n.pre.rt.ll"
  r $OPT -passes=verify -disable-output "$B/$n.unopt.rt.ll"
  r $LLC -O3 $LF -filetype=obj "$B/$n.pre.bc" -o "$B/$n.A.o"
  r $OPT -O3 "$B/$n.unopt.bc" -o "$B/$n.A2.bc"
  r $LLC -O3 $LF -filetype=obj "$B/$n.A2.bc" -o "$B/$n.A2.o"
  r $LLC -O3 $LF -filetype=obj "$B/$n.pre.rt.ll" -o "$B/$n.B1.o"
  r $OPT -O3 "$B/$n.unopt.rt.ll" -o "$B/$n.B2.bc"
  r $LLC -O3 $LF -filetype=obj "$B/$n.B2.bc" -o "$B/$n.B2.o"
  r $CXX -O3 -march=native $CF -c "$s" -o "$B/$n.C.o"
done
VARIANTS="A A2 B1 B2 C"
for v in $VARIANTS; do
  objs=""; for n in $SRCS; do objs="$objs $B/$n.$v.o"; done
  r $CXX $OMPFLAGS $objs -o "$B/lulesh_$v" -lm
done
grep -h "target-cpu=" "$LOG" | sort -u > "$OUT/retarget_target.txt"

# Instruction mix of the main compute file: evidence of vector width.
echo "variant,xmm,ymm,zmm,fma" > "$OUT/isa_mix.csv"
for v in $VARIANTS; do
  objdump -d --no-show-raw-insn "$B/lulesh.$v.o" | awk -v v="$v" \
    '/zmm/{z++} /ymm/{y++} /xmm/{x++} /vfn?m(add|sub)/{f++}
     END{printf "%s,%d,%d,%d,%d\n",v,x+0,y+0,z+0,f+0}' >> "$OUT/isa_mix.csv"
done

# Correctness: every variant must give the same physics.
echo "variant,final_origin_energy,max_abs_diff,total_abs_diff,max_rel_diff" > "$OUT/correctness.csv"
for v in $VARIANTS; do
  o="$(OMP_NUM_THREADS=1 "$B/lulesh_$v" -s 20 -i 50)"
  e=$(echo "$o" | awk '/Final Origin Energy/{print $NF}')
  m=$(echo "$o" | awk '/MaxAbsDiff/{print $NF}')
  t=$(echo "$o" | awk '/TotalAbsDiff/{print $NF}')
  rd=$(echo "$o" | awk '/MaxRelDiff/{print $NF}')
  echo "$v,$e,$m,$t,$rd" >> "$OUT/correctness.csv"
done

# Timed runs: warm-up rounds are recorded but flagged, then ROUNDS rounds,
# each in a fresh random order of the variants.
echo "host,threads,size,iters,round,warmup,position,variant,fom_zps,elapsed_s,final_energy,utc" > "$OUT/runs.csv"
for cfg in $CONFIGS; do
  IFS=: read -r T S I <<< "$cfg"
  export OMP_NUM_THREADS="$T" OMP_PROC_BIND=close OMP_PLACES=cores
  total=$((WARMUP + ROUNDS))
  for ((k=1; k<=total; k++)); do
    w=0; [ "$k" -le "$WARMUP" ] && w=1
    pos=0
    for v in $(printf '%s\n' $VARIANTS | shuf); do
      pos=$((pos+1))
      o="$("$B/lulesh_$v" -s "$S" -i "$I")"
      fom=$(echo "$o" | awk '/FOM/{print $3}')
      el=$(echo "$o" | awk '/Elapsed time/{print $4}')
      en=$(echo "$o" | awk '/Final Origin Energy/{print $NF}')
      echo "$HOST,$T,$S,$I,$k,$w,$pos,$v,$fom,$el,$en,$(date -u +%H:%M:%S)" >> "$OUT/runs.csv"
    done
  done
done
python3 "$REPO/experiments/cpu_retarget/analyze_cpu_retarget.py" "$OUT/runs.csv" \
  | tee "$OUT/summary.txt"
echo "results in $OUT"

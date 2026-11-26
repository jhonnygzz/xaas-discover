#!/usr/bin/env bash
# run_minibude.sh — E1b: the same five builds as run_cpu_retarget.sh, on
# miniBUDE (UoB-HPC), a compute-bound, vectorizable molecular-docking
# kernel.  It is a second application next to LULESH, chosen because it is
# compute-bound, to show how large the retargeting gain can be when the code
# can use wider vectors.  Figure of merit: GFLOP/s reported by miniBUDE
# (higher is better).  miniBUDE validates every run against reference
# energies; the "valid" column must be true.
#
#   MINIBUDE_DIR=$HOME/miniBUDE ROUNDS=25 WARMUP=3 \
#   CONFIGS="1:8192 12:65536" ITERS=5 PPWI=16 \
#   ./experiments/cpu_retarget/run_minibude.sh
# CONFIGS: THREADS:POSES pairs.
set -euo pipefail
REPO="$(cd "$(dirname "$0")/../.." && pwd)"
SFX="${LLVM_SUFFIX:-}"
CXX="clang++$SFX"; OPT="opt$SFX"; LLC="llc$SFX"; DIS="llvm-dis$SFX"
MB="${MINIBUDE_DIR:-$HOME/miniBUDE}"
ROUNDS="${ROUNDS:-25}"; WARMUP="${WARMUP:-3}"; ITERS="${ITERS:-5}"; PPWI="${PPWI:-16}"
CONFIGS="${CONFIGS:-1:8192 12:65536}"
HOST="$(hostname -s)"; STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
OUT="${OUT:-$REPO/results/cpu_retarget/${HOST}_minibude_${STAMP}}"
mkdir -p "$OUT/build"
"$REPO/tools/collect_env.sh" "$OUT" >/dev/null
[ -d "$MB" ] || git clone --depth 1 https://github.com/UoB-HPC/miniBUDE.git "$MB"
git -C "$MB" rev-parse HEAD > "$OUT/minibude_commit.txt" 2>/dev/null || true

B="$OUT/build"; LOG="$OUT/build_commands.log"; : > "$LOG"
r() { echo "+ $*" >> "$LOG"; "$@" >> "$LOG" 2>&1; }
CF="-std=c++17 -fopenmp -DOMP -I$MB/src -I$MB/src/omp"
S="$MB/src/main.cpp"; LF="--relocation-model=pic"
r $CXX -O3 -march=x86-64 $CF -emit-llvm -c "$S" -o "$B/pre.bc"
r $CXX -O3 -march=x86-64 $CF -Xclang -disable-llvm-optzns -emit-llvm -c "$S" -o "$B/unopt.bc"
r $DIS "$B/pre.bc" -o "$B/pre.ll"; r $DIS "$B/unopt.bc" -o "$B/unopt.ll"
r python3 "$REPO/tools/retarget_ll.py" "$B/pre.ll" "$B/pre.rt.ll"
r python3 "$REPO/tools/retarget_ll.py" "$B/unopt.ll" "$B/unopt.rt.ll"
r $OPT -passes=verify -disable-output "$B/pre.rt.ll"
r $OPT -passes=verify -disable-output "$B/unopt.rt.ll"
r $LLC -O3 $LF -filetype=obj "$B/pre.bc" -o "$B/A.o"
r $OPT -O3 "$B/unopt.bc" -o "$B/A2.bc"; r $LLC -O3 $LF -filetype=obj "$B/A2.bc" -o "$B/A2.o"
r $LLC -O3 $LF -filetype=obj "$B/pre.rt.ll" -o "$B/B1.o"
r $OPT -O3 "$B/unopt.rt.ll" -o "$B/B2.bc"; r $LLC -O3 $LF -filetype=obj "$B/B2.bc" -o "$B/B2.o"
r $CXX -O3 -march=native $CF -c "$S" -o "$B/C.o"
VARIANTS="A A2 B1 B2 C"
for v in $VARIANTS; do r $CXX -fopenmp "$B/$v.o" -o "$B/bude_$v"; done
grep -h "target-cpu=" "$LOG" | sort -u > "$OUT/retarget_target.txt"
echo "variant,xmm,ymm,zmm,fma" > "$OUT/isa_mix.csv"
for v in $VARIANTS; do
  objdump -d --no-show-raw-insn "$B/$v.o" | awk -v v="$v" \
    '/zmm/{z++} /ymm/{y++} /xmm/{x++} /vfn?m(add|sub)/{f++}
     END{printf "%s,%d,%d,%d,%d\n",v,x+0,y+0,z+0,f+0}' >> "$OUT/isa_mix.csv"
done

# runs.csv uses the same columns as LULESH's so analyze_cpu_retarget.py works:
#   size = poses, iters = kernel iterations, fom_zps = GFLOP/s, elapsed_s = avg ms/1000
echo "host,threads,size,iters,round,warmup,position,variant,fom_zps,elapsed_s,final_energy,utc,valid,max_diff_pct" > "$OUT/runs.csv"
for cfg in $CONFIGS; do
  IFS=: read -r T P <<< "$cfg"
  export OMP_NUM_THREADS="$T" OMP_PROC_BIND=close OMP_PLACES=cores
  for ((k=1; k<=WARMUP+ROUNDS; k++)); do
    w=0; [ "$k" -le "$WARMUP" ] && w=1; pos=0
    for v in $(printf '%s\n' $VARIANTS | shuf); do
      pos=$((pos+1))
      o="$("$B/bude_$v" --deck "$MB/data/bm1" -i "$ITERS" -n "$P" -p "$PPWI")"
      gf=$(echo "$o" | awk '/gflop\/s:/{print $2; exit}')
      ms=$(echo "$o" | awk '/avg_ms:/{print $2; exit}')
      valid=$(echo "$o" | grep -o 'valid: [a-z]*' | head -1 | awk '{print $2}')
      md=$(echo "$o" | grep -o 'max_diff_%: [0-9.e+-]*' | head -1 | awk '{print $2}')
      e0=$(echo "$o" | awk '/energies:/{getline; print $2; exit}')
      echo "$HOST,$T,$P,$ITERS,$k,$w,$pos,$v,$gf,$(awk -v m="$ms" 'BEGIN{print m/1000}'),$e0,$(date -u +%H:%M:%S),$valid,$md" >> "$OUT/runs.csv"
    done
  done
done
python3 "$REPO/experiments/cpu_retarget/analyze_cpu_retarget.py" "$OUT/runs.csv" | tee "$OUT/summary.txt"
echo "invalid runs: $(awk -F, 'NR>1 && $13!="true"' "$OUT/runs.csv" | wc -l)" | tee -a "$OUT/summary.txt"
echo "results in $OUT"

#!/usr/bin/env bash
# run_mpi_single_node.sh — thesis experiment E3, single-node steps
# (Chapter 5).  Needs one InfiniBand node with Open MPI and MPICH installed
# side by side, and Apptainer for step C.
#
#   A  forward mismatch with transports forced (MPICH binary, Open MPI library)
#   B  reverse mismatch with transports forced (Open MPI binary, MPICH library)
#   C  Apptainer: MPICH image with (1) nothing bound, (2) one host .so bound,
#      (3) the host Open MPI library set bound, as a site would for a hybrid run
# Every case records the command, its output, its exit status, and the
# pre-flight check's verdict for the same binary.  Usage:
#   IBDEV=mlx5_0 ./experiments/mpi_transport/run_mpi_single_node.sh
set -uo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"; REPO="$(cd "$HERE/../.." && pwd)"
IBDEV="${IBDEV:-$("$(dirname "$0")/../../tools/ib_active_dev.sh" 2>/dev/null || echo mlx5_0)}"
HOST="$(hostname -s)"; STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
OUT="${OUT:-$REPO/results/mpi_transport/${HOST}_single_${STAMP}}"
mkdir -p "$OUT/build"
"$REPO/tools/collect_env.sh" "$OUT" >/dev/null
B="$OUT/build"
SUMMARY="$OUT/outcomes.csv"
echo "case,description,exit_status,outcome,check_compatible,check_told" > "$SUMMARY"

LIBMPI40="$(ldconfig -p | awk '/libmpi.so.40 /{print $NF; exit}')"
LIBMPICH12="$(ldconfig -p | awk '/libmpich.so.12 /{print $NF; exit}')"
echo "libmpi.so.40 = $LIBMPI40" > "$OUT/libraries.txt"
echo "libmpich.so.12 = $LIBMPICH12" >> "$OUT/libraries.txt"

mpicc.mpich   "$HERE/mpi_hello.c" -o "$B/mpi_hello_mpich"   2>&1 | tee "$OUT/build_commands.log"
mpicc.openmpi "$HERE/mpi_hello.c" -o "$B/mpi_hello_openmpi" 2>&1 | tee -a "$OUT/build_commands.log"
ldd "$B/mpi_hello_mpich" "$B/mpi_hello_openmpi" > "$OUT/ldd_binaries.txt" 2>&1

TRANSPORT=(UCX_TLS=rc,ud,dc,sm UCX_NET_DEVICES="$IBDEV:1")

outcome() {  # classify a log by exit status and text
  local rc="$1" log="$2"
  if   [ "$rc" -eq 0 ] && grep -q "allreduce sum" "$log"; then echo ran_correctly
  elif grep -qiE "signal 11|segmentation fault|SIGSEGV" "$log"; then echo segfault
  elif grep -qiE "error while loading shared libraries|cannot open shared object" "$log"; then echo loader_error
  elif grep -qiE "Invalid communicator|Invalid datatype|MPI_ERR|Fatal error in" "$log"; then echo mpi_error
  elif grep -qiE "ucx|ud_iface|rc_iface|create_qp|Invalid argument" "$log"; then echo ucx_transport_error
  else echo other_failure_rc$rc; fi
}
runcase() {  # runcase NAME "description" BINARY LOADED_LIB CONTAINER_PREFIX "K=V ..." -- command...
  # CONTAINER_PREFIX enters the launch's container with its binds; "K=V ..." are
  # the variables the launch sets.  The check resolves the loaded library itself
  # from these; LOADED_LIB is only recorded for comparison (check_told).
  local name="$1" desc="$2" bin="$3" lib="$4" pfx="$5" cenv="$6"; shift 7
  local log="$OUT/$name.log"
  { echo "\$ $*"; echo; } > "$log"
  timeout 120 "$@" >> "$log" 2>&1; local rc=$?
  echo "[exit $rc]" >> "$log"
  local verdict cargs=(--loaded "$lib")
  [ -n "$pfx" ] && cargs+=(--in "$pfx")
  for kv in $cenv; do cargs+=(--env "$kv"); done
  verdict="$(python3 "$HERE/check_binary.py" "$bin" "${cargs[@]}")"
  echo "$verdict" > "$OUT/$name.check.json"
  local comp; comp="$(python3 -c 'import json,sys;d=json.loads(sys.argv[1]);print(d["compatible"],d.get("compatible_told"),sep=",")' "$verdict")"
  echo "$name,\"$desc\",$rc,$(outcome $rc "$log"),$comp" >> "$SUMMARY"
}

# ---- A: forward mismatch, transports forced -----------------------------
runcase A1_matched_mpich "MPICH binary with its own library (control)" "$B/mpi_hello_mpich" "$LIBMPICH12" "" "" -- \
  env "${TRANSPORT[@]}" mpirun.mpich -np 2 "$B/mpi_hello_mpich"
runcase A2_forward_preload "MPICH binary, Open MPI library preloaded" "$B/mpi_hello_mpich" "$LIBMPI40" "" "LD_PRELOAD=$LIBMPI40" -- \
  env "${TRANSPORT[@]}" LD_PRELOAD="$LIBMPI40" "$B/mpi_hello_mpich"
runcase A3_forward_preload_mpirun "same under mpirun.openmpi" "$B/mpi_hello_mpich" "$LIBMPI40" "" "LD_PRELOAD=$LIBMPI40" -- \
  mpirun.openmpi -np 2 --mca pml ucx -x UCX_TLS=rc,ud,dc,sm -x UCX_NET_DEVICES="$IBDEV:1" \
  -x LD_PRELOAD="$LIBMPI40" "$B/mpi_hello_mpich"

# ---- B: reverse mismatch, transports forced -----------------------------
runcase B1_matched_openmpi "Open MPI binary with its own library (control)" "$B/mpi_hello_openmpi" "$LIBMPI40" "" "" -- \
  mpirun.openmpi -np 2 --mca pml ucx -x UCX_TLS=rc,ud,dc,sm -x UCX_NET_DEVICES="$IBDEV:1" "$B/mpi_hello_openmpi"
runcase B2_reverse_preload "Open MPI binary, MPICH library preloaded" "$B/mpi_hello_openmpi" "$LIBMPICH12" "" "LD_PRELOAD=$LIBMPICH12" -- \
  env "${TRANSPORT[@]}" LD_PRELOAD="$LIBMPICH12" "$B/mpi_hello_openmpi"
runcase B3_reverse_preload_mpirun "same under mpirun.mpich" "$B/mpi_hello_openmpi" "$LIBMPICH12" "" "LD_PRELOAD=$LIBMPICH12" -- \
  env "${TRANSPORT[@]}" mpirun.mpich -np 2 -genv LD_PRELOAD "$LIBMPICH12" "$B/mpi_hello_openmpi"

# ---- C: Apptainer ----------------------------------------------------------
# The same transports are forced inside the container (Apptainer passes the
# host environment through), so that the baseline cannot fail in UCX's
# automatic device selection: on the MI100 nodes, whose RoCE adapters are also
# visible, the unforced baseline failed creating an RC queue pair (Dec 1).
if command -v apptainer >/dev/null; then
  SIF="$B/mpich_container.sif"
  apptainer build --force "$SIF" "$HERE/mpich_container.def" > "$OUT/apptainer_build.log" 2>&1
  CPATH12="$(apptainer exec "$SIF" sh -c 'ldconfig -p | awk "/libmpich.so.12 /{print \$NF; exit}"')"
  echo "container libmpich.so.12 = $CPATH12" >> "$OUT/libraries.txt"
  apptainer exec "$SIF" cat "$CPATH12" > "$B/c_libmpich.so.12"   # the image's own library, for the check
  runcase C1_container_baseline "MPICH image, nothing bound" /opt/mpi_hello "$B/c_libmpich.so.12" "apptainer exec $SIF" "" -- \
    env "${TRANSPORT[@]}" apptainer run "$SIF"
  runcase C2_container_bind_one_so "host libmpi.so.40 bound over the image's libmpich.so.12" /opt/mpi_hello "$LIBMPI40" "apptainer exec --bind $LIBMPI40:$CPATH12 $SIF" "" -- \
    env "${TRANSPORT[@]}" apptainer exec --bind "$LIBMPI40:$CPATH12" "$SIF" /opt/mpi_hello
  # C3: the whole host Open MPI library set, as a hybrid-model site would bind it
  HM="$B/hostmpi"; mkdir -p "$HM"
  cp -L "$LIBMPI40" "$HM/libmpich.so.12"          # the name the binary asks for
  ldd "$LIBMPI40" | awk '/=> \//{print $3}' | grep -vE '/(libc|libm|libpthread|libdl|librt|ld-linux)[.-]' \
    | while read -r l; do cp -L "$l" "$HM/"; done
  ls "$HM" > "$OUT/hostmpi_contents.txt"
  OMPIDIR="$(dirname "$(readlink -f "$LIBMPI40")")"
  runcase C3_container_bind_host_mpi "host Open MPI library set bound, LD_LIBRARY_PATH set" /opt/mpi_hello "$LIBMPI40" "apptainer exec --bind $HM:/opt/hostmpi --bind $OMPIDIR:$OMPIDIR --bind /etc/openmpi:/etc/openmpi --env LD_LIBRARY_PATH=/opt/hostmpi $SIF" "" -- \
    env "${TRANSPORT[@]}" apptainer exec --bind "$HM:/opt/hostmpi" --bind "$OMPIDIR:$OMPIDIR" --bind /etc/openmpi:/etc/openmpi \
      --env LD_LIBRARY_PATH=/opt/hostmpi "$SIF" /opt/mpi_hello
else
  echo "apptainer not installed: step C skipped" > "$OUT/apptainer_skipped.txt"
fi

python3 - "$SUMMARY" <<'PY' | tee "$OUT/summary.txt"
import csv, sys
rows = list(csv.reader(open(sys.argv[1])))
w = [max(len(r[i]) for r in rows) for i in range(len(rows[0]))]
for r in rows:
    print("  ".join(c.ljust(w[i]) for i, c in enumerate(r)))
PY
echo "results in $OUT"

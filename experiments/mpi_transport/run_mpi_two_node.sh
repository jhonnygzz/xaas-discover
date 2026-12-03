#!/usr/bin/env bash
# run_mpi_two_node.sh PEER_IP — MPI experiments, two-node part (thesis Chapter 5)
#
# Run on node 1 from the repo root after setup_node.sh on both nodes and
# passwordless SSH from node 1 to node 2.  PEER_IP is node 2's address on the
# private network (the one in the hostfile, e.g. 10.52.x.y).
#
#   1  pre-flight: SSH, TCP reachability (firewall), devices, UCX, link speed
#   2  probe and ABI check on both nodes (does the fabric note fire?)
#   3  which PML/BTL each configuration really selects (verbose logs)
#   4  REPS repetitions of osu_latency and osu_bw for each configuration,
#      the configuration order rotating every repetition
#   5  summary with medians and 95% CIs (analyze_osu.py)
#
#   REPS=10 ./experiments/mpi_transport/run_mpi_two_node.sh 10.52.3.31
set -uo pipefail
PEER="${1:?usage: run_mpi_two_node.sh PEER_IP}"
HERE="$(cd "$(dirname "$0")" && pwd)"; REPO="$(cd "$HERE/../.." && pwd)"
REPS="${REPS:-10}"
SELF_IP="$(ip route get "$PEER" | awk '{for(i=1;i<=NF;i++) if($i=="src") print $(i+1); exit}')"
IFACE="$(ip route get "$PEER" | awk '{for(i=1;i<=NF;i++) if($i=="dev") print $(i+1); exit}')"
# The active InfiniBand device on each node; names can differ between nodes.
IBDEV="${IBDEV:-$("$REPO/tools/ib_active_dev.sh" 2>/dev/null)}"
PEERDEV="${PEERDEV:-$(ssh -o BatchMode=yes "$1" "$REPO/tools/ib_active_dev.sh" 2>/dev/null)}"
PEERHOST="$(ssh -o BatchMode=yes "$PEER" hostname -s 2>/dev/null || echo unreachable)"
STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
OUT="${OUT:-$REPO/results/mpi_transport/$(hostname -s)-${PEERHOST}_pair_${STAMP}}"
mkdir -p "$OUT/env_node1" "$OUT/env_node2"
LAT="$(find "$HOME/osu" -name osu_latency | head -1)"
BW="$(find "$HOME/osu" -name osu_bw | head -1)"

# ---- 1. pre-flight ---------------------------------------------------------
{
  echo "node1 $(hostname -s) $SELF_IP via $IFACE; node2 $PEERHOST $PEER"
  echo "ib device: node1 ${IBDEV:-NONE}, node2 ${PEERDEV:-NONE}"
  "$REPO/tools/ib_active_dev.sh" >/dev/null 2>/tmp/ibdev1.$$ ; sed 's/^/  node1 /' /tmp/ibdev1.$$; rm -f /tmp/ibdev1.$$
  ssh "$PEER" "$REPO/tools/ib_active_dev.sh 2>&1 >/dev/null" | sed 's/^/  node2 /'
  [ -z "$IBDEV" ] && echo "FAIL: node1 has no ACTIVE InfiniBand port (see states above; INIT means the subnet manager has not activated it)"
  [ -z "$PEERDEV" ] && echo "FAIL: node2 has no ACTIVE InfiniBand port (see states above)"
  echo "osu_latency: $LAT"; echo "osu_bw: $BW"
  [ "$PEERHOST" = unreachable ] && echo "FAIL: no passwordless SSH to $PEER"
  ssh "$PEER" test -x "$LAT" && echo "OSU present on node2" || echo "FAIL: OSU missing on node2 at $LAT"
  ssh "$PEER" "python3 -c \"import socket;s=socket.socket();s.bind(('0.0.0.0',54321));s.listen(1);s.settimeout(15);s.accept()\"" &
  sleep 2
  python3 -c "import socket;s=socket.socket();s.settimeout(5);s.connect(('$PEER',54321));print('TCP to node2 on a high port: CONNECTED')" \
    || echo "FAIL: TCP blocked; open the firewall as in Appendix A (firewall-cmd rich rule)"
  wait
  echo "link speed of $IFACE: $(cat /sys/class/net/$IFACE/speed 2>/dev/null) Mb/s"
  echo "-- all network interfaces on node1 (TCP may use any of them)"
  for i in /sys/class/net/*; do n=$(basename $i); [ "$n" = lo ] && continue
    echo "  $n $(cat $i/operstate 2>/dev/null) $(cat $i/speed 2>/dev/null || echo ?) Mb/s $(ip -4 -br addr show $n | awk '{print $3}')"; done
  ethtool "$IFACE" 2>/dev/null | grep -i speed
  [ -n "$IBDEV" ] && ibstat "$IBDEV" | grep -E "State|Rate|SM lid|Base lid|Link layer"
  echo "-- node2 ibstat"; ssh "$PEER" "ibstat | grep -E 'State|Rate|SM lid|Base lid|Link layer'"
  echo "-- UCX devices"; ucx_info -d | grep -E "Transport|Device" | sort -u
} 2>&1 | tee "$OUT/preflight.txt"
if grep -q FAIL "$OUT/preflight.txt"; then echo "pre-flight failed; fix and rerun"; exit 1; fi
printf '%s slots=1\n%s slots=1\n' "$SELF_IP" "$PEER" > "$OUT/hostfile"

# ---- 2. environment, probe and check on both nodes -------------------------
"$REPO/tools/collect_env.sh" "$OUT/env_node1" >/dev/null
ssh "$PEER" "cd $REPO && ./tools/collect_env.sh /tmp/env_node2_$STAMP >/dev/null && tar czf - -C /tmp/env_node2_$STAMP env" \
  | tar xzf - -C "$OUT/env_node2"
python3 - "$OUT/check_openmpi_container.json" <<'PY'
import json, sys
sys.path.insert(0, ".")
from xaas_discover.mpi.detect import detect_mpi, check_abi_compatibility
r = check_abi_compatibility("openmpi", detect_mpi())
json.dump(r, open(sys.argv[1], "w"), indent=2); print(r["fabric_note"])
PY

# ---- configurations ----------------------------------------------------------
UCXTLS="rc,ud,sm,self"                 # ConnectX-3 (mlx4) has no dc transport
declare -A CFG
CFG[default]=""
# One device list for both ranks: UCX warns about, and skips, a listed device
# that is absent on its node, so differing names on the two nodes still work.
NETDEVS="$IBDEV:1"; [ "$PEERDEV" != "$IBDEV" ] && NETDEVS="$IBDEV:1,$PEERDEV:1"
CFG[ucx_ib]="--mca pml ucx -x UCX_NET_DEVICES=$NETDEVS -x UCX_TLS=$UCXTLS"
CFG[ucx_auto]="--mca pml ucx"
CFG[ucx_tcp]="--mca pml ucx --mca pml_ucx_tls any -x UCX_TLS=tcp,self"
CFG[ob1_openib]="--mca pml ob1 --mca btl openib,vader,self --mca btl_openib_allow_ib 1"
ORDER=(default ucx_ib ucx_auto ucx_tcp ob1_openib)
MPIRUN=(mpirun.openmpi --hostfile "$OUT/hostfile" -np 2 --map-by node)

# ---- 3. what each configuration selects --------------------------------------
mkdir -p "$OUT/selection"
for c in "${ORDER[@]}"; do
  { echo "\$ ${MPIRUN[*]} ${CFG[$c]} --mca pml_base_verbose 10 --mca btl_base_verbose 30 $LAT -m 1:1"
    timeout 120 "${MPIRUN[@]}" ${CFG[$c]} --mca pml_base_verbose 10 --mca btl_base_verbose 30 "$LAT" -m 1:1
    echo "[exit $?]"; } > "$OUT/selection/$c.log" 2>&1
  sel="$(grep -oE "selected [a-z0-9]+ best priority|select: component [a-z0-9]+ selected|Selected pml [a-z0-9]+|pml [a-z0-9]+ selected" "$OUT/selection/$c.log" | head -1)"
  echo "$c: ${sel:-see log}" | tee -a "$OUT/selection/summary.txt"
done

# ---- 4. repetitions, rotating order ------------------------------------------
n=${#ORDER[@]}
for ((r=1; r<=REPS; r++)); do
  for ((i=0; i<n; i++)); do
    c="${ORDER[$(( (i + r - 1) % n ))]}"
    mkdir -p "$OUT/$c"
    for t in latency bw; do
      exe="$LAT"; [ "$t" = bw ] && exe="$BW"
      f="$OUT/$c/osu_${t}_rep$(printf %02d $r).log"
      echo "\$ ${MPIRUN[*]} ${CFG[$c]} $exe" > "$f"
      timeout 900 "${MPIRUN[@]}" ${CFG[$c]} "$exe" >> "$f" 2>&1
      echo "[exit $?] $(date -u +%H:%M:%S)" >> "$f"
    done
  done
  echo "repetition $r of $REPS done $(date -u +%H:%M:%S)"
done

# ---- 5. summary ----------------------------------------------------------------
python3 "$HERE/analyze_osu.py" "$OUT" | tee "$OUT/summary.txt"
echo "results in $OUT"

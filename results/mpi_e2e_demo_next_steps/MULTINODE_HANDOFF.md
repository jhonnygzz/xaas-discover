# Multi-Node MPI ABI Demo — Handoff / Reproduction Steps

Status updated 2026-10-18: items #1 (multi-node run over real IB) and #6
(inter-node IB benchmarking) have now been completed on a fresh MI100 pair.
The results and diagnostics are in `results/mpi_e2e_demo_multinode/`. This
document remains the reproduction guide and includes the additional
firewalld and UCX-PML requirements discovered during the run.

Context: this is a follow-up to `results/mpi_e2e_demo_ib_rerun2/` and
`results/mpi_e2e_demo_next_steps/`, which cover items #2-#5, #7 from the
original "possible next tests" list (already done, committed, pushed).

## Nodes used (will be gone — provision new ones with the same profile)
- `container-cpu-mi100` — 10.52.2.236 — Mellanox ConnectX-6 (`mlx5_0`)
- `container-cpu-mi100-02` — 10.52.3.36 — Mellanox ConnectX-6 (`mlx5_0`)
- Both on Chameleon Cloud (OpenStack), same IB fabric (confirmed via
  matching SM LID = 1 on `ibstat` from both nodes)
- Both Ubuntu 24.04, user `cc`

## What's already proven to work (repeat this on any fresh pair of IB nodes)

### Step 1 — Confirm IB hardware on each node
```bash
sudo apt-get update -qq
sudo apt-get install -y infiniband-diags rdma-core ibverbs-utils
ibstat
ibv_devinfo
```
Expect `State: Active`, `Physical state: LinkUp` on each. Then confirm
both nodes share a fabric:
```bash
ibstat mlx5_0 | grep -E "Base lid|SM lid"
```
Same `SM lid` on both nodes = same fabric (required for real RDMA between
them). Different `SM lid` = not connected, stop and get different nodes.

### Step 2 — Install both MPI implementations on each node
```bash
sudo apt-get install -y mpich libmpich-dev openmpi-bin libopenmpi-dev
update-alternatives --display mpirun | head -3   # confirm default launcher
```

### Step 3 — Set up passwordless SSH both directions
On node A:
```bash
ssh-keygen -t ed25519 -N "" -f ~/.ssh/id_ed25519
cat ~/.ssh/id_ed25519.pub   # copy this
```
On node B, append node A's pubkey to `~/.ssh/authorized_keys`, and vice
versa. Then verify both directions:
```bash
ssh cc@<other-node-ip> 'hostname && ibstat | head -3'
```
Also add each node to the other's `/etc/hosts` so plain hostnames resolve:
```bash
echo "<ip> <hostname>" | sudo tee -a /etc/hosts
```

### Step 4 — Build identical test binaries on both nodes, same path
```bash
mkdir -p ~/mpi_e2e_test && cd ~/mpi_e2e_test
cat > mpi_hello.c << 'EOF'
#include <mpi.h>
#include <stdio.h>
int main(int argc, char **argv) {
    MPI_Init(&argc, &argv);
    int rank, size;
    MPI_Comm_rank(MPI_COMM_WORLD, &rank);
    MPI_Comm_size(MPI_COMM_WORLD, &size);
    int val = rank, sum;
    MPI_Allreduce(&val, &sum, 1, MPI_INT, MPI_SUM, MPI_COMM_WORLD);
    printf("rank %d/%d: allreduce sum = %d\n", rank, size, sum);
    MPI_Finalize();
    return 0;
}
EOF
/usr/bin/mpicc.openmpi mpi_hello.c -o mpi_hello_openmpi
/usr/bin/mpicc.mpich   mpi_hello.c -o mpi_hello_mpich
```
Copy `mpi_hello.c` to the other node (`scp`) and run the same two build
commands there — **same path** (`~/mpi_e2e_test/`) on both nodes, since
`mpirun` with a hostfile expects the binary to exist at that path on every
host.

### Step 5 — Build the hostfile
```bash
cd ~/mpi_e2e_test
cat > hostfile_ip << 'EOF'
<node-A-ip> slots=1
<node-B-ip> slots=1
EOF
```

## THE BLOCKER — read this before re-attempting step 6

Running:
```bash
UCX_TLS=rc,ud,dc,sm UCX_NET_DEVICES=mlx5_0:1 mpirun --hostfile hostfile_ip -np 2 --map-by node \
  --mca oob_tcp_if_include enp65s0f0 --mca btl_tcp_if_include enp65s0f0 \
  -x UCX_TLS -x UCX_NET_DEVICES \
  --wdir "$PWD" "$PWD/mpi_hello_openmpi"
```
fails every time with:
```
A process or daemon was unable to complete a TCP connection
to another process:
  Local host:    container-cpu-mi100-02
  Remote host:   container-cpu-mi100
...
ORTE was unable to reliably start one or more daemons.
```
(full output in `cross_node_matched.log` in this folder)

**Root cause, confirmed on the replacement pair:**
- SSH (port 22) between the two nodes works fine.
- A raw TCP connection on an arbitrary port (tested with a Python
  socket listen/connect on port 54321) fails with `[Errno 113] No route
  to host`.
- The OpenStack ingress rule was present, but `firewalld` was active on
  both hosts and allowed only SSH. `iptables -L -n` showed empty rules,
  because the filtering was in nftables managed by firewalld.
- After adding the security-group rule and peer-specific firewalld rules,
  arbitrary TCP probes succeeded in both directions. OpenMPI's ORTE
  runtime needs a TCP control channel between launcher and remote daemon
  on dynamic/ephemeral ports (not just SSH), regardless of MPI data
  transport.

**Fix needed before continuing (this is the first thing to do on fresh nodes):**
Open TCP between the two nodes' private IPs in the Chameleon/OpenStack
security group attached to both instances:
- GUI: Chameleon dashboard → Project → Network → Security Groups → find
  the group used by both instances → add an **ingress** rule: Protocol
  TCP, Port range `1024-65535`, Remote CIDR covering both node IPs (or the
  whole subnet, e.g. `10.52.0.0/22`). Do this on whichever group(s) each
  instance uses — OpenStack security group rules are evaluated per
  instance for inbound traffic, so if the two nodes use different groups,
  both need the rule.
- CLI (requires your own `openrc`/`clouds.yaml` credentials — not
  available on these nodes):
  ```bash
  source ~/openrc.sh   # or: export OS_CLOUD=<your-cloud-name>
  openstack security group list
  openstack security group rule create --protocol tcp --dst-port 1024:65535 \
    --remote-ip <node-A-ip>/32 <security-group-name>
  openstack security group rule create --protocol tcp --dst-port 1024:65535 \
    --remote-ip <node-B-ip>/32 <security-group-name>
  ```

Also inspect the host firewall on **both** nodes; an empty `iptables`
listing does not rule out nftables/firewalld filtering:
```bash
sudo firewall-cmd --zone=public --list-all
```
If firewalld is active and the peer range is not allowed, add a persistent
rule restricted to the other node's private IP on each host:
```bash
sudo firewall-cmd --permanent --zone=public \
  --add-rich-rule='rule family="ipv4" source address="<peer-ip>/32" port port="1024-65535" protocol="tcp" accept'
sudo firewall-cmd --reload
```

Verify the fix worked before retrying `mpirun`:
```bash
# on node B, listen on an arbitrary port
python3 -c "import socket; s=socket.socket(); s.bind(('0.0.0.0',54321)); s.listen(1); s.accept()"
# on node A, in another shell
python3 -c "import socket; s=socket.socket(); s.settimeout(4); s.connect(('<node-B-ip>',54321)); print('CONNECTED')"
```
If that prints `CONNECTED` instead of `No route to host`, the security
group fix worked and `mpirun` should get past the ORTE daemon-launch step.

## Step 6 — Once TCP is open: re-run the cross-node matched test

Force OpenMPI's UCX PML. Setting UCX environment variables alone is
insufficient: OpenMPI 4.1.6 selected its `ob1` PML by default on the
tested pair, which used TCP.
```bash
cd ~/mpi_e2e_test
UCX_TLS=rc,ud,dc,sm UCX_NET_DEVICES=mlx5_0:1 mpirun --hostfile hostfile_ip -np 2 --map-by node \
  --mca pml ucx --mca oob_tcp_if_include enp65s0f0 \
  -x UCX_TLS -x UCX_NET_DEVICES \
  --wdir "$PWD" "$PWD/mpi_hello_openmpi" 2>&1 | tee cross_node_matched.log
```
(replace `enp65s0f0` with whatever interface name carries each node's
private IP — check with `ip -4 addr show | grep -B2 "inet <private-ip>"`)

Expect both ranks to print `rank X/2: allreduce sum = 1` — this is item
#1, completed.

## Step 7 — Item #1 continued: reproduce the ABI mismatch cross-node
Same idea as the single-node demo, but across the hostfile:
```bash
mpirun --hostfile hostfile_ip -np 2 --map-by node \
  --mca oob_tcp_if_include enp65s0f0 --mca btl_tcp_if_include enp65s0f0 \
  --wdir "$PWD" "$PWD/mpi_hello_mpich" 2>&1 | tee cross_node_mismatch.log
```
Record whether the crash signature differs from the single-node version
(`results/mpi_e2e_demo_ib_rerun2/crash_without_check.log`).

Then confirm the pre-flight gate still blocks it (it should — the check
only runs `ldd` + `detect_mpi()` locally on the launching node, it doesn't
need the cross-node launch to succeed or fail):
```bash
python3 ~/mpi_e2e_test/preflight_launch.py ~/mpi_e2e_test/mpi_hello_mpich 2
```

## Step 8 — Item #6: inter-node IB bandwidth/latency baseline
`osu-micro-benchmarks` isn't in the default Ubuntu repos — build from
source:
```bash
cd ~
wget https://mvapich.cse.ohio-state.edu/download/mvapich/osu-micro-benchmarks-7.4.tar.gz
tar xzf osu-micro-benchmarks-7.4.tar.gz
cd osu-micro-benchmarks-7.4
./configure CC=/usr/bin/mpicc.openmpi CXX=/usr/bin/mpicxx.openmpi --enable-cuda=no
make -j4
# binaries land under c/mpi/pt2pt/standard/osu_bw and osu_latency
```
Copy the built benchmark dir to the other node (same path), then run
across both nodes the same way as Step 6, explicitly selecting UCX and
swapping in `osu_latency` / `osu_bw`:
```bash
UCX_TLS=rc,ud,dc,sm UCX_NET_DEVICES=mlx5_0:1 mpirun --hostfile hostfile_ip -np 2 --map-by node \
  --mca pml ucx --mca oob_tcp_if_include enp65s0f0 \
  -x UCX_TLS -x UCX_NET_DEVICES \
  --wdir "$HOME/osu-micro-benchmarks-7.4" \
  "$HOME/osu-micro-benchmarks-7.4/c/mpi/pt2pt/standard/osu_latency"
```
Save the output — that's the real inter-node IB baseline referenced in
the project's performance tracking (see root `README.md`'s empirical
results table).

## Results from the October 2026 MI100 pair

Both nodes had active `mlx5_0` InfiniBand ports on SM LID 1. Inter-node
TCP initially failed even after the OpenStack ingress rule was added:
`firewalld` was also active on both nodes and only allowed SSH. Adding
peer-specific firewalld rules for TCP 1024-65535 made the raw socket probe
pass in both directions.

The matched OpenMPI allreduce passed with UCX forced. The MPICH-linked
binary launched under OpenMPI failed during `MPI_Init` with UCX queue-pair
creation errors; the local preflight check blocked it before launch.
OSU 7.4 with `--mca pml ucx`, `UCX_TLS=rc,ud,dc,sm`, and
`UCX_NET_DEVICES=mlx5_0:1` measured 1.57 us average one-byte latency and
11,236.16 MB/s at 2 MiB. The default-PML TCP run is retained separately
for comparison and is not the InfiniBand baseline.

Detailed logs and per-node diagnostics are in
`results/mpi_e2e_demo_multinode/`.

## Artifacts already in this folder
- `cross_node_matched.log` — the ORTE/TCP failure, for reference (this is
  the error you should NOT see once the security-group fix is applied)
- `hostfile_ip` — the hostfile format used
- SSH public keys for the two now-expiring nodes (kept for reference only
  — generate fresh ones for new nodes, these won't be relevant anymore)

## Quick checklist for picking this back up
- [x] Provision 2 nodes with active IB (confirm via `ibstat`, same SM LID)
- [x] Open TCP 1024-65535 between their private IPs in the security group
      and add peer-scoped host firewall rules
- [x] Verify with raw Python socket probes in both directions
- [x] Steps 1-5 (hardware/MPI/SSH/binaries/hostfile)
- [x] Step 6 — matched binary cross-node run
- [x] Step 7 — mismatched binary cross-node run + pre-flight gate check
- [x] Step 8 — osu_bw/osu_latency baseline with UCX explicitly selected
- [x] Commit results under `results/mpi_e2e_demo_multinode/`

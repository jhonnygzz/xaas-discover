# MPI experiments

Thesis Chapter 5.  Two parts: mismatch cases on one InfiniBand node, and
transport measurements between two nodes.

## Single-node part: ABI mismatch and Apptainer

What happens when a binary runs against the other MPI family's library, in
both directions, with the transport problem removed, and what happens when
a site binds one host library or the whole host MPI library set into a
container.  For each launch, the pre-flight check's verdict is recorded next
to the outcome.

```bash
git clone https://github.com/jhonnygzz/xaas-discover && cd xaas-discover
sudo apt-get update
sudo apt-get install -y openmpi-bin libopenmpi-dev mpich libmpich-dev
sudo add-apt-repository -y ppa:apptainer/ppa && sudo apt-get update && sudo apt-get install -y apptainer
./tools/ib_active_dev.sh                     # the active InfiniBand device, e.g. mlx5_0
./experiments/mpi_transport/run_mpi_single_node.sh    # or IBDEV=<device> to choose one
```

About 5 minutes.  Output: `results/mpi_transport/<host>_single_<timestamp>/`
with one log per case (first line = exact command), `<case>.check.json`
(the pre-flight verdict for that launch), `outcomes.csv` and `summary.txt`.

| Case | What runs | Loaded MPI library |
|---|---|---|
| A1 | MPICH binary under `mpirun.mpich` (control) | MPICH |
| A2, A3 | MPICH binary with Open MPI's library preloaded, transports forced | Open MPI |
| B1 | Open MPI binary under `mpirun.openmpi` with UCX (control) | Open MPI |
| B2, B3 | Open MPI binary with MPICH's library preloaded, transports forced | MPICH |
| C1 | MPICH Apptainer image, nothing bound (control) | MPICH (image) |
| C2 | host `libmpi.so.40` bound over the image's `libmpich.so.12` | Open MPI |
| C3 | host Open MPI library set bound at `/opt/hostmpi`, `LD_LIBRARY_PATH` set | Open MPI |

`check_binary.py` runs the check twice for every launch: once resolving the
loaded library itself through the dynamic loader, in the launch's environment
(column `check_compatible`), and once told the family of the library the
launch loads (column `check_told`).  Expected: the controls run and are judged
compatible; every mismatch is judged incompatible before launch, whatever its
runtime outcome.

## Two-node part: transport selection

OSU latency and bandwidth between two InfiniBand nodes under five Open MPI
configurations, with 10 repetitions each, recording which transport each
configuration really selects.  The thesis ran it on two Haswell nodes with
ConnectX-3 adapters.

**On both nodes** (same path on both):

```bash
git clone https://github.com/jhonnygzz/xaas-discover ~/xaas-discover
cd ~/xaas-discover && ./experiments/mpi_transport/setup_node.sh
ip -4 addr | grep 10\.     # note each node's private address
```

**Passwordless SSH node 1 -> node 2** (and node 1 to itself):

```bash
# on node 1
ssh-keygen -t ed25519 -N "" -f ~/.ssh/id_ed25519 <<< y
cat ~/.ssh/id_ed25519.pub        # append this line to ~/.ssh/authorized_keys on node 2 AND node 1
ssh <node2-ip> hostname          # must print node 2's name with no password prompt
```

**Firewall** (thesis Appendix A; on each node, with the other node's address):

```bash
sudo firewall-cmd --permanent --zone=public \
  --add-rich-rule='rule family="ipv4" source address="<peer-ip>/32" port port="1024-65535" protocol="tcp" accept'
sudo firewall-cmd --reload       # skip both lines if firewalld is not installed
```

**Run on node 1** (the pre-flight stops with a FAIL line if SSH, OSU, TCP, or
either InfiniBand port is not ready; each node's device is found with
`tools/ib_active_dev.sh`):

```bash
cd ~/xaas-discover
REPS=10 ./experiments/mpi_transport/run_mpi_two_node.sh <node2-ip>
```

About 2 to 3 hours, mostly the TCP configurations.  Run it inside `tmux`
so a dropped SSH session does not stop it.  Configurations:

| Name | mpirun flags | Shows |
|---|---|---|
| `default` | none | what a user gets (Debian excludes UCX and openib) |
| `ucx_ib` | `--mca pml ucx -x UCX_NET_DEVICES=mlx4_0:1 -x UCX_TLS=rc,ud,sm,self` | the fabric through UCX |
| `ucx_auto` | `--mca pml ucx` | whether lifting the exclusion alone is enough |
| `ucx_tcp` | `--mca pml ucx --mca pml_ucx_tls any -x UCX_TLS=tcp,self` | UCX held fixed, link changed |
| `ob1_openib` | `--mca pml ob1 --mca btl openib,vader,self --mca btl_openib_allow_ib 1` | the older verbs path that ConnectX-3 clusters used |

Output in `results/mpi_transport/<node1>-<node2>_pair_<timestamp>/`:
`preflight.txt`, `env_node1/`, `env_node2/`, `check_openmpi_container.json`,
`selection/` (verbose logs of what each configuration selected), one folder
per configuration with every repetition's log, `summary.txt`,
`SUMMARY_TABLE.csv`.

The `ucx_tcp` selection override permits Open MPI to select its UCX PML when
`UCX_TLS` excludes the InfiniBand transports in Open MPI's default filter.
It does not change `UCX_TLS=tcp,self` or the other configurations.

The single-node part can then be run on one of the two nodes, which repeats
the mismatch and Apptainer cases on the second adapter generation.

An InfiniBand port in state `INIT` has not been activated by the subnet
manager, and no InfiniBand traffic can pass; `tools/ib_active_dev.sh` lists
every device's state.

## Analysis

`analyze_osu.py RESULT_DIR` recomputes `summary.txt` and `SUMMARY_TABLE.csv`
for a two-node run from the raw logs.

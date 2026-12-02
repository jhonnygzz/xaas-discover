# Thesis experiments

Each experiment writes to `results/<experiment>/<host>_<UTC timestamp>/`
and starts by running `tools/collect_env.sh`, so every result directory
carries the hardware and software state it was measured on.

## Layout of one result directory

```
results/<experiment>/<host>_<YYYYMMDDTHHMMSSZ>/
  env/                 output of tools/collect_env.sh (lscpu, flags, compilers,
                       GPU, MPI, UCX, fabric, link speeds, probe JSON, repo commit)
  build_commands.log   every build command, in order, with its output
  build/               binaries and IR (git-ignored)
  runs.csv             one row per timed run (raw data; never edited by hand)
  correctness.csv      the check that every variant computes the same answer
  summary.txt          output of the analysis script
  SUMMARY_TABLE.csv    the numbers the thesis tables and figures use
```

Rules: commit a result directory right after the run (Chameleon leases are
wiped); do not edit `runs.csv`; warm-up runs stay in the file, flagged
`warmup=1`, and the analysis drops them.

## Index

| ID | Thesis section | Script | Hardware |
|---|---|---|---|
| E1 | 4.1 CPU retargeting | `cpu_retarget/run_cpu_retarget.sh` | Skylake (Xeon Gold 6126), Haswell IB node, plus one AMD Zen node |
| E2 | 4.2 GPU precision break-even | `gpu_precision/run_gpu_precision.sh` | K80, M40, A100 (Perlmutter) |
| E3 | 5.3-5.6 MPI mismatch, Apptainer, transport | `mpi_transport/run_mpi_single_node.sh`, `run_mpi_two_node.sh` | one InfiniBand node; two Haswell ConnectX-3 nodes for OSU repeats |
| E4 | 4.4 GPU detection (AMD path) | `gpu_amd_probe/run_amd_probe.sh` | MI100 node |
| E5 | 2 / 6 XaaS discovery vs. xaas-discover | `xaas_compare/run_compare.sh` | every node still leased |

## Node runbooks (from Nov 30)

Run steps on one node **in the order given**: an MPI or GPU step and a CPU
timing step must never overlap on the same node.  Different nodes can run at
the same time.  Every node: fresh clone (history was rewritten), then install
the commit hook from `cpu_retarget/README.md` ("Push") before the first commit.

**CPU setup** (needed before any E1/E1b step on a fresh node):

```bash
sudo apt-get update && sudo apt-get install -y clang llvm libomp-dev python3-venv git numactl
python3 -m venv ~/venv && . ~/venv/bin/activate && pip install llvmlite
python3 -m xaas_discover --pretty | grep detection_source   # must say "llvm"
```

### Haswell pair (two ConnectX-3 nodes), about 3.5 hours

1. Both nodes: `./experiments/mpi_transport/setup_node.sh`, SSH key, firewall
   (see `mpi_transport/README.md`, "Two-node runs").
2. Node 1, in `tmux`: `REPS=10 ./experiments/mpi_transport/run_mpi_two_node.sh <node2-ip>`
   (2 to 3 hours; both nodes stay otherwise idle).  Push.
3. Node 1: `IBDEV=mlx4_0 ./experiments/mpi_transport/run_mpi_single_node.sh` (5 min).  Push.
4. Node 2 (after step 2 finishes): CPU setup, then
   `ROUNDS=25 WARMUP=3 CONFIGS="1:8192 12:65536" ./experiments/cpu_retarget/run_minibude.sh`
   (15 min).  Push.  This gives miniBUDE on the Haswell, next to its LULESH run.

### New MI100 node (EPYC 7763, MI100, ConnectX-6), about 1 hour

1. MPI packages and Apptainer as in `mpi_transport/README.md` (single-node
   section), then `ibv_devices` and
   `IBDEV=<device, e.g. mlx5_0> ./experiments/mpi_transport/run_mpi_single_node.sh` (5 min).
   Push.  This replaces the single-node results lost with the old node.
2. `./experiments/gpu_amd_probe/run_amd_probe.sh` (5 min): the first test of the
   AMD GPU path on hardware.  It installs Ubuntu's `rocm-smi` and `rocminfo`
   only (no full ROCm).  Push the directory even if the probe fails: the raw
   tool output is what is needed to fix the parser.
3. CPU setup, then
   `ROUNDS=25 WARMUP=3 CONFIGS="1:8192 64:65536" ./experiments/cpu_retarget/run_minibude.sh`
   (15 min).  Push.  miniBUDE on Zen 3, next to its LULESH run.

### MI100 pair (the new MI100 plus the first one, ConnectX-6), about 3 hours

The same two-node E3 run as the Haswell pair, on the adapter generation the
first Chapter 5 measurement used.  Same five configurations and the same
`UCX_TLS=rc,ud,sm,self`, so the two adapters are compared like for like.

1. New MI100, now (does not disturb the first MI100's runs): fresh clone,
   commit hook, `./experiments/mpi_transport/setup_node.sh`.
2. SSH key and firewall between the two MI100s, as in `mpi_transport/README.md`.
3. Start only when the first MI100 has finished its three steps above (nothing
   else running on either MI100).  Check whether the MI100s share an
   InfiniBand subnet with the Haswell pair: run `sudo sminfo` on one node of
   each pair.  Different `sm guid` values mean separate fabrics, so the pairs may
   run at the same time; the same `sm guid` means wait until the Haswell
   two-node step has finished.
3b. New MI100, after `setup_node.sh` and **before** step 4 (about 10 min, one node,
   nothing else running): CPU setup is not needed.  Run
   `IBDEV=<mlx5 device> ./experiments/mpi_transport/run_mpi_single_node.sh`
   and `./experiments/gpu_amd_probe/run_amd_probe.sh`, then push.  The
   single-node script now lets the check find the loaded library itself
   (column `check_compatible`) and keeps the told verdict as `check_told`; the
   AMD probe now reads the GPU's gfx target from the driver's sysfs files.
3c. Before step 4, on **each** MI100: `./tools/ib_active_dev.sh`.  It must print a
   device name (it lists every RDMA device's link layer and port state).  If a
   node prints nothing and shows its InfiniBand port as `INIT`, the subnet
   manager has not activated it: wait 5 minutes and check again; if it is still
   `INIT`, reboot that node (`sudo reboot`, about 10 minutes on bare metal) and
   check again; if it is still `INIT` after the reboot, open a Chameleon help
   desk ticket with the `ibstat` output.  The two-node script now finds each
   node's device by itself, so different names (`mlx5_0`, `ibp161s0`) are fine,
   and its pre-flight stops with a clear message if either port is not ACTIVE.
4. On the first MI100, in `tmux`:
   `REPS=10 ./experiments/mpi_transport/run_mpi_two_node.sh <new-mi100-ip>`.  Push.

### Push, every time

```bash
git add results/<experiment>/<dir>
git commit -m "<experiment> on $(hostname -s)"
git log -1 --format='%an <%ae>%n%B'   # author jhonnygzz; no Co-authored-by line
git pull --rebase origin main && git push origin main
```

Never `-c user.name=Copilot`, and no AI co-author trailer of any kind.  If an
agent runs these steps, give it this paragraph first.

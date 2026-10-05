# MPI ABI Pre-flight Demo — Second Real InfiniBand Node Rerun

Follow-up to `results/mpi_e2e_demo_ib_rerun/FINDINGS.md`.
Run on host `container-cpu-mi100`.

## Step 0 — IB hardware confirmed
`ibstat` / `ibv_devinfo` show a real, active IB device:
- HCA: `mlx5_0` (MT4123, ConnectX-6), firmware 20.28.4512
- Port 1: `State: Active`, `Physical state: LinkUp`, rate 100, link layer InfiniBand
- Two additional FastLinQ RoCE (Ethernet) CAs are also present (`rocep65s0f0`
  active, `rocep65s0f1` down) — not true InfiniBand, excluded from this test.

See `ibstat_output.txt`, `ibv_devinfo_output.txt`.

## Steps 1-2 — Both MPI implementations installed side by side
- OpenMPI 4.1.6 (`libmpi.so.40`) and MPICH 4.2.0 (`libmpich.so.12`, ch4:ucx device)
  installed together; host default launcher (`update-alternatives`) is OpenMPI,
  matching the "container built for mpich deployed on an OpenMPI host" scenario.
- `mpi_hello_openmpi` and `mpi_hello_mpich` built and correctly linked
  (verified via `ldd`).

## Step 3 — Crash reproduction: DID reproduce, unlike the `mlx4_0` rerun
Launching the MPICH-linked binary with the OpenMPI launcher
(`mpirun -np 2 ./mpi_hello_mpich`) failed on this node with a UCX/
`ibv_cmd_create_qp` error (`Invalid argument`), aborting both ranks during
`MPI_Init`. See `crash_without_check.log`.

This matches the original CPU-only container's crash signature, and
*differs* from the `mlx4_0` (ConnectX-3) rerun, which ran cleanly. On this
`mlx5_0` (ConnectX-6) node the default UCX device/transport auto-selection
hit a QP-creation failure that forcing explicit transports avoided — see
below.

### Follow-up investigation

**Forcing the real IB/verbs transport** (`crash_forced_ib.log`, via
`UCX_TLS=rc,ud,dc UCX_NET_DEVICES=mlx5_0:1`) ran cleanly, both ranks
printing the correct `allreduce sum = 1`. This shows the default-launch
failure above was a UCX auto-selection/QP-parameter issue specific to this
host's device setup (likely related to the extra RoCE CAs confusing
auto-discovery), not a genuine MPI ABI incompatibility — the "wrong
launcher" test still never substitutes MPI shared libraries at runtime,
since each binary loads its own correctly linked library either way.

**Reproducing true ABI substitution via `LD_PRELOAD`**
(`ld_preload_substitution.log`, `ld_preload_substitution_mpirun.log`):
forcing the MPICH-built binary to resolve symbols against
`libmpi.so.40` (OpenMPI) — simulating the real production risk of a host
bind-mounting in a different MPI library than the container was built
against — **reliably segfaults** inside `MPI_Comm_rank`, both when run
directly and under `mpirun` (2/2 ranks crash, signal 11). This matches the
`mlx4_0` rerun and is the actual ABI-mismatch failure mode the pre-flight
check exists to prevent.

## Step 4 — Pre-flight gate: works as expected
`xaas_discover.mpi.check_abi_compatibility()` correctly detects the
mismatch from `ldd` output + `detect_mpi()` alone (no fabric/hardware
dependency) and blocks the launch before it happens:
- Mismatched binary → `BLOCKED before launch: ...` (`blocked_with_check.log`)
- Matched binary → passes and runs normally (`succeeded_matched.log`)

## Conclusion
- On this node, the "wrong launcher, no ABI substitution" scenario
  (Step 3 default run) crashed on its own due to a UCX/device auto-selection
  issue unrelated to ABI — a reminder that `ibv_cmd_create_qp`-style
  failures are not reliable evidence of an ABI problem and can mask or be
  confused with genuine ABI mismatches in the field.
- The pre-flight check's value is independent of this: it only inspects
  `ldd` output and `detect_mpi()`, so it caught the mismatch identically
  regardless of what the fabric did.
- The true ABI-substitution crash (`LD_PRELOAD`, segfault in
  `MPI_Comm_rank`) reproduced identically to the `mlx4_0` rerun, confirming
  this failure mode is consistent across different IB hardware generations.

## Artifacts in this folder
- `ibstat_output.txt`, `ibv_devinfo_output.txt` — real IB fabric diagnostics
- `crash_without_check.log` — mismatched launcher, crashed on this node (UCX QP error)
- `crash_forced_ib.log` — same test, forced explicit IB transport, ran cleanly
- `ld_preload_substitution.log` — true ABI substitution crash (direct exec)
- `ld_preload_substitution_mpirun.log` — same crash, under `mpirun`
- `blocked_with_check.log` — pre-flight check blocks mismatched binary
- `succeeded_matched.log` — pre-flight check passes matched binary

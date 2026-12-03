# MPI ABI Pre-flight Demo — Real InfiniBand Node Rerun

Repeats the first run in `../mpi_e2e_demo/` (commit `c278545`) on InfiniBand hardware.
Run on host `container-cpu-haswell-ib`.

## Step 0 — IB hardware confirmed
`ibstat` / `ibv_devinfo` show a real, active IB device:
- HCA: `mlx4_0` (MT4099), firmware 2.42.5000
- Port 1: `State: Active`, `Physical state: LinkUp`, rate 56, link layer InfiniBand

See `ibstat_output.txt`, `ibv_devinfo_output.txt`.

## Steps 1-2 — Both MPI implementations installed side by side
- OpenMPI 4.1.6 (`libmpi.so.40`) and MPICH 4.2.0 (`libmpich.so.12`, ch4:ucx device)
  installed together; host default launcher (`update-alternatives`) is OpenMPI,
  matching the "container built for mpich deployed on an OpenMPI host" scenario.
- `mpi_hello_openmpi` and `mpi_hello_mpich` built and correctly linked
  (verified via `ldd`).

## Step 3 — Crash reproduction: did NOT reproduce as expected
Launching the MPICH-linked binary with the OpenMPI launcher
(`mpirun -np 2 ./mpi_hello_mpich`) ran **cleanly** on this real IB node —
both ranks printed the correct `allreduce sum = 1`. See `crash_without_check.log`.

This differs from the original CPU-only container run, which crashed with a
UCX/`ibv_cmd_create_qp` failure. Root cause investigation below.

### Investigation

**Forcing the real IB/verbs transport** (`crash_forced_ib.log`, via
`UCX_TLS=rc,ud,dc UCX_NET_DEVICES=mlx4_0:1`, excluding shared memory) still
ran cleanly, using real `rc_verbs/mlx4_0:1` transport. This shows the
original CPU-container crash was really about **no IB hardware being present
at all** (any verbs QP-creation call fails without hardware), not a genuine
ABI incompatibility — the "wrong launcher" test never substitutes MPI
shared libraries at runtime, since each binary loads its own correctly
linked library.

**Reproducing true ABI substitution via `LD_PRELOAD`**
(`ld_preload_substitution.log`, `ld_preload_substitution_mpirun.log`):
forcing the MPICH-built binary to resolve symbols against
`libmpi.so.40` (OpenMPI) — simulating the real production risk of a host
bind-mounting in a different MPI library than the container was built
against — **reliably segfaults** inside `MPI_Comm_rank`, both when run
directly and under `mpirun` (2/2 ranks crash, exit code 139). This is the
actual ABI-mismatch failure mode the pre-flight check exists to prevent.

## Step 4 — Pre-flight gate: works as expected
`xaas_discover.mpi.check_abi_compatibility()` correctly detects the
mismatch from `ldd` output + `detect_mpi()` alone (no fabric/hardware
dependency) and blocks the launch before it happens:
- Mismatched binary → `BLOCKED before launch: ...` (`blocked_with_check.log`)
- Matched binary → passes and runs normally (`succeeded_matched.log`)

## Conclusion
- The pre-flight check is validated as necessary: on real hardware, a
  launcher/binary MPI mismatch can silently succeed (no crash) rather than
  fail loudly, so "it'll crash if it's wrong" is not a safe assumption.
- The actual dangerous case — true ABI substitution via library
  bind-mount/preload — does crash reliably (segfault in `MPI_Comm_rank`),
  and the check catches this case before launch regardless of whether a
  crash would occur.

## Artifacts in this folder
- `ibstat_output.txt`, `ibv_devinfo_output.txt` — real IB fabric diagnostics
- `crash_without_check.log` — mismatched launcher, no crash (see above)
- `crash_forced_ib.log` — same test, forced over real IB verbs transport
- `ld_preload_substitution.log` — true ABI substitution crash (direct exec)
- `ld_preload_substitution_mpirun.log` — same crash, under `mpirun`
- `blocked_with_check.log` — pre-flight check blocks mismatched binary
- `succeeded_matched.log` — pre-flight check passes matched binary

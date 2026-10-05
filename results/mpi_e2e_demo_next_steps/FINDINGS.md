# MPI ABI Demo — Next-Steps Follow-up

Follow-up to `results/mpi_e2e_demo_ib_rerun2/FINDINGS.md`, addressing the
"Possible next tests / continuations" list. Run on `container-cpu-mi100`
(`mlx5_0`, ConnectX-6), single-node, no container runtime present.

## What was done here

### #3 — Reverse direction (OpenMPI binary + MPICH library substituted in)
`ld_preload_reverse_direct.log` / `ld_preload_reverse_mpirun.log`:
`LD_PRELOAD=libmpich.so.12 ./mpi_hello_openmpi` (direct and under `mpirun`).

**Confirmed asymmetric, as predicted.** The original direction
(MPICH binary + OpenMPI library preloaded) segfaults (signal 11) inside
`MPI_Comm_rank`. This reverse direction instead aborts cleanly *during*
`MPI_Init` with a UCX `ibv_cmd_create_qp: Invalid argument` error — same
general "it breaks" outcome, but a completely different failure signature
(graceful `Abort()` vs. raw segfault). This matters operationally: a
crash-signature-based detector (e.g. "watch for SIGSEGV") would miss this
direction entirely, whereas the pre-flight ABI check catches both
symmetrically since it never depends on how the mismatch manifests.

### #4 — Partial/version mismatches within the same ABI family
Investigated in `tests/test_mpi.py` (section 2). `check_abi_compatibility()`
intentionally compares `abi_family` only, not exact version — this is
correct per the MPICH ABI Compatibility Initiative, which guarantees
MPICH/MVAPICH2/Intel-MPI/Cray-MPICH releases sharing `"mpich-abi"` can
load each other regardless of version. Added explicit regression tests
for MPICH 3.4.3-vs-4.2.0 and MPICH-vs-MVAPICH2 pairs, both correctly
reported as compatible. No code defect found; this was a design
confirmation, not a bug fix.

### #5 — Automated regression test
Added `tests/test_mpi.py`:
- Unit tests for `check_abi_compatibility()` match/mismatch/unknown-host
  cases (mocked `MpiInfo`, no real MPI needed).
- Same-family version-pair tests (item #4, above).
- `fabric_note` tests (item #7, below).
- A real end-to-end regression: builds both binaries, reproduces the
  `LD_PRELOAD` ABI-substitution segfault, and asserts
  `check_abi_compatibility()` blocks the mismatched binary *before*
  launch using only `ldd` + `detect_mpi()`. Skips (doesn't fail) if
  OpenMPI/MPICH aren't installed side by side on the host running the
  test.

All 15 assertions pass on this node.

### #7 — Extend the pre-flight check for fabric/transport compatibility
Added `has_ucx` detection to `MpiInfo` (checks `ldconfig -p` for
`libucs.so`) and a new `fabric_note` field on `check_abi_compatibility()`'s
result: when the host has IB device(s) but no UCX library, it now warns
that traffic will likely fall back to a slower transport (e.g. TCP)
regardless of ABI compatibility. This is additive — `compatible`/
`recommendation` behavior is unchanged, `fabric_note` is `None` in the
common case.

**Known limitation documented, not fixed:** `check_abi_compatibility()`
determines `container_abi` by running `ldd` on the binary. If a bind-mount
mechanism relies on `LD_PRELOAD` rather than replacing the `.so` the binary
directly links against, a preflight check invoked *without* that same
`LD_PRELOAD` in its own environment won't see the substitution either
(`ldd` reflects whatever's in its invoking environment). Any real deploy-time
integration should ensure the preflight check runs with the exact same
environment the job launch will use.

## What was NOT done (needs infrastructure not available on this node)

### #1 — Multi-node run over real IB
Requires a second IB-connected node (e.g. via a hostfile + passwordless SSH
or a job scheduler) to generate real cross-node RDMA traffic. This single
node can't simulate that — flagging as blocked, not attempted.

### #2 — Bind-mount via an actual container runtime
No Docker/Podman/Apptainer/Singularity is installed on this node, and
installing one means adding a daemon/setuid helper — a system-level change
I didn't want to make without confirmation. If you want this tested
properly (e.g. with `apptainer run --bind`), let me know and I can install
Apptainer (rootless, no daemon) and repeat the `LD_PRELOAD` scenario via a
real bind-mount instead.

### #6 — Performance benchmarking (osu_bw / osu_latency)
Not installed (`osu-micro-benchmarks` isn't in the default Ubuntu repos;
needs building from source or a dedicated package). Also most meaningful
as a multi-node test (#1) — single-node loopback bandwidth/latency numbers
over IB are not representative of real inter-node performance. Can build
and run single-node loopback numbers now if useful as a placeholder, or
wait until a second node is available for a real baseline.

## Artifacts in this folder
- `ld_preload_reverse_direct.log`, `ld_preload_reverse_mpirun.log` — item #3
- See `../../tests/test_mpi.py` for items #4, #5, #7 (code, not log artifacts)

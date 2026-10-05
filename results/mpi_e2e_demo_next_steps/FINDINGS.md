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
**Done**, using Apptainer (rootless, no daemon — installed via the upstream
PPA since it isn't in the default Ubuntu repos). See
`apptainer_bind_mount/`.

Built a real container image (`mpich_container.def` → `mpich_container.sif`)
with MPICH installed and `/opt/mpi_hello` compiled against the container's
own `libmpich.so.12` — this is the "container built for mpich" half of the
scenario. Baseline run inside the container (forcing the correct UCX
device, same quirk as the rest of this node's testing) succeeds
(`apptainer_baseline_clean.log`).

Then simulated the host bind-mounting its own (mismatched) MPI library over
the container's, via `apptainer exec --bind
/usr/lib/.../libmpi.so.40:/usr/lib/.../libmpich.so.12`
(`apptainer_bind_mount_substitution.log`):

```
/opt/mpi_hello: error while loading shared libraries: libopen-rte.so.40: cannot open shared object file
```

**This is a different, arguably louder failure mode than `LD_PRELOAD`.**
Binding a single `.so` file over the path the binary expects still leaves
the *rest* of OpenMPI's shared-library tree (`libopen-rte.so.40`,
`libopen-pal.so.40`, etc.) missing from the container, so `dlopen` fails
immediately and loudly at process start — before `MPI_Init`, before any
chance of a silent crash deep in the call stack. In practice this means the
exact blast radius of a bind-mount-based substitution depends heavily on
*how* the host MPI is bind-mounted (single file vs. whole install
directory): a whole-directory bind (the pattern actually recommended by
Apptainer/Singularity's "hybrid MPI" docs) resolves all transitive
dependencies from the host and is far more likely to reach the silent
`MPI_Comm_rank`-crash failure mode seen with `LD_PRELOAD` — which is
exactly why Singularity/Apptainer's own docs require the host and
container MPI to already be ABI/version compatible before using that
pattern. Either way, the pre-flight check in `xaas_discover.mpi` still
catches the mismatch before either failure mode occurs, since it only
needs `ldd` on the container's own binary (unaffected by what gets bound
at runtime) plus `detect_mpi()` on the host.

### #6 — Performance benchmarking (osu_bw / osu_latency)
Not installed (`osu-micro-benchmarks` isn't in the default Ubuntu repos;
needs building from source or a dedicated package). Also most meaningful
as a multi-node test (#1) — single-node loopback bandwidth/latency numbers
over IB are not representative of real inter-node performance. Can build
and run single-node loopback numbers now if useful as a placeholder, or
wait until a second node is available for a real baseline.

## Artifacts in this folder
- `ld_preload_reverse_direct.log`, `ld_preload_reverse_mpirun.log` — item #3
- `apptainer_bind_mount/` — item #2 (real container runtime bind-mount test)
- See `../../tests/test_mpi.py` for items #4, #5, #7 (code, not log artifacts)

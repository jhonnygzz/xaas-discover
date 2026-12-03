# MPI ABI mismatch: reverse direction and Apptainer bind mount

Run on `container-cpu-mi100` (`mlx5_0`, ConnectX-6), single node, after the
runs in `../mpi_e2e_demo_ib_rerun2/`.

## Reverse direction (Open MPI binary, MPICH library substituted)

`ld_preload_reverse_direct.log`, `ld_preload_reverse_mpirun.log`:
`LD_PRELOAD=libmpich.so.12 ./mpi_hello_openmpi`, directly and under `mpirun`.

The two directions fail differently.  An MPICH binary with Open MPI's library
preloaded segfaults (signal 11) inside `MPI_Comm_rank`.  The reverse
direction aborts during `MPI_Init` with a UCX `ibv_cmd_create_qp: Invalid
argument` error.  A detector that watches for a particular crash signature,
such as SIGSEGV, would miss one of the two; the pre-flight ABI check catches
both, because it does not depend on how the mismatch shows itself.

## Versions within one ABI family

`check_abi_compatibility()` compares the ABI family, not the exact version.
This follows the MPICH ABI Compatibility Initiative, under which MPICH,
MVAPICH2, Intel MPI and Cray MPICH releases in the `mpich-abi` family can
load one another.  `tests/test_mpi.py` (section 2) covers MPICH 3.4.3 against
4.2.0 and MPICH against MVAPICH2; both are reported as compatible.

## Fabric note

`MpiInfo` records whether UCX (`libucs.so`) is on the linker search path, and
`check_abi_compatibility()` adds a `fabric_note` when the host has InfiniBand
devices but no UCX: traffic will then likely fall back to a slower transport
such as TCP, whatever the ABI verdict.  The note is `None` otherwise, and the
`compatible` and `recommendation` fields are unchanged.

A limitation: the check reads the binary's libraries with `ldd`.  When a
substitution is made with `LD_PRELOAD` rather than by replacing a file the
binary links against, the check sees it only if it runs with the same
environment as the job.  (The later loader-based check,
`xaas_discover/mpi/resolve.py`, takes the job's environment for this reason.)

## Apptainer bind mount

`apptainer_bind_mount/`: an image built from `mpich_container.def`, with
`/opt/mpi_hello` compiled against the image's own `libmpich.so.12`.

- Baseline, nothing bound (`apptainer_baseline_clean.log`): runs, with the
  UCX device forced as in the other runs on this node.
- Host `libmpi.so.40` bound over the image's `libmpich.so.12`
  (`apptainer_bind_mount_substitution.log`):

  ```
  /opt/mpi_hello: error while loading shared libraries: libopen-rte.so.40: cannot open shared object file
  ```

Binding one file leaves the rest of Open MPI's libraries (`libopen-rte`,
`libopen-pal`) missing from the image, so the loader fails at start-up,
before `MPI_Init`.  Binding the whole host MPI installation, as hybrid-MPI
setups do, resolves those dependencies and would reach the mismatch itself;
this case was measured later in `results/mpi_transport/` (case C3).  The
pre-flight check catches the mismatch in either setup, since it reads the
image's binary and the host's MPI.

## Other files

`hostfile_ip` and `cross_node_matched.log`: a first attempt at a two-node
run with the MI100 pair, which could not open a TCP connection between the
nodes.  `../mpi_e2e_demo_multinode/` records the firewall setting that fixed
it and the completed run.

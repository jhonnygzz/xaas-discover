# Results from the first version of the experiments (July to October 2026)

These runs came before the experiment scripts in `experiments/` existed:
fewer repetitions, no recorded environment directory, and in some cases a
different method.  The thesis uses a few of them, marked as first-version
results, and the newer runs in `results/<experiment>/` supersede the rest.
They are kept unchanged as the record of what was measured.

## Detection reports (`xaas-discover` schema 1.0)

| File | Node | CPU | GPU |
|---|---|---|---|
| `skylake_probe_output.json` | Skylake node | Xeon Gold 6126 | none |
| `rtx6000_probe_output.json`, `rtx6000_reprobed.json` | RTX 6000 node | Xeon Gold 6126 | Quadro RTX 6000 |
| `icelake_r650_probe.json`, `icelake_r650_mpi_probe.json` | Dell R650 | Xeon Platinum 8380 | none |
| `zen3_probe_output.json`, `zen3_mpi_probe_output.json` | Zen 3 node | EPYC 7763 | none |
| `a100_probe_output.json` | A100 node | EPYC 7763 | 4 x A100-SXM4-80GB |
| `a100_fabric_diagnostics.txt` | A100 node | MPI and fabric tool output | |

The A100 node's report names the CPU `znver1`: that probe used the fallback
flag table, which in that version was written with LLVM feature names instead
of the kernel's, so the Zen 3 rows could not match (thesis Chapter 4).
The Zen 3 node, probed through LLVM, reports `znver3` for the same processor.

## CPU retargeting, first version

`skylake_statrig/`: LULESH figures of merit on the Xeon Gold 6126, 25 runs
each of the generic IR (`results_a.txt`), the retargeted IR (`results_b.txt`)
and the native build (`results_c.txt`).  This version reported no gain from
retargeting; the thesis (Chapter 4) explains why its configuration could not
show one.

## GPU precision, first version

| Path | GPU | Contents |
|---|---|---|
| `lavaMD_three_precision_results.txt`, `lavaMD_{fp64,fp32,ds}_output.txt` | Quadro RTX 6000 | the first lava-md run (July 2026) |
| `rtx6000_rerun/` | Quadro RTX 6000 | 5 runs per variant, fixed seed; `analysis_summary.txt` |
| `v100_matched_rerun/` | Tesla V100-SXM2 | the same method as `rtx6000_rerun/`; `analysis_summary.txt`, `accuracy_report.txt` from `compare_accuracy.py` |

The partial double-single kernel used here is `benchmarks/lavaMD_ds_kernel.cu`.
The cuBLAS GEMM measurement on the RTX 6000 (16.41 TFLOPS fp32 and
0.55 TFLOPS fp64, a ratio of about 1:30) was recorded in
`xaas_discover/gpu/profiles.py`; its log was not kept.

## MPI, first version

| Directory | Node(s) | Contents |
|---|---|---|
| `mpi_e2e_demo/` | CPU-only machine without InfiniBand | the first ABI mismatch demonstration: crash without the check, blocked with it, matched run |
| `mpi_e2e_demo_ib_rerun/` | Haswell node, InfiniBand | the same cases on InfiniBand hardware, plus `LD_PRELOAD` substitution |
| `mpi_e2e_demo_ib_rerun2/` | MI100 node, ConnectX-6 | the same cases on a second node |
| `mpi_e2e_demo_reverse_apptainer/` | MI100 node | reverse substitution and an Apptainer bind mount |
| `mpi_e2e_demo_multinode/` | two MI100 nodes, ConnectX-6 | the first two-node run: one OSU latency and bandwidth measurement each, the firewall and `pml ucx` findings |

Each directory has a `FINDINGS.md` with the commands and what they showed.
These single runs are superseded by `results/mpi_transport/`, which repeats
every case with recorded environments and 10 repetitions for the two-node
measurements.

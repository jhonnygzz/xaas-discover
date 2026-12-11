# Experiments

Each directory holds one experiment of the thesis: a script that runs it on a
fresh node, an analysis script, and a README with the exact commands.

| Directory | Thesis | What it measures | Hardware used |
|---|---|---|---|
| [`cpu_retarget/`](cpu_retarget/) | Chapter 4 | LULESH and miniBUDE built five ways: generic IR, retargeted IR (with and without re-optimization), and native | Xeon Gold 6126 (Skylake), Xeon E5-2670 v3 (Haswell), EPYC 7763 (Zen 3) |
| [`gpu_precision/`](gpu_precision/) | Chapter 4 | Rodinia lava-md in fp64, fp32, partial and full double-single; cuBLAS GEMM ratio; accuracy | Tesla K80, Tesla M40, A100 (Perlmutter) |
| [`gpu_amd_probe/`](gpu_amd_probe/) | Chapter 3 | the AMD GPU detection path against the tools' raw output | AMD MI100 |
| [`mpi_transport/`](mpi_transport/) | Chapter 5 | MPI ABI mismatch cases, Apptainer bind mounts, and the transport Open MPI selects between two nodes | ConnectX-6 (MI100 nodes), ConnectX-3 (Haswell pair) |
| [`xaas_compare/`](xaas_compare/) | Chapter 3 (Section 3.7) | XaaS's own system discovery and xaas-discover on the same node | Haswell, MI100 node, Perlmutter GPU node |

All nodes except Perlmutter were Chameleon Cloud bare-metal nodes.

## Result directories

Every script starts by running `tools/collect_env.sh` and writes to
`results/<experiment>/<host>_<UTC timestamp>/`, so each result directory
carries the hardware and software state it was measured on:

```
results/<experiment>/<host>_<YYYYMMDDTHHMMSSZ>/
  env/                 output of tools/collect_env.sh (lscpu, flags, compilers,
                       GPU, MPI, UCX, fabric, link speeds, probe JSON, repo commit)
  build_commands.log   every build command, in order, with its output
  build/               binaries and IR (not committed)
  runs.csv             one row per timed run (raw data)
  correctness.csv      the check that every variant computes the same answer
  summary.txt          output of the analysis script
  SUMMARY_TABLE.csv    the numbers used in the thesis tables and figures
```

Warm-up runs stay in `runs.csv`, flagged `warmup=1`, and the analysis
scripts drop them.  The analysis can be re-run on any committed directory,
for example `python3 experiments/cpu_retarget/analyze_cpu_retarget.py
results/cpu_retarget/<dir>/runs.csv`.

## Common setup (CPU experiments)

```bash
sudo apt-get update && sudo apt-get install -y clang llvm libomp-dev python3-venv git numactl
python3 -m venv ~/venv && . ~/venv/bin/activate && pip install llvmlite
python3 -m xaas_discover --pretty | grep detection_source   # should say "llvm"
```

Timing experiments should run alone on a node: do not run an MPI or GPU
experiment and a CPU timing run on the same node at the same time.

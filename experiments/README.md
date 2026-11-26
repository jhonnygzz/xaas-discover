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
| E3 | 5.3-5.6 MPI mismatch, Apptainer, transport | `mpi_transport/run_mpi_single_node.sh` | one InfiniBand node (two for OSU repeats) |

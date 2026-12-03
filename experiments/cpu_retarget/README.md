# CPU retargeting

Thesis Chapter 4.  Builds LULESH five ways from the same source and times the
builds in a shuffled, interleaved order:

| Build | How |
|---|---|
| A | generic IR (`x86-64`), optimized at build time, lowered with `llc` |
| A2 | generic IR with optimization delayed, then `opt -O3` and `llc` |
| B1 | A's IR retargeted by xaas-discover, then `llc` only |
| B2 | A2's IR retargeted by xaas-discover, then `opt -O3` and `llc` |
| C | native build, `clang++ -O3 -march=native` |

Setup: see "Common setup" in [`../README.md`](../README.md).

## Run (on one node, nothing else running)

```bash
. ~/venv/bin/activate                      # venv with llvmlite
cd ~/xaas-discover
python3 -m xaas_discover --pretty | grep -E 'schema_version|detection_source'
#   expect "1.1" and "llvm"; "flag_table" means llvmlite is missing
ROUNDS=25 WARMUP=3 CONFIGS="1:30:100 12:60:40 24:20:100" \
  ./experiments/cpu_retarget/run_cpu_retarget.sh
```

Takes 30-45 minutes. `LLVM_SUFFIX=-18` if the tools are `clang++-18` etc.
`LULESH_DIR` defaults to `~/LULESH` (cloned automatically if missing).

## Results

`results/cpu_retarget/<short hostname>_<UTC timestamp>/` containing
`env/`, `build_commands.log`, `isa_mix.csv`, `correctness.csv`,
`runs.csv`, `summary.txt`, `SUMMARY_TABLE.csv`.  `build/` is git-ignored.

## Checking a run

```bash
D=$(ls -d results/cpu_retarget/$(hostname -s)_* | tail -1)
wc -l $D/runs.csv            # expect 421 lines (header + 5 x 28 x 3)
cat $D/correctness.csv       # all five final_origin_energy values equal
cat $D/isa_mix.csv
tail -25 $D/summary.txt
```

Re-running starts a new timestamped directory; earlier runs are never
overwritten.

## miniBUDE (compute-bound second application)

Same five builds, on miniBUDE (UoB-HPC), a compute-bound molecular-docking
kernel.  LULESH stays the main application; miniBUDE shows how large the
gain is when the code can use wider vectors.  Metric: GFLOP/s (higher is
better); every run is validated against miniBUDE's reference energies.

```bash
. ~/venv/bin/activate && cd ~/xaas-discover
ROUNDS=25 WARMUP=3 CONFIGS="1:8192 12:65536" ./experiments/cpu_retarget/run_minibude.sh
```

About 10-15 minutes.  On the EPYC 7763 the thesis used `CONFIGS="1:8192 64:65536"`.
Results: `results/cpu_retarget/<host>_minibude_<timestamp>/`; check
`summary.txt` ends with `invalid runs: 0`.

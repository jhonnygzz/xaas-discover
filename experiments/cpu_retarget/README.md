# E1: CPU retargeting experiment

Self-contained instructions, so this can be run on a node without any
other document.  Thesis section: Chapter 4 (CPU retargeting).

## Run (on one node, nothing else running)

```bash
. ~/venv/bin/activate                      # venv with llvmlite
cd ~/xaas-discover
python3 -m xaas_discover --pretty | grep -E 'schema_version|detection_source'
#   expect "1.1" and "llvm"; if "flag_table", llvmlite is missing: stop and fix
ROUNDS=25 WARMUP=3 CONFIGS="1:30:100 12:60:40 24:20:100" \
  ./experiments/cpu_retarget/run_cpu_retarget.sh
```

Takes 30-45 minutes. `LLVM_SUFFIX=-18` if the tools are `clang++-18` etc.
`LULESH_DIR` defaults to `~/LULESH` (cloned automatically if missing).

## Where the results go (automatic)

`results/cpu_retarget/<short hostname>_<UTC timestamp>/` containing
`env/`, `build_commands.log`, `isa_mix.csv`, `correctness.csv`,
`runs.csv`, `summary.txt`, `SUMMARY_TABLE.csv`.  `build/` is git-ignored.

## Before pushing: check the run is complete

```bash
D=$(ls -d results/cpu_retarget/$(hostname -s)_* | tail -1)
wc -l $D/runs.csv            # expect 421 lines (header + 5 x 28 x 3)
cat $D/correctness.csv       # all five final_origin_energy values equal
cat $D/isa_mix.csv
tail -25 $D/summary.txt
```

## Push

Commit as the repository owner.  No `Co-authored-by:` trailer of any
kind (Copilot or other AI) may appear in commit messages.  Install this
hook once per clone, before the first commit:

```bash
cat > .git/hooks/commit-msg <<'HOOK'
#!/bin/sh
sed -i '/^Co-authored-by:/Id' "$1"
HOOK
chmod +x .git/hooks/commit-msg
```

Then:

```bash
git add "$D"
git commit -m "E1 CPU retargeting on $(hostname -s)"
git log -1 --format=%B       # confirm: no Co-authored-by line
git pull --rebase origin main && git push origin main
```

Do not edit `runs.csv`, re-run only by starting a new timestamped run,
and do not delete earlier result directories.

## E1b: miniBUDE (compute-bound second application)

Same five builds, on miniBUDE (UoB-HPC), a compute-bound molecular-docking
kernel.  LULESH stays the main application; miniBUDE shows how large the
gain is when the code can use wider vectors.  Metric: GFLOP/s (higher is
better); every run is validated against miniBUDE's reference energies.

```bash
. ~/venv/bin/activate && cd ~/xaas-discover && git pull origin main
ROUNDS=25 WARMUP=3 CONFIGS="1:8192 12:65536" ./experiments/cpu_retarget/run_minibude.sh
```

About 10-15 minutes.  On the EPYC 7763 node use `CONFIGS="1:8192 64:65536"`.
Results: `results/cpu_retarget/<host>_minibude_<timestamp>/`; check
`summary.txt` ends with `invalid runs: 0`.  Push exactly as above.

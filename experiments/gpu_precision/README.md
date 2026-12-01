# E2: GPU precision experiment

Self-contained instructions for one NVIDIA GPU node.  Thesis section:
Chapter 4 (GPU precision).  Variants: fp64, fp32, ds (the thesis's partial
double-single kernel) and dsfull (full double-single with double-single-libm).

## Setup

```bash
git clone https://github.com/jhonnygzz/xaas-discover && cd xaas-discover
nvidia-smi                      # driver present?
nvcc --version                  # toolkit present?
```

| GPU | ARCH | Toolkit |
|---|---|---|
| Tesla K80 | `sm_37` | CUDA 11.x only (11.8 is the last with sm_37); driver 470 |
| Tesla M40 | `sm_52` | CUDA 11.x or 12.x |
| V100 / RTX 6000 / T4 / A100 / L4 | `sm_70` / `sm_75` / `sm_75` / `sm_80` / `sm_89` | CUDA 12.x |

double-single-libm must be on the node, e.g. `~/double-single-libm-main`
(copy it with `scp -r`; it is not in this repository).

## Run

```bash
ARCH=sm_52 LIBMDS_DIR=$HOME/double-single-libm-main \
BOXES="10 20" ROUNDS=10 REPS=5 \
  ./experiments/gpu_precision/run_gpu_precision.sh
```

About 10-30 minutes depending on the GPU (fp64 on weak-fp64 GPUs is the
slow part).  If `boxes1d=20` fp64 is very slow on a 1:32 GPU, use
`BOXES="10 15"`.

## Results (automatic)

`results/gpu_precision/<host>_<UTC timestamp>/`: `env/`, `build_commands.log`,
`sass_counts.csv` and `sass_*.txt`, `gemm.csv`, `runs.csv`,
`outputs/*_b10.txt.xz`, `summary.txt`, `SUMMARY_TABLE.csv`.

## Check before pushing

```bash
D=$(ls -d results/gpu_precision/$(hostname -s)_* | tail -1)
cat $D/sass_counts.csv   # ds and dsfull: DFMA/DADD/DMUL near 0 (a few outside the loop are fine)
cat $D/summary.txt       # four variants, GEMM ratio, accuracy table
```

## Push

Commit as the repository owner.  No `Co-authored-by:` trailer of any kind.
Install once per clone:

```bash
git config user.name "jhonnygzz"; git config user.email "jhonnygonzalez@dusty.tamiu.edu"
cat > .git/hooks/commit-msg <<'HOOK'
#!/bin/sh
sed -i '/^Co-authored-by:/Id' "$1"
HOOK
chmod +x .git/hooks/commit-msg
git add "$D" && git commit -m "E2 GPU precision on $(hostname -s)"
git log -1 --format=%B    # confirm: no Co-authored-by line
git pull --rebase origin main && git push origin main
```

## Perlmutter (A100)

```bash
# on a Perlmutter login node
git clone https://github.com/jhonnygzz/xaas-discover && cd xaas-discover
scp -r <your machine>:double-single-libm-main ~/      # or copy it some other way
sbatch -A <NERSC project> experiments/gpu_precision/perlmutter_a100.sbatch
squeue --me                                          # wait for it to finish (~20-40 min)
```

The job writes `results/gpu_precision/nid*_<timestamp>/` plus the Slurm log
and a probe report. It loads `cray-python/3.12.12` for the system probe and
adds the CUDA module's HPC SDK math-library directory to the link search path.
Then commit and push as above.  Note: cuBLAS DGEMM on
the A100 uses FP64 tensor cores, so the GEMM ratio there will look close to
1:1; the lava-md kernel ratio is the one the thesis uses.

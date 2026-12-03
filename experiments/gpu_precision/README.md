# GPU precision

Thesis Chapter 4.  Runs on one NVIDIA GPU node.  Variants: fp64, fp32, ds (the thesis's partial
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

The full double-single variant needs a local checkout of double-single-libm
(C. Lauter, UTEP), e.g. `~/double-single-libm-main`.  It is not included in
this repository; `tools/make_libmds_cuda.sh` converts it to a CUDA header at
build time, and `tools/test_libmds_cuda_host.sh` checks the conversion.

## Run

The analysis (`analyze_gpu_precision.py`) runs at the end automatically.
`lavamd_cpu_accuracy.c` is the CPU double-double reference used for the
accuracy comparison.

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

## Checking a run

```bash
D=$(ls -d results/gpu_precision/$(hostname -s)_* | tail -1)
cat $D/sass_counts.csv   # ds and dsfull: DFMA/DADD/DMUL near 0 (a few outside the loop are fine)
cat $D/summary.txt       # four variants, GEMM ratio, accuracy table
```

## Perlmutter (A100)

```bash
# on a Perlmutter login node
git clone https://github.com/jhonnygzz/xaas-discover && cd xaas-discover
# put the double-single-libm checkout at ~/double-single-libm-main
sbatch -A <NERSC project> experiments/gpu_precision/perlmutter_a100.sbatch
```

The job writes `results/gpu_precision/nid*_<timestamp>/` plus the Slurm log
and a probe report. It loads `cray-python/3.12.12` for the system probe and
adds the CUDA module's HPC SDK math-library directory to the link search path.
Note: cuBLAS DGEMM on
the A100 uses FP64 tensor cores, so the GEMM ratio there will look close to
1:1; the lava-md kernel ratio is the one the thesis uses.

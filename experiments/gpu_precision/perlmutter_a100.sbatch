#!/bin/bash
# GPU precision experiment on one Perlmutter A100 (40 GB, fp64:fp32 = 1:2).  Submit from the repo root:
#   sbatch -A <your NERSC project, e.g. m1234> experiments/gpu_precision/perlmutter_a100.sbatch
# Needs ~/double-single-libm-main on Perlmutter (scp it there first).
#SBATCH -J xaas-gpu-precision
#SBATCH -C gpu
#SBATCH -q shared
#SBATCH -N 1
#SBATCH -n 1
#SBATCH -c 32
#SBATCH --gpus-per-task=1
#SBATCH -t 01:00:00
#SBATCH -o results/gpu_precision/slurm-%j.out
set -euo pipefail
module load cudatoolkit
module load cray-python/3.12.12
MATH_LIB_DIR="${CUDA_HOME}/../../math_libs/$(basename "$CUDA_HOME")/lib64"
if [[ ! -f "$MATH_LIB_DIR/libcublas.so" ]]; then
    echo "cuBLAS library not found in $MATH_LIB_DIR" >&2
    exit 1
fi
export LIBRARY_PATH="$MATH_LIB_DIR${LIBRARY_PATH:+:$LIBRARY_PATH}"
module list 2>&1
cd "${SLURM_SUBMIT_DIR}"
python3 -m xaas_discover --pretty > "results/gpu_precision/perlmutter_probe_${SLURM_JOB_ID}.json"
ARCH=sm_80 LIBMDS_DIR="$HOME/double-single-libm-main" BOXES="10 20" ROUNDS=10 REPS=5 \
  srun -n 1 --gpus-per-task=1 ./experiments/gpu_precision/run_gpu_precision.sh

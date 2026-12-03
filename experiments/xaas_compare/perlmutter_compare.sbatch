#!/bin/bash
# Discovery comparison on a Perlmutter GPU node: XaaS's system discovery next to xaas-discover,
# in the HPC module environment XaaS was designed for (Cray MPICH, Slingshot,
# A100).  Takes about 2 minutes.  Submit from the repository root:
#   sbatch -A <your NERSC project> experiments/xaas_compare/perlmutter_compare.sbatch
#SBATCH -J xaas-compare
#SBATCH -C gpu
#SBATCH -q shared
#SBATCH -N 1
#SBATCH -n 1
#SBATCH -c 32
#SBATCH --gpus-per-task=1
#SBATCH -t 00:10:00
#SBATCH -o results/xaas_compare/slurm-%j.out
set -uo pipefail
module load cray-python/3.12.12
module load cudatoolkit
module list 2>&1
cd "${SLURM_SUBMIT_DIR}"
# The default PrgEnv and cray-mpich stay loaded, as a user's job would have
# them.  Record what the environment says about MPI for the comparison.
env | grep -E '^(CRAY_MPICH|PE_ENV|CRAY_LD_LIBRARY_PATH|LD_LIBRARY_PATH)=' | sort
srun -n 1 --gpus-per-task=1 ./experiments/xaas_compare/run_compare.sh

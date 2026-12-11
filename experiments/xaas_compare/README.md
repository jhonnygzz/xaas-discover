# XaaS system discovery and xaas-discover on the same node

Thesis Chapter 3, Section 3.7 (comparison with XaaS).

Runs the XaaS authors' own `system_discovery.py` (public repository
`spcl/xaas-containers`, pinned commit, BSD-3-Clause, downloaded into a
temporary directory at run time, never committed here) and `xaas-discover`
on the same node, as the same normal user, and writes both answers plus a
side-by-side table.

```bash
cd ~/xaas-discover
./experiments/xaas_compare/run_compare.sh      # about 1 minute
```

The thesis ran it on a Haswell node, an MI100 node (AMD GPUs, InfiniBand,
two MPI families) and a Perlmutter GPU node.  If `~/venv` with llvmlite
exists, activate it first (`. ~/venv/bin/activate`) so xaas-discover uses its
LLVM path.

On Perlmutter (the module environment XaaS was written for), from the
repository root on a login node:

```bash
sbatch -A <NERSC project> experiments/xaas_compare/perlmutter_compare.sbatch
```

The Slurm log is written to `results/xaas_compare/slurm-<job id>.out`.

Results: `results/xaas_compare/<host>_<UTC time>/` with
`xaas_system_info.json`, `xaas_stdout.txt`, `xaas_version.txt`,
`xaas_discover.json`, `env/`, and `summary.txt` (the table).

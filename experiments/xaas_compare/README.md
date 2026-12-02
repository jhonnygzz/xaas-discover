# E5: XaaS system discovery vs. xaas-discover on the same node

Thesis: Chapter 2 or 6 (related work / comparison), plan item T12.

Runs the XaaS authors' own `system_discovery.py` (public repository
`spcl/xaas-containers`, pinned commit, BSD-3-Clause, downloaded into a
temporary directory at run time, never committed here) and `xaas-discover`
on the same node, as the same normal user, and writes both answers plus a
side-by-side table.

```bash
cd ~/xaas-discover && git pull
./experiments/xaas_compare/run_compare.sh      # about 1 minute
```

Run it on every node you still have: the MI100 (AMD GPUs, InfiniBand, two
MPI families) is the most informative; a Haswell node and, if available, an
NVIDIA node add the other cases.  If `~/venv` with llvmlite exists, activate
it first (`. ~/venv/bin/activate`) so xaas-discover uses its LLVM path.

On Perlmutter (the module environment XaaS was written for), from the
repository root on a login node after `git pull`:

```bash
sbatch -A <NERSC project> experiments/xaas_compare/perlmutter_compare.sbatch
```

Results: `results/xaas_compare/<host>_<UTC time>/` with
`xaas_system_info.json`, `xaas_stdout.txt`, `xaas_version.txt`,
`xaas_discover.json`, `env/`, and `summary.txt` (the table).

Push as `jhonnygzz`, no `Co-authored-by` lines, never `-c user.name=Copilot`.

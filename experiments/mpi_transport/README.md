# E3: MPI experiments (Chapter 5)

## Single-node steps (run now on the MI100 node)

Closes two open items in Chapter 5: how the *reverse* mismatch fails once
the UCX transport problem is removed, and what happens when a site binds
the whole host MPI library set into a container instead of one `.so`.

```bash
# fresh clone (history was rewritten on Nov 26)
rm -rf ~/xaas-discover && git clone https://github.com/jhonnygzz/xaas-discover && cd ~/xaas-discover
sudo apt-get update
sudo apt-get install -y openmpi-bin libopenmpi-dev mpich libmpich-dev
sudo add-apt-repository -y ppa:apptainer/ppa && sudo apt-get update && sudo apt-get install -y apptainer
ibv_devices                                  # note the device name, e.g. mlx5_0
IBDEV=mlx5_0 ./experiments/mpi_transport/run_mpi_single_node.sh
```

About 5 minutes.  Output: `results/mpi_transport/<host>_single_<timestamp>/`
with one log per case (first line = exact command), `<case>.check.json`
(the pre-flight verdict for that launch), `outcomes.csv` and `summary.txt`.

| Case | What runs | Loaded MPI library |
|---|---|---|
| A1 | MPICH binary under `mpirun.mpich` (control) | MPICH |
| A2, A3 | MPICH binary with Open MPI's library preloaded, transports forced | Open MPI |
| B1 | Open MPI binary under `mpirun.openmpi` with UCX (control) | Open MPI |
| B2, B3 | Open MPI binary with MPICH's library preloaded, transports forced | MPICH |
| C1 | MPICH Apptainer image, nothing bound (control) | MPICH (image) |
| C2 | host `libmpi.so.40` bound over the image's `libmpich.so.12` | Open MPI |
| C3 | host Open MPI library set bound at `/opt/hostmpi`, `LD_LIBRARY_PATH` set | Open MPI |

The check is given the family of the library each launch actually loads,
which is how a deployment tool should use it (in the job's environment).
Expected: controls run and are judged compatible; every mismatch is judged
incompatible before launch, whatever its runtime outcome.

## Two-node OSU repeats

Need two InfiniBand nodes on the same fabric.  The MI100 (ConnectX-6) and
Haswell (ConnectX-3) nodes can only serve if they share a subnet:

```bash
sudo apt-get install -y infiniband-diags
ibstat | grep -E "State|Rate|SM lid|Base lid"     # run on both; same SM lid = same fabric
```

If they do not share a fabric, skip the repeats; Chapter 5 keeps the
single-run figures and says so.

## Push

```bash
git config user.name "jhonnygzz"; git config user.email "jhonnygonzalez@dusty.tamiu.edu"
cat > .git/hooks/commit-msg <<'HOOK'
#!/bin/sh
sed -i '/^Co-authored-by:/Id' "$1"
HOOK
chmod +x .git/hooks/commit-msg
D=$(ls -d results/mpi_transport/$(hostname -s)_single_* | tail -1)
git add "$D" && git commit -m "E3 single-node MPI mismatch and Apptainer on $(hostname -s)"
git log -1 --format='%an <%ae>%n%B'   # author must be jhonnygzz; no Co-authored-by
git pull --rebase origin main && git push origin main
```

Never commit with `-c user.name=Copilot` or any other identity.

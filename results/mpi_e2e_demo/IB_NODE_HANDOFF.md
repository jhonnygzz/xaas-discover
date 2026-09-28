# MPI ABI Pre-flight Demo — Rerun on a Real InfiniBand Node

## Context
This demo was already run once on a CPU-only container with no IB hardware
(see `crash_without_check.log`, `blocked_with_check.log`, `succeeded_matched.log`
in this same folder, commit `aab2474`). The check logic (`xaas_discover.mpi`)
was proven to work end-to-end. This rerun exists to confirm the **crash
signature** looks the same (or note how it differs) on real IB hardware,
and to record real `ibstat`/fabric diagnostics.

Repo: `https://github.com/jhonnygzz/xaas-discover.git`

---

## Step 0 — Verify the node actually has InfiniBand before doing anything else

```bash
ibstat
ibv_devices
```
Expect: at least one device listed, `State: Active`, `Physical state: LinkUp`.
If both commands return empty / no devices, **this is not an IB node** —
stop and get a different node before continuing (the whole point of this
rerun is to test against real hardware).

If `ibstat`/`ibv_devices` aren't installed yet:
```bash
sudo apt-get update -qq && sudo apt-get install -y infiniband-diags rdma-core ibverbs-utils
```

---

## Step 1 — Install both MPI implementations side by side

```bash
sudo apt-get install -y mpich libmpich-dev openmpi-bin libopenmpi-dev

# confirm both now exist side by side
which mpirun.openmpi mpirun.mpich 2>/dev/null || ls /usr/bin/mpirun*
mpichversion | head -1
ompi_info --version 2>/dev/null | head -1

# check which one update-alternatives picked as the default launcher
update-alternatives --display mpirun | head -3
```

> **Known gotcha we hit last time:** on Ubuntu 24.04, the `mpich` metapackage
> does NOT pull in headers — `mpicc.mpich` will fail with
> `fatal error: mpi.h: No such file or directory` unless you also install
> `libmpich-dev` explicitly (included above). Don't skip it.

If you need the host's default launcher to be OpenMPI specifically (to match
the "container built for mpich deployed on an OpenMPI host" scenario), make
sure `openmpi-bin` is installed **after** mpich, or force it:
```bash
sudo update-alternatives --set mpirun /usr/bin/mpirun.openmpi
sudo update-alternatives --set mpi /usr/bin/mpicc.openmpi
```

---

## Step 2 — Write and build the test program against each implementation

```bash
mkdir -p ~/mpi_e2e_test && cd ~/mpi_e2e_test
cat > mpi_hello.c << 'EOF'
#include <mpi.h>
#include <stdio.h>
int main(int argc, char **argv) {
    MPI_Init(&argc, &argv);
    int rank, size;
    MPI_Comm_rank(MPI_COMM_WORLD, &rank);
    MPI_Comm_size(MPI_COMM_WORLD, &size);
    int val = rank, sum;
    MPI_Allreduce(&val, &sum, 1, MPI_INT, MPI_SUM, MPI_COMM_WORLD);
    printf("rank %d/%d: allreduce sum = %d\n", rank, size, sum);
    MPI_Finalize();
    return 0;
}
EOF

/usr/bin/mpicc.openmpi mpi_hello.c -o mpi_hello_openmpi
/usr/bin/mpicc.mpich   mpi_hello.c -o mpi_hello_mpich

# sanity-check each binary really linked against the ABI you think it did
ldd mpi_hello_openmpi | grep -i mpi   # expect libmpi.so.40
ldd mpi_hello_mpich   | grep -i mpi   # expect libmpich.so.12
```

---

## Step 3 — Reproduce the crash (no pre-flight check)

```bash
# host's default launcher should be OpenMPI (abi_family: openmpi) — this
# launches the MPICH-linked binary, simulating a container built against
# mpich-abi being deployed on this host unchecked
mpirun -np 2 ./mpi_hello_mpich 2>&1 | tee ~/mpi_e2e_test/crash_without_check.log
```

Expect a failure at/around `MPI_Init` — on the CPU-only container we saw a
UCX/`ibv_cmd_create_qp` failure (no real IB device). **On a real IB node,
watch for a different signature** — likely an ABI symbol mismatch, a
PMI/PMIx handshake failure, or ORTE failing to attach. Either way it should
fail, not run cleanly. Save whatever you see — that's the point of this
rerun, to document the real-hardware crash signature for comparison.

---

## Step 4 — Add the pre-flight gate and show it catches this before the crash

```bash
mkdir -p ~/xaas-discover  # skip if already cloned
cd ~/xaas-discover 2>/dev/null || git clone https://github.com/jhonnygzz/xaas-discover.git ~/xaas-discover

cat > ~/mpi_e2e_test/preflight_launch.py << 'EOF'
import subprocess, sys, os
sys.path.insert(0, os.path.expanduser("~/xaas-discover"))
from xaas_discover.mpi import detect_mpi, check_abi_compatibility

binary = sys.argv[1]
nranks = sys.argv[2]

ldd_out = subprocess.run(["ldd", binary], capture_output=True, text=True).stdout
if "libmpich" in ldd_out or "libmpi.so.12" in ldd_out:
    container_abi = "mpich-abi"
elif "libmpi.so.40" in ldd_out or "libopen-rte" in ldd_out:
    container_abi = "openmpi"
else:
    container_abi = "unknown"

host_info = detect_mpi()
result = check_abi_compatibility(container_abi, host_info)

if not result["compatible"]:
    print(f"BLOCKED before launch: {result['recommendation']}")
    sys.exit(1)

print(f"ABI check passed ({container_abi} == {host_info.abi_family}) — launching")
subprocess.run(["mpirun", "-np", nranks, binary])
EOF

echo "=== Mismatched binary (should be blocked, no crash) ==="
python3 ~/mpi_e2e_test/preflight_launch.py ~/mpi_e2e_test/mpi_hello_mpich 2

echo "=== Matched binary (should run normally) ==="
python3 ~/mpi_e2e_test/preflight_launch.py ~/mpi_e2e_test/mpi_hello_openmpi 2
```

Expect: mismatched binary prints `BLOCKED before launch: ...` and exits
without crashing; matched binary prints `ABI check passed ...` and then
the two `rank X/2: allreduce sum = 1` lines.

---

## Step 5 — Capture IB fabric diagnostics (new for this rerun — wasn't possible before)

```bash
mkdir -p ~/xaas-discover/results/mpi_e2e_demo_ib_rerun
ibstat > ~/xaas-discover/results/mpi_e2e_demo_ib_rerun/ibstat_output.txt
ibv_devinfo > ~/xaas-discover/results/mpi_e2e_demo_ib_rerun/ibv_devinfo_output.txt 2>&1
```

---

## Step 6 — Save artifacts and commit/push

```bash
cp ~/mpi_e2e_test/crash_without_check.log ~/xaas-discover/results/mpi_e2e_demo_ib_rerun/
python3 ~/mpi_e2e_test/preflight_launch.py ~/mpi_e2e_test/mpi_hello_mpich 2 \
  > ~/xaas-discover/results/mpi_e2e_demo_ib_rerun/blocked_with_check.log 2>&1
python3 ~/mpi_e2e_test/preflight_launch.py ~/mpi_e2e_test/mpi_hello_openmpi 2 \
  > ~/xaas-discover/results/mpi_e2e_demo_ib_rerun/succeeded_matched.log 2>&1

cd ~/xaas-discover
git add results/mpi_e2e_demo_ib_rerun/
git commit -m "Rerun MPI ABI demo on real InfiniBand node: fabric diagnostics + crash signature comparison"
git push
```

---

## What to report back / discuss
- Did `ibstat`/`ibv_devices` show a real active IB device? (paste output)
- Did the Step 3 crash signature differ from the CPU-container run (UCX
  queue-pair failure)? If so, what was the actual error (undefined symbol,
  PMIx mismatch, ORTE attach failure, something else)?
- Did Steps 4's block/pass behavior still work identically? (it should —
  the check only inspects `ldd` output + `detect_mpi()`, not the fabric)
- Any node-specific setup needed to get IB working that should be folded
  into a "how to provision an IB-capable node" note for next time.

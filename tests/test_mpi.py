#!/usr/bin/env python3
"""
test_mpi.py — Regression tests for xaas_discover.mpi ABI detection/checking.

What this tests
----------------
1. check_abi_compatibility() correctly matches/blocks/flags-unknown based on
   abi_family alone (mocked MpiInfo — no real MPI needed).
2. check_abi_compatibility() treats differing *versions* within the same ABI
   family (e.g. two "mpich-abi" releases) as compatible — this is a design
   confirmation (MPICH ABI Compatibility Initiative), not a bug: see item #4
   in results/early/mpi_e2e_demo_ib_rerun2/.
3. The fabric_note surfaces when IB hardware is present without UCX.
4. End-to-end regression of the real-hardware crash repro from the MPI ABI
   demo (results/early/mpi_e2e_demo_ib_rerun*/): a binary linked against one MPI
   ABI, run with LD_PRELOAD substituting the other ABI's shared library,
   must crash — and check_abi_compatibility() must BLOCK it before launch
   using only `ldd` + detect_mpi(), with no fabric/hardware dependency.
   Skipped (not failed) if mpicc/mpirun for both OpenMPI and MPICH aren't
   available side by side on this host.

Usage
-----
    python3 tests/test_mpi.py
"""

import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

# Locate the repo root so this script can be run directly from tests/.
_REPO_ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(_REPO_ROOT))

from xaas_discover.mpi import MpiInfo, check_abi_compatibility  # noqa: E402

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

PASS = "\033[32mPASS\033[0m"
FAIL = "\033[31mFAIL\033[0m"
SKIP = "\033[33mSKIP\033[0m"
_failures: list[str] = []


def check(name: str, condition: bool, detail: str = "") -> None:
    if condition:
        print(f"  {PASS}  {name}")
    else:
        msg = f"  {FAIL}  {name}" + (f": {detail}" if detail else "")
        print(msg)
        _failures.append(name)


def skip(name: str, reason: str) -> None:
    print(f"  {SKIP}  {name}: {reason}")


def section(title: str) -> None:
    print(f"\n{'=' * 60}\n{title}\n{'=' * 60}")


_MPI_HELLO_C = """\
#include <mpi.h>
#include <stdio.h>
int main(int argc, char **argv) {
    MPI_Init(&argc, &argv);
    int rank, size;
    MPI_Comm_rank(MPI_COMM_WORLD, &rank);
    MPI_Comm_size(MPI_COMM_WORLD, &size);
    int val = rank, sum;
    MPI_Allreduce(&val, &sum, 1, MPI_INT, MPI_SUM, MPI_COMM_WORLD);
    printf("rank %d/%d: allreduce sum = %d\\n", rank, size, sum);
    MPI_Finalize();
    return 0;
}
"""


def _find_lib(*names: str) -> str | None:
    """Find a shared library by name via ldconfig -p."""
    out = subprocess.run(["ldconfig", "-p"], capture_output=True, text=True).stdout
    for line in out.splitlines():
        for name in names:
            if name in line and "=>" in line:
                return line.split("=>")[-1].strip()
    return None


# ---------------------------------------------------------------------------
# Test 1 — check_abi_compatibility: family match / mismatch / unknown
# ---------------------------------------------------------------------------

section("1. check_abi_compatibility — family-level match/mismatch/unknown")

_openmpi_host = MpiInfo(implementation="openmpi", version="4.1.6", abi_family="openmpi")
_mpich_host = MpiInfo(implementation="mpich", version="4.2.0", abi_family="mpich-abi")
_no_mpi_host = MpiInfo()

r = check_abi_compatibility("openmpi", _openmpi_host)
check("matched abi_family -> compatible", r["compatible"] is True, f"got {r}")

r = check_abi_compatibility("mpich-abi", _openmpi_host)
check("mismatched abi_family -> blocked", r["compatible"] is False, f"got {r}")
check("blocked recommendation mentions mismatch", "mismatch" in r["recommendation"].lower())

r = check_abi_compatibility("openmpi", _no_mpi_host)
check("no host MPI -> blocked as unknown", r["compatible"] is False, f"got {r}")
check("host_abi is None when undetected", r["host_abi"] is None)

# ---------------------------------------------------------------------------
# Test 2 — Partial/version mismatches within the same ABI family (item #4)
# ---------------------------------------------------------------------------

section("2. Same-family, different-version pairs (MPICH ABI Compat Initiative)")

# container built against an older MPICH-ABI release, host has a newer one
# (or MVAPICH2 / Intel MPI, which also report abi_family == "mpich-abi")
_mpich_old = MpiInfo(implementation="mpich", version="3.4.3", abi_family="mpich-abi")
_mvapich_host = MpiInfo(implementation="mvapich2", version="2.3.7", abi_family="mpich-abi")

r = check_abi_compatibility("mpich-abi", _mpich_old)
check("mpich-abi container vs different mpich version host -> compatible",
      r["compatible"] is True, f"got {r}")

r = check_abi_compatibility("mpich-abi", _mvapich_host)
check("mpich-abi container vs mvapich2 host -> compatible (same family)",
      r["compatible"] is True, f"got {r}")
check("compatible recommendation does not warn about version",
      "mismatch" not in r["recommendation"].lower())

# ---------------------------------------------------------------------------
# Test 3 — fabric_note: IB hardware present without UCX (item #7)
# ---------------------------------------------------------------------------

section("3. fabric_note — IB hardware present but no UCX detected")

_ib_no_ucx = MpiInfo(
    implementation="openmpi", version="4.1.6", abi_family="openmpi",
    ib_devices=["mlx5_0"], has_ucx=False,
)
r = check_abi_compatibility("openmpi", _ib_no_ucx)
check("fabric_note set when IB present without UCX", r["fabric_note"] is not None, f"got {r}")
check("fabric_note mentions mlx5_0", "mlx5_0" in (r["fabric_note"] or ""))

_ib_with_ucx = MpiInfo(
    implementation="openmpi", version="4.1.6", abi_family="openmpi",
    ib_devices=["mlx5_0"], has_ucx=True,
)
r = check_abi_compatibility("openmpi", _ib_with_ucx)
check("fabric_note absent when UCX present", r["fabric_note"] is None, f"got {r}")

r = check_abi_compatibility("openmpi", _openmpi_host)  # no ib_devices at all
check("fabric_note absent when no IB devices", r["fabric_note"] is None, f"got {r}")

# ---------------------------------------------------------------------------
# Test 3b — Open MPI PML excluded by a params file (Debian/Ubuntu default)
# ---------------------------------------------------------------------------
# On the two-node ConnectX-6 runs, UCX was installed yet Open MPI chose
# ob1/TCP.  Debian and Ubuntu ship "pml = ^ucx" in
# /etc/openmpi/openmpi-mca-params.conf; the check should say so.

section("3b. fabric_note — UCX installed but excluded by an MCA setting")

import tempfile as _tf
from xaas_discover.mpi.detect import _parse_mca_file, pml_excludes_ucx  # noqa: E402

with _tf.TemporaryDirectory() as _d:
    _conf = Path(_d) / "openmpi-mca-params.conf"
    _conf.write_text("# Debian default\nbtl = ^uct,openib\npml = ^ucx\nosc = ^ucx\n")
    check("params file parsed: pml = ^ucx", _parse_mca_file(_conf, "pml") == "^ucx")

check("'^ucx' excludes ucx", pml_excludes_ucx("^ucx"))
check("'ob1' excludes ucx", pml_excludes_ucx("ob1"))
check("'ucx' does not exclude ucx", not pml_excludes_ucx("ucx"))
check("unset does not exclude ucx", not pml_excludes_ucx(None))

_excluded = MpiInfo(implementation="openmpi", version="4.1.6", abi_family="openmpi",
                    ib_devices=["mlx5_0"], has_ucx=True,
                    ompi_pml_setting="^ucx",
                    ompi_pml_source="/etc/openmpi/openmpi-mca-params.conf")
r = check_abi_compatibility("openmpi", _excluded)
check("compatible ABI still compatible", r["compatible"] is True)
check("fabric note set when ucx PML excluded", r["fabric_note"] is not None)
check("fabric note gives the fix (--mca pml ucx)",
      r["fabric_note"] is not None and "--mca pml ucx" in r["fabric_note"])

_ok = MpiInfo(implementation="openmpi", version="4.1.6", abi_family="openmpi",
              ib_devices=["mlx5_0"], has_ucx=True)
r = check_abi_compatibility("openmpi", _ok)
check("no fabric note when nothing excludes ucx", r["fabric_note"] is None)

# ---------------------------------------------------------------------------
# Test 4 — End-to-end regression: real ABI-substitution crash + preflight block
# ---------------------------------------------------------------------------

section("4. End-to-end: LD_PRELOAD ABI substitution crash + preflight gate")

mpicc_openmpi = shutil.which("mpicc.openmpi")
mpicc_mpich = shutil.which("mpicc.mpich")
mpirun = shutil.which("mpirun")
libmpi40 = _find_lib("libmpi.so.40")
libmpich12 = _find_lib("libmpich.so.12")

if not (mpicc_openmpi and mpicc_mpich and mpirun and libmpi40 and libmpich12):
    skip(
        "end-to-end ABI substitution regression",
        "requires mpicc.openmpi, mpicc.mpich, mpirun, libmpi.so.40 and "
        "libmpich.so.12 installed side by side (see results/early/mpi_e2e_demo_ib_rerun*/)",
    )
else:
    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)
        src = tmp_path / "mpi_hello.c"
        src.write_text(_MPI_HELLO_C)

        bin_mpich = tmp_path / "mpi_hello_mpich"
        bin_openmpi = tmp_path / "mpi_hello_openmpi"
        subprocess.run([mpicc_mpich, str(src), "-o", str(bin_mpich)], check=True)
        subprocess.run([mpicc_openmpi, str(src), "-o", str(bin_openmpi)], check=True)

        ldd_mpich = subprocess.run(["ldd", str(bin_mpich)], capture_output=True, text=True).stdout
        check("mpich binary links libmpich.so.12", "libmpich.so.12" in ldd_mpich)

        # (a) True ABI substitution via LD_PRELOAD must crash.
        proc = subprocess.run(
            [str(bin_mpich)],
            env={**__import__("os").environ, "LD_PRELOAD": libmpi40},
            capture_output=True, text=True,
        )
        check(
            "LD_PRELOAD substitution segfaults (signal 11)",
            proc.returncode == -11,
            f"got returncode={proc.returncode}, stderr={proc.stderr[-300:]!r}",
        )

        # (b) The pre-flight gate must block this *before* any launch, using
        #     only ldd output + detect_mpi() — never actually substituting
        #     libraries or depending on the crash happening.
        from xaas_discover.mpi import detect_mpi

        container_abi = "mpich-abi" if "libmpich" in ldd_mpich else "unknown"
        host_info = detect_mpi()
        gate_result = check_abi_compatibility(container_abi, host_info)

        if host_info.abi_family == "mpich-abi":
            skip(
                "preflight-blocks-mismatch assertion",
                "host default MPI is already mpich-abi on this machine, "
                "so this container/host pair is not actually mismatched",
            )
        else:
            check(
                "preflight check blocks the mismatched binary before launch",
                gate_result["compatible"] is False,
                f"got {gate_result}",
            )

# ---------------------------------------------------------------------------
# 5. resolve_loaded_mpi: the loader, not the user, says what will be loaded
# ---------------------------------------------------------------------------

section("5. Loader-resolved MPI library (mocked loader output)")
import xaas_discover.mpi.resolve as rs  # noqa: E402

_TRACE_PRELOAD = """\tlinux-vdso.so.1 (0x00007ffd)
\t/usr/lib/x86_64-linux-gnu/libmpi.so.40 (0x00007f01)
\tlibmpich.so.12 => /usr/lib/x86_64-linux-gnu/libmpich.so.12 (0x00007f02)
\tlibc.so.6 => /lib/x86_64-linux-gnu/libc.so.6 (0x00007f03)
"""
_TRACE_RENAMED = """\tlibmpich.so.12 => /opt/hostmpi/libmpich.so.12 (0x00007f02)
\tlibopen-pal.so.40 => not found
"""
_SONAMES = {"/usr/lib/x86_64-linux-gnu/libmpi.so.40": "libmpi.so.40",
            "/usr/lib/x86_64-linux-gnu/libmpich.so.12": "libmpich.so.12",
            "/opt/hostmpi/libmpich.so.12": "libmpi.so.40"}


def _fake_run_factory(trace):
    class R:
        def __init__(self, out): self.stdout, self.stderr, self.returncode = out, "", 0
    def run(cmd, **kw):
        if "readelf" in cmd:
            so = _SONAMES.get(cmd[-1])
            return R(f" 0x0e (SONAME) Library soname: [{so}]\n" if so else "")
        return R(trace)
    return run


_orig_run = rs.subprocess.run
try:
    rs.subprocess.run = _fake_run_factory(_TRACE_PRELOAD)
    r = rs.resolve_loaded_mpi("/x/app", env={"LD_PRELOAD": "/usr/lib/x86_64-linux-gnu/libmpi.so.40"})
    check("preloaded library is first in load order", r["family"] == "openmpi", str(r))
    check("both families reported", r["families"] == ["mpich-abi", "openmpi"], str(r["families"]))
    check("LD_PRELOAD passed to the loader", "LD_PRELOAD=/usr/lib/x86_64-linux-gnu/libmpi.so.40" in r["command"])

    rs.subprocess.run = _fake_run_factory(_TRACE_RENAMED)
    r = rs.resolve_loaded_mpi("/opt/app", prefix=["apptainer", "exec", "img.sif"])
    check("renamed library classified by its own SONAME", r["family"] == "openmpi", str(r))
    check("missing dependency reported", r["missing"] == ["libopen-pal.so.40"], str(r["missing"]))
    check("prefix used for the loader", r["command"][:3] == ["apptainer", "exec", "img.sif"])

    rs.subprocess.run = _fake_run_factory("\tlibc.so.6 => /lib/libc.so.6 (0x1)\n")
    check("no MPI loaded -> no_mpi", rs.resolve_loaded_mpi("/bin/true")["status"] == "no_mpi")
finally:
    rs.subprocess.run = _orig_run

# ---------------------------------------------------------------------------
# 6. No mpirun: identify MPI from the compiler wrapper (Cray, srun systems)
# ---------------------------------------------------------------------------

section("6. MPI behind a compiler wrapper, no mpirun (Cray MPICH, Slurm)")
import os, tempfile, shutil as _sh  # noqa: E402
import xaas_discover.mpi.detect as md  # noqa: E402

_tmp = tempfile.mkdtemp()
try:
    cray_bin = os.path.join(_tmp, "opt/cray/pe/mpich/9.1.0/ofi/gnu/12.3/bin")
    os.makedirs(cray_bin); os.makedirs(os.path.join(cray_bin, "../lib"))
    open(os.path.join(cray_bin, "mpicc"), "w").close()
    impl, abi, ver, how = md._classify_from_wrapper(os.path.join(cray_bin, "mpicc"))
    check("Cray MPICH recognised by its path", impl == "cray-mpich" and abi == "mpich-abi", str((impl, abi)))
    check("version from the path, not the compiler", ver == "9.1.0", str(ver))

    _orig = md._run
    md._run = lambda cmd, **kw: "gcc (GCC) 14.3.0"
    gen_bin = os.path.join(_tmp, "usr/local/mpi/bin"); os.makedirs(gen_bin)
    os.makedirs(os.path.join(_tmp, "usr/local/mpi/lib"))
    open(os.path.join(gen_bin, "mpicc"), "w").close()
    real12 = next((p for p in ("/usr/lib/x86_64-linux-gnu/libmpich.so.12",) if os.path.exists(p)), None)
    if real12:
        _sh.copy(os.path.realpath(real12), os.path.join(_tmp, "usr/local/mpi/lib/libmpich.so.12"))
        impl, abi, ver, how = md._classify_from_wrapper(os.path.join(gen_bin, "mpicc"))
        check("generic MPICH from its library SONAME", (impl, abi) == ("mpich", "mpich-abi"), str((impl, abi, how)))
        check("compiler version not taken as MPI version", ver is None, str(ver))
    else:
        skip("generic MPICH from its library SONAME", "no libmpich.so.12 on this host")

    md._run = lambda cmd, **kw: "cxi:\n    version: 0.1\nofi_rxm:\n    version: 203.10\ntcp:\n"
    check("fi_info --list parsed to provider names", md._detect_fabric_providers() == ["cxi", "ofi_rxm", "tcp"],
          str(md._detect_fabric_providers()))
    md._run = _orig
    from xaas_discover.mpi.resolve import family_of_soname as _f
    check("Cray library SONAME is MPICH ABI", _f("libmpi_gnu_123.so.12") == "mpich-abi")
finally:
    _sh.rmtree(_tmp, ignore_errors=True)

# ---------------------------------------------------------------------------
# Summary
# ---------------------------------------------------------------------------

section("Summary")
if _failures:
    print(f"\n{len(_failures)} test(s) FAILED:")
    for f in _failures:
        print(f"  - {f}")
    sys.exit(1)
else:
    print("\nAll tests passed.")
    sys.exit(0)

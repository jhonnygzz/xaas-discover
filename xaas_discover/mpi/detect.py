"""
xaas_discover.mpi.detect — Runtime MPI detection and ABI compatibility check.

Determines at deploy time:
  1. Which MPI implementation is installed (OpenMPI, MPICH, MVAPICH2, Cray MPI)
  2. What version
  3. What ABI family it belongs to (OpenMPI ABI vs MPICH ABI)
  4. What network fabric / libfabric providers are available on the host
  5. Whether it is ABI-compatible with the MPI a container was compiled against

ABI family background
---------------------
Two largely-incompatible MPI ABIs exist in the HPC world:

  "openmpi"   — OpenMPI's own ABI (major.minor versioned; not MPICH-compatible)
  "mpich-abi" — The MPICH ABI, shared by MPICH, MVAPICH2, Intel MPI, and
                Cray MPICH.  Binaries compiled against any one of these can
                load any other at runtime, provided the MPICH ABI version
                (typically encoded in the soname) matches.

If a container's MPI binary was linked against OpenMPI and the host has only
MPICH (or vice versa), dlopen will fail at runtime.  This module surfaces
that mismatch before the job is submitted.

Public API
----------
    detect_mpi()                              → MpiInfo
    check_abi_compatibility(abi, host_info)   → dict
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


# ---------------------------------------------------------------------------
# Data structure
# ---------------------------------------------------------------------------

@dataclass
class MpiInfo:
    """Everything the probe discovered about the host MPI installation."""

    implementation: str | None = None
    # "openmpi" | "mpich" | "mvapich2" | "cray-mpich" | None

    version: str | None = None
    # Dotted version string, e.g. "4.1.5"

    vendor_string: str | None = None
    # Raw first non-empty line from `mpirun --version`

    abi_family: str | None = None
    # "openmpi" | "mpich-abi" | None

    fabric_providers: list[str] = field(default_factory=list)
    # libfabric provider names returned by `fi_info --list`

    ib_devices: list[str] = field(default_factory=list)
    # InfiniBand device names from /sys/class/infiniband/

    has_ucx: bool = False
    # Whether libucx (libucs.so) is resolvable on the host's linker search
    # path — UCX is what lets MPICH/OpenMPI actually use verbs/IB transports
    # rather than falling back to TCP.

    network_interfaces: list[str] = field(default_factory=list)
    # Host network interfaces (from /sys/class/net/), excluding loopback

    mpirun_path: str | None = None
    # Absolute path to the mpirun/mpiexec binary found

    mpicc_path: str | None = None
    # Absolute path to mpicc, used to extract compile-time include paths

    include_paths: list[str] = field(default_factory=list)
    # Header search paths from `mpicc --showme:incdirs` (OpenMPI) or
    # `mpicc -compile_info` (MPICH) — useful for cross-compilation checks

    warning: str | None = None
    # Set when detection partially failed but a best-effort result was returned

    ompi_pml_setting: str | None = None
    # Value of Open MPI's "pml" MCA parameter if set outside the command
    # line, e.g. "^ucx" (Debian and Ubuntu packages ship this default).
    ompi_pml_source: str | None = None
    # Where that value came from: an environment variable or a params file

    def to_dict(self) -> dict[str, Any]:
        return {
            "implementation":   self.implementation,
            "version":          self.version,
            "abi_family":       self.abi_family,
            "fabric_providers": self.fabric_providers,
            "ib_devices":       self.ib_devices,
            "has_ucx":          self.has_ucx,
            "network_interfaces": self.network_interfaces,
            "mpirun_path":      self.mpirun_path,
            "warning":          self.warning,
            "ompi_pml_setting": self.ompi_pml_setting,
            "ompi_pml_source":  self.ompi_pml_source,
        }


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _run(cmd: list[str], timeout: int = 5) -> str:
    """
    Run *cmd* and return combined stdout+stderr as a stripped string.
    Returns "" on any failure — callers must treat empty string as "not found".
    """
    try:
        proc = subprocess.run(
            cmd, capture_output=True, text=True, timeout=timeout,
        )
        return (proc.stdout + proc.stderr).strip()
    except (FileNotFoundError, subprocess.TimeoutExpired, OSError):
        return ""


def _find_binary(*names: str) -> str | None:
    """Return the absolute path of the first *names* binary found on PATH."""
    for name in names:
        path = shutil.which(name)
        if path:
            return path
    return None


def _classify_implementation(vendor_str: str) -> tuple[str | None, str | None]:
    """
    Parse the vendor string from `mpirun --version` and return
    (implementation, abi_family).
    """
    # OpenMPI / OpenRTE / PRTE (newer OpenMPI uses PRTE launcher)
    if re.search(r"Open MPI|OpenRTE|PRTE", vendor_str, re.IGNORECASE):
        return "openmpi", "openmpi"

    # Cray MPICH must be checked before generic MPICH because Cray version
    # strings contain both "Cray" and "MPICH".
    if re.search(r"cray", vendor_str, re.IGNORECASE):
        return "cray-mpich", "mpich-abi"

    # MVAPICH2 must be checked before MPICH for the same reason.
    if re.search(r"MVAPICH", vendor_str, re.IGNORECASE):
        return "mvapich2", "mpich-abi"

    # Intel MPI also identifies as HYDRA / MPICH internally.
    if re.search(r"Intel.*MPI|I_MPI", vendor_str, re.IGNORECASE):
        return "intel-mpi", "mpich-abi"

    # Plain MPICH — matches "HYDRA" (its process manager) or literal "MPICH".
    if re.search(r"HYDRA|MPICH", vendor_str, re.IGNORECASE):
        return "mpich", "mpich-abi"

    return None, None


def _classify_from_wrapper(mpicc: str) -> tuple[str | None, str | None, str | None, str]:
    """
    Identify the MPI behind a compiler wrapper when there is no mpirun to ask
    (Cray systems launch with srun).  The wrapper's --version prints the
    underlying compiler's version, not MPI's, so it is not used for the
    version.  The family comes from the SONAME of the MPI library in the
    wrapper's installation prefix; Cray MPICH is recognised by its path or by
    the CRAY_MPICH_VERSION variable that its module sets.
    Returns (implementation, abi_family, version, how).
    """
    from .resolve import family_of_soname, _soname   # local: avoid import cycle
    real = os.path.realpath(mpicc)
    prefix = os.path.dirname(os.path.dirname(real))
    cray = "/cray/" in real or bool(os.environ.get("CRAY_MPICH_VERSION"))
    m = re.search(r"/mpich/(\d+(?:\.\d+)+)/", real)
    version = os.environ.get("CRAY_MPICH_VERSION") or (m.group(1) if m else None)

    family = None
    for libdir in ("lib", "lib64"):
        d = os.path.join(prefix, libdir)
        try:
            names = sorted(os.listdir(d))
        except OSError:
            continue
        for n in names:
            if re.match(r"lib(mpi|mpich)(_[A-Za-z0-9]+)*\.so(\.\d+)*$", n):
                family = family_of_soname(_soname(os.path.join(d, n), []))
                if family:
                    break
        if family:
            break

    if cray:
        return "cray-mpich", family or "mpich-abi", version, "by its path"
    vendor = _run([mpicc, "--version"])
    impl, abi = _classify_implementation(vendor)
    if family == "openmpi":
        return "openmpi", family, None, "by its library SONAME"
    if family == "mpich-abi":
        return impl if impl in ("mpich", "mvapich2", "intel-mpi") else "mpich", family, None, "by its library SONAME"
    if impl:
        return impl, abi, None, "by the wrapper's version string"
    return None, None, None, ""


def _extract_version(vendor_str: str) -> str | None:
    """
    Extract the first dotted version number from *vendor_str*.
    e.g. "Open MPI v4.1.5" → "4.1.5"
    """
    match = re.search(r"v?(\d+\.\d+(?:\.\d+)*)", vendor_str)
    return match.group(1) if match else None


def _detect_fabric_providers() -> list[str]:
    """
    Return libfabric provider names from `fi_info --list`.
    Returns [] if fi_info is not installed (common on non-HPC nodes).
    """
    output = _run(["fi_info", "--list"])
    if not output:
        return []
    providers: list[str] = []
    for line in output.splitlines():
        line = line.strip()
        # fi_info --list outputs one provider name per line; skip blank/comment.
        # Provider names end with ':' ("cxi:"); the indented "version: x"
        # lines under them are not providers.
        if line.endswith(":") and not line.startswith("#"):
            providers.append(line[:-1])
    # Deduplicate while preserving order.
    seen: set[str] = set()
    result: list[str] = []
    for p in providers:
        if p not in seen:
            seen.add(p)
            result.append(p)
    return result


def _detect_ib_devices() -> list[str]:
    """
    Return InfiniBand device names from /sys/class/infiniband/.
    Empty list if no IB devices present.
    """
    ib_path = Path("/sys/class/infiniband")
    if not ib_path.exists():
        return []
    return [d.name for d in ib_path.iterdir() if d.is_symlink() or d.is_dir()]


def _detect_ucx() -> bool:
    """
    Return True if libucx (libucs.so*) is resolvable on the host's dynamic
    linker search path, via `ldconfig -p`.  Returns False if ldconfig is
    unavailable or the library isn't found — treated as "no UCX".
    """
    output = _run(["ldconfig", "-p"])
    return "libucs.so" in output


def _detect_network_interfaces() -> list[str]:
    """
    Return non-loopback network interface names from /sys/class/net/.
    """
    net_path = Path("/sys/class/net")
    if not net_path.exists():
        return []
    return [
        d.name for d in net_path.iterdir()
        if (d.is_symlink() or d.is_dir()) and d.name != "lo"
    ]


def _detect_include_paths(mpicc: str) -> list[str]:
    """
    Extract MPI header include directories from mpicc.
    Tries OpenMPI's --showme:incdirs first, then MPICH's -compile_info.
    Returns [] if neither works.
    """
    # OpenMPI
    output = _run([mpicc, "--showme:incdirs"])
    if output:
        return output.split()

    # MPICH / MVAPICH2
    output = _run([mpicc, "-compile_info"])
    if output:
        # Parse -I flags from the compiler invocation string.
        return [
            flag[2:] for flag in output.split()
            if flag.startswith("-I") and len(flag) > 2
        ]

    return []


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


def _parse_mca_file(path: Path, param: str) -> str | None:
    """Return the value of *param* in an Open MPI mca-params file, or None."""
    try:
        text = path.read_text()
    except OSError:
        return None
    value = None
    for line in text.splitlines():
        line = line.split("#", 1)[0].strip()
        if "=" not in line:
            continue
        key, _, val = line.partition("=")
        if key.strip() == param:
            value = val.strip()  # last assignment wins
    return value


def _detect_ompi_pml_setting(mpirun_path: str | None) -> tuple[str | None, str | None]:
    """
    Find a "pml" MCA setting that would apply to every Open MPI launch on
    this host.  Precedence follows Open MPI: environment over user file over
    system file.  Command-line --mca options cannot be seen from here.

    Debian and Ubuntu set "pml = ^ucx" in /etc/openmpi/openmpi-mca-params.conf,
    which makes Open MPI choose ob1 (TCP) even on an InfiniBand host with UCX
    installed.
    """
    env_val = os.environ.get("OMPI_MCA_pml")
    if env_val:
        return env_val.strip(), "environment (OMPI_MCA_pml)"
    candidates = [Path.home() / ".openmpi" / "mca-params.conf"]
    if mpirun_path:
        prefix = Path(mpirun_path).resolve().parent.parent
        candidates.append(prefix / "etc" / "openmpi-mca-params.conf")
    candidates.append(Path("/etc/openmpi/openmpi-mca-params.conf"))
    for cand in candidates:
        val = _parse_mca_file(cand, "pml")
        if val is not None:
            return val, str(cand)
    return None, None


def pml_excludes_ucx(setting: str | None) -> bool:
    """True if an Open MPI "pml" value prevents the ucx component."""
    if not setting:
        return False
    setting = setting.replace(" ", "")
    if setting.startswith("^"):
        return "ucx" in setting[1:].split(",")
    return "ucx" not in setting.split(",")


def detect_mpi() -> MpiInfo:
    """
    Detect the MPI installation on the current host.

    Returns an MpiInfo with all discovered fields populated.  Fields that
    cannot be determined are left as None or [].  Never raises.
    """
    info = MpiInfo()

    # ---- Step 1: locate mpirun / mpiexec --------------------------------
    info.mpirun_path = _find_binary("mpirun", "mpiexec", "orterun")

    # ---- Step 2: get version string -------------------------------------
    if info.mpirun_path:
        vendor_str = _run([info.mpirun_path, "--version"])
        if vendor_str:
            info.vendor_string = vendor_str.splitlines()[0]  # first line only
            impl, abi = _classify_implementation(vendor_str)
            info.implementation = impl
            info.abi_family     = abi
            info.version        = _extract_version(vendor_str)

            if info.implementation is None:
                info.warning = (
                    f"MPI launcher found at {info.mpirun_path} but implementation "
                    "could not be classified from version string. "
                    f"Raw string: {info.vendor_string!r}"
                )
        else:
            info.warning = (
                f"MPI launcher found at {info.mpirun_path} but --version "
                "produced no output."
            )
    else:
        # No mpirun — check if MPI headers/libraries exist even without a launcher
        # (can happen in some container setups where only the library is bind-mounted).
        mpicc = _find_binary("mpicc", "mpicxx")
        if mpicc:
            impl, abi, ver, how = _classify_from_wrapper(mpicc)
            info.implementation, info.abi_family, info.version = impl, abi, ver
            srun = _find_binary("srun")
            if impl and srun:
                # Cray and other Slurm systems launch MPI with srun.
                info.mpirun_path = srun
                info.warning = (f"No mpirun/mpiexec; {impl} identified {how} "
                                f"from {mpicc}; launcher srun at {srun}.")
            else:
                info.warning = (
                    "No mpirun/mpiexec found, but mpicc was found at "
                    f"{mpicc}. MPI library may be present without a launcher."
                    + (f" Identified {how} as {impl}." if impl else ""))

    # ---- Step 3: mpicc include paths (useful for cross-targeting) -------
    mpicc_path = _find_binary("mpicc")
    if mpicc_path:
        info.mpicc_path    = mpicc_path
        info.include_paths = _detect_include_paths(mpicc_path)

    # ---- Step 4: libfabric providers ------------------------------------
    info.fabric_providers = _detect_fabric_providers()

    # ---- Step 5: InfiniBand devices, UCX, and network interfaces --------
    info.ib_devices          = _detect_ib_devices()
    info.has_ucx             = _detect_ucx()
    info.network_interfaces  = _detect_network_interfaces()

    # ---- Step 6: Open MPI PML restrictions set outside the command line --
    if info.implementation == "openmpi":
        info.ompi_pml_setting, info.ompi_pml_source = (
            _detect_ompi_pml_setting(info.mpirun_path))

    return info


# ---------------------------------------------------------------------------
# ABI compatibility check
# ---------------------------------------------------------------------------

def check_abi_compatibility(container_abi: str, host_info: MpiInfo) -> dict[str, Any]:
    """
    Check if the host MPI is ABI-compatible with the MPI a container was
    compiled against.

    Parameters
    ----------
    container_abi : "mpich-abi" or "openmpi"
        The ABI family the container binary was linked against.
        Should come from container metadata or a label baked in at build time.

    host_info : MpiInfo
        Result of detect_mpi() on the deployment host.

    Returns
    -------
    dict with keys: compatible (bool), container_abi, host_abi, recommendation
    """
    host_abi = host_info.abi_family

    if host_abi is None:
        return {
            "compatible":    False,
            "container_abi": container_abi,
            "host_abi":      None,
            "recommendation": (
                "UNKNOWN: No MPI detected on host. "
                "Container will not be able to use MPI. "
                "Install an MPI implementation before running MPI workloads."
            ),
            "fabric_note":   None,
        }

    # Only the ABI *family* is compared, not the exact version: the MPICH
    # ABI Compatibility Initiative guarantees any MPICH/MVAPICH2/Intel-MPI/
    # Cray-MPICH release sharing "mpich-abi" can load any other at runtime,
    # so a version difference within the same family is not itself a
    # compatibility problem.
    compatible = (host_abi == container_abi)

    if compatible:
        recommendation = (
            f"OK: Host MPI ({host_info.implementation} {host_info.version or ''}) "
            f"is ABI-compatible with container ({container_abi}). "
            "Safe to bind-mount host MPI libraries."
        )
    else:
        recommendation = (
            f"WARNING: ABI mismatch. "
            f"Container was built against {container_abi}, "
            f"but host has {host_abi} ({host_info.implementation} "
            f"{host_info.version or ''}). "
            "Runtime substitution will likely crash at MPI_Init. "
            f"Options: (1) rebuild container against {host_abi}, "
            "(2) install a compatible MPI on the host, "
            "(3) run without host MPI bind-mount (performance penalty)."
        )

    fabric_note = None
    if host_info.ib_devices and not host_info.has_ucx:
        fabric_note = (
            "NOTE: Host has InfiniBand device(s) "
            f"({', '.join(host_info.ib_devices)}) but no UCX library was "
            "detected. MPI traffic will likely fall back to a slower "
            "transport (e.g. TCP) regardless of ABI compatibility — "
            "install a UCX-enabled MPI build to use the fabric."
        )
    elif (host_info.ib_devices and host_info.has_ucx
          and host_info.implementation == "openmpi"
          and pml_excludes_ucx(host_info.ompi_pml_setting)):
        dev = host_info.ib_devices[0]
        fabric_note = (
            "NOTE: Host has InfiniBand device(s) "
            f"({', '.join(host_info.ib_devices)}) and UCX, but Open MPI's "
            f"ucx PML is excluded by {host_info.ompi_pml_source} "
            f"(pml = {host_info.ompi_pml_setting}). The default selection "
            "will use ob1 over TCP. To use the fabric, launch with "
            f"--mca pml ucx -x UCX_NET_DEVICES={dev}:1"
        )

    return {
        "compatible":    compatible,
        "container_abi": container_abi,
        "host_abi":      host_abi,
        "recommendation": recommendation,
        "fabric_note":   fabric_note,
    }


# ---------------------------------------------------------------------------
# probe_mpi: structured dict output for system_probe
# ---------------------------------------------------------------------------

def probe_mpi() -> dict[str, Any]:
    """
    Run detect_mpi() and return a JSON-serialisable dict.

    This is the function called by xaas_discover.probe.
    """
    info = detect_mpi()

    if info.mpirun_path is None and info.mpicc_path is None:
        return {
            "status":  "no_mpi",
            "note":    "No MPI launcher or compiler found (mpirun/mpiexec/mpicc).",
            "fabric_providers":  info.fabric_providers,
            "ib_devices":        info.ib_devices,
            "has_ucx":           info.has_ucx,
            "network_interfaces": info.network_interfaces,
        }

    result: dict[str, Any] = {
        "status":          "ok" if info.warning is None else "partial",
        "implementation":  info.implementation,
        "version":         info.version,
        "abi_family":      info.abi_family,
        "mpirun_path":     info.mpirun_path,
        "fabric_providers": info.fabric_providers,
        "ib_devices":       info.ib_devices,
        "has_ucx":          info.has_ucx,
        "network_interfaces": info.network_interfaces,
    }
    if info.ompi_pml_setting is not None:
        result["ompi_pml_setting"] = info.ompi_pml_setting
        result["ompi_pml_source"] = info.ompi_pml_source
    if info.warning:
        result["warning"] = info.warning
    return result

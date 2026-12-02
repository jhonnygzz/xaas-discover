"""
resolve.py: find out which MPI library a launch will actually load.

The ABI check needs two facts: the MPI ABI family the application binary was
built against, and the family of the library the dynamic loader will give it
at run time.  The first is in the binary (its NEEDED entries).  The second
depends on the launch environment: LD_PRELOAD, LD_LIBRARY_PATH and, inside a
container, whatever the site bind-mounted over the image's files.  Reading it
from the host's default MPI is wrong whenever any of those are in play, and
asking the user is circular.

This module asks the loader itself.  With LD_TRACE_LOADED_OBJECTS=1 set, the
glibc dynamic loader resolves every library the program would load, in the
launch environment, prints the list and exits without running the program.
Each resolved file is then classified by its own SONAME, read from the file,
so a library bound in under another name is classified by what it is, not by
the name it was given.  The first MPI library in load order is the one whose
symbols the program binds to (preloaded objects come first).

The idea of checking every component the loader actually brought in, rather
than what was declared at build time, follows Jammer, Iwainsky and Bischof,
"Leveraging the MPI ABI for Binary-Level Detection of MPI Traits",
EuroMPI 2026.
"""

from __future__ import annotations

import re
import subprocess
from typing import Any

_SONAME_FAMILY = (
    # MPI-5.0 standard ABI: the library must be named mpi_abi (Section 21.2.1).
    (re.compile(r"^libmpi_abi\.so(\.\d+)*$"), "mpi-abi"),
    (re.compile(r"^libmpich\.so\.12$"), "mpich-abi"),
    # Intel MPI (libmpi.so.12) and Cray MPICH (libmpi_gnu_123.so.12 and the
    # like: one library per compiler, same MPICH ABI version 12).
    (re.compile(r"^libmpi(_[A-Za-z0-9]+)*\.so\.12$"), "mpich-abi"),
    (re.compile(r"^libmpi\.so\.40$"), "openmpi"),
)
# A file name that looks like an MPI library, before its SONAME is read.
_MPI_NAME = re.compile(r"lib(mpi|mpich|mpi_abi)\.so")

# "libfoo.so.1 => /path/libfoo.so.1 (0x...)", "libfoo.so.1 => not found",
# "/path/preloaded.so (0x...)"
_ARROW = re.compile(r"^\s*(\S+)\s+=>\s+(\S+)(?:\s+\(0x[0-9a-f]+\))?\s*$")
_NOTFOUND = re.compile(r"^\s*(\S+)\s+=>\s+not found\s*$")
_BARE = re.compile(r"^\s*(/\S+)\s+\(0x[0-9a-f]+\)\s*$")


def family_of_soname(soname: str | None) -> str | None:
    if not soname:
        return None
    for pat, fam in _SONAME_FAMILY:
        if pat.match(soname):
            return fam
    return None


def parse_trace(text: str) -> list[dict[str, Any]]:
    """Parse loader trace output into [{name, path, found}] in load order."""
    out: list[dict[str, Any]] = []
    for line in text.splitlines():
        m = _NOTFOUND.match(line)
        if m:
            out.append({"name": m.group(1), "path": None, "found": False})
            continue
        m = _ARROW.match(line)
        if m:
            out.append({"name": m.group(1), "path": m.group(2), "found": True})
            continue
        m = _BARE.match(line)
        if m:
            path = m.group(1)
            out.append({"name": path.rsplit("/", 1)[-1], "path": path, "found": True})
    return out


def _soname(path: str, prefix: list[str]) -> str | None:
    proc = subprocess.run(prefix + ["readelf", "-d", path],
                          capture_output=True, text=True, check=False)
    m = re.search(r"Library soname: \[(.*?)\]", proc.stdout)
    return m.group(1) if m else None


def resolve_loaded_mpi(binary: str, env: dict[str, str] | None = None,
                       prefix: list[str] | None = None,
                       timeout: int = 30) -> dict[str, Any]:
    """
    Ask the dynamic loader which MPI library BINARY would get.

    env:    variables the launch sets (LD_PRELOAD, LD_LIBRARY_PATH, ...).
    prefix: command that enters the launch's execution context, for example
            ["apptainer", "exec", "--bind", "a:b", "image.sif"]; [] for the host.

    Returns {"status", "mpi_libraries": [{name, path, soname, family}],
             "family": family of the first MPI library in load order,
             "families": set of all families seen, "missing": [names]}.
    status is "ok", "no_mpi" (nothing MPI-like loaded), or "error".
    """
    prefix = list(prefix or [])
    env_args = [f"{k}={v}" for k, v in (env or {}).items()]
    cmd = prefix + ["env", "LD_TRACE_LOADED_OBJECTS=1"] + env_args + [binary]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True,
                              timeout=timeout, check=False)
    except (FileNotFoundError, OSError, subprocess.TimeoutExpired) as exc:
        return {"status": "error", "error": str(exc), "command": cmd}

    entries = parse_trace(proc.stdout)
    if not entries:
        return {"status": "error", "command": cmd,
                "error": (proc.stderr or proc.stdout).strip()[:500] or "no loader output"}

    missing = [e["name"] for e in entries if not e["found"]]
    mpi_libs: list[dict[str, Any]] = []
    for e in entries:
        if not e["found"]:
            if _MPI_NAME.search(e["name"]):
                mpi_libs.append({"name": e["name"], "path": None,
                                 "soname": None, "family": None})
            continue
        # Classify any MPI-looking name, and also anything whose own SONAME is
        # an MPI one (a library bound in under an unrelated name).
        soname = _soname(e["path"], prefix) if _MPI_NAME.search(e["name"] + e["path"]) else None
        fam = family_of_soname(soname)
        if fam or _MPI_NAME.search(e["name"]):
            mpi_libs.append({"name": e["name"], "path": e["path"],
                             "soname": soname, "family": fam})

    families = sorted({m["family"] for m in mpi_libs if m["family"]})
    first = next((m["family"] for m in mpi_libs if m["family"]), None)
    return {
        "status":        "ok" if mpi_libs else "no_mpi",
        "command":       cmd,
        "mpi_libraries": mpi_libs,
        "family":        first,
        "families":      families,
        "missing":       missing,
    }

#!/usr/bin/env python3
"""check_binary.py BINARY --loaded LIB [--in "apptainer exec image.sif"]

Runs the xaas-discover pre-flight check for one launch: BINARY is the
program (classified from its NEEDED entries), LIB is the MPI library that
the launch will actually load (the host's library, a preloaded one, or one
bound into a container).  The check is told the family of LIB, which is how
a deployment tool would use it: run in the environment the job will use.
--in runs readelf on BINARY inside a container.  Prints one JSON line.
"""
import dataclasses, json, re, shlex, subprocess, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from xaas_discover.mpi.detect import detect_mpi, check_abi_compatibility  # noqa: E402


def family_of(names: str):
    if re.search(r"libmpich\.so\.12|libmpi\.so\.12", names):
        return "mpich-abi"
    if re.search(r"libmpi\.so\.40", names):
        return "openmpi"
    return None


args = sys.argv[1:]
binary = args[0]
loaded = args[args.index("--loaded") + 1]
prefix = shlex.split(args[args.index("--in") + 1]) if "--in" in args else []
needed = subprocess.run(prefix + ["readelf", "-d", binary], capture_output=True, text=True).stdout
soname = subprocess.run(["readelf", "-d", loaded], capture_output=True, text=True).stdout
bin_family = family_of(" ".join(re.findall(r"\[(.*?)\]", needed)))
lib_family = family_of(" ".join(re.findall(r"Library soname: \[(.*?)\]", soname)))
host = detect_mpi()
host = dataclasses.replace(host, abi_family=lib_family)   # the library this launch loads
v = check_abi_compatibility(bin_family or "unknown", host)
print(json.dumps({"binary": binary, "binary_family": bin_family, "loaded_library": loaded,
                  "loaded_family": lib_family, "compatible": v["compatible"],
                  "recommendation": v["recommendation"]}))

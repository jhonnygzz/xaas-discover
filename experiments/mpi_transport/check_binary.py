#!/usr/bin/env python3
"""check_binary.py BINARY [--in PREFIX] [--env K=V ...] [--loaded LIB]

Runs the xaas-discover pre-flight ABI check for one launch and prints one
JSON line.

BINARY  the program; its ABI family comes from its NEEDED entries.
--in    the command that enters the launch's container, binds included, e.g.
        "apptainer exec --bind /a:/b image.sif".  Omit for a host launch.
--env   a variable the launch sets (LD_PRELOAD, LD_LIBRARY_PATH); repeatable.
--loaded LIB  (optional) the library the experimenter knows will be loaded.

The verdict ("compatible") uses the library the dynamic loader resolves in
that environment (xaas_discover.mpi.resolve), so nobody has to tell the check
what will be loaded.  When --loaded is given, the verdict from that told
library is reported alongside ("compatible_told") for comparison.
"""
import argparse, dataclasses, json, re, shlex, subprocess, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from xaas_discover.mpi.detect import detect_mpi, check_abi_compatibility  # noqa: E402
from xaas_discover.mpi.resolve import resolve_loaded_mpi, family_of_soname  # noqa: E402


def binary_family(binary, prefix):
    out = subprocess.run(prefix + ["readelf", "-d", binary], capture_output=True, text=True).stdout
    for name in re.findall(r"\(NEEDED\).*?\[(.*?)\]", out):
        fam = family_of_soname(name)
        if fam:
            return fam
    return None


def verdict(bin_family, lib_family, host, lib_label):
    # Describe the library the launch loads, not the host's default MPI.
    v = check_abi_compatibility(bin_family or "unknown",
                                dataclasses.replace(host, abi_family=lib_family,
                                                    implementation=lib_label, version=None))
    return v["compatible"], v["recommendation"]


ap = argparse.ArgumentParser()
ap.add_argument("binary")
ap.add_argument("--in", dest="prefix", default="")
ap.add_argument("--env", action="append", default=[])
ap.add_argument("--loaded", default=None)
a = ap.parse_args()

prefix = shlex.split(a.prefix)
env = dict(kv.split("=", 1) for kv in a.env)
host = detect_mpi()
bin_fam = binary_family(a.binary, prefix)
res = resolve_loaded_mpi(a.binary, env=env, prefix=prefix)

if res["status"] == "ok":
    first = next((m for m in res["mpi_libraries"] if m["family"]), {})
    comp, rec = verdict(bin_fam, res["family"], host,
                        f"loaded {first.get('soname')} at {first.get('path')}")
    if len(res["families"]) > 1:                       # two MPI families in one process
        comp = False
        rec = (f"Two MPI ABI families would be loaded ({', '.join(res['families'])}); "
               f"the first in load order ({res['family']}) wins symbol binding. " + rec)
    if comp and res["missing"]:                        # the launch would fail to load
        comp = False
        rec = f"The loader cannot find: {', '.join(res['missing'])}."
else:
    comp, rec = None, f"loader trace failed: {res.get('error', res['status'])}"

out = {"binary": a.binary, "binary_family": bin_fam,
       "resolved_family": res.get("family"), "resolved": res.get("mpi_libraries"),
       "missing": res.get("missing"), "compatible": comp, "recommendation": rec,
       "launch_env": env, "prefix": a.prefix}
if a.loaded:
    soname = subprocess.run(["readelf", "-d", a.loaded], capture_output=True, text=True).stdout
    m = re.search(r"Library soname: \[(.*?)\]", soname)
    told = family_of_soname(m.group(1) if m else None)
    out.update({"loaded_told": a.loaded, "told_family": told,
                "compatible_told": verdict(bin_fam, told, host, a.loaded)[0]})
print(json.dumps(out))

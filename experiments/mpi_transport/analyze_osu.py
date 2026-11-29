#!/usr/bin/env python3
"""analyze_osu.py RESULT_DIR

Reads <config>/osu_{latency,bw}_repNN.log from run_mpi_two_node.sh (or the
same layout by hand) and prints, per configuration and message size, the
median over repetitions with a 95% bootstrap CI, plus ratios against the
fastest configuration.  Writes SUMMARY_TABLE.csv.  Standard library only.
"""
import csv, math, random, statistics as st, sys
from collections import defaultdict
from pathlib import Path

random.seed(3)
D = Path(sys.argv[1])
data = defaultdict(list)   # (test, config, size) -> values
for f in sorted(D.glob("*/osu_*_rep*.log")):
    cfg, test = f.parent.name, f.name.split("_")[1]
    for line in f.read_text().splitlines():
        p = line.split()
        if len(p) == 2 and p[0].isdigit():
            try:
                data[(test, cfg, int(p[0]))].append(float(p[1]))
            except ValueError:
                pass

def q(xs, p):
    xs = sorted(xs); k = (len(xs) - 1) * p; f, c = math.floor(k), math.ceil(k)
    return xs[f] if f == c else xs[f] + (xs[c] - xs[f]) * (k - f)

def ci(xs, n=4000):
    if len(xs) < 2:
        return xs[0], xs[0]
    m = [st.median(random.choices(xs, k=len(xs))) for _ in range(n)]
    return q(m, .025), q(m, .975)

rows = []
for (test, cfg, size), xs in sorted(data.items()):
    lo, hi = ci(xs)
    rows.append(dict(test=test, config=cfg, size=size, n=len(xs), median=st.median(xs),
                     ci_lo=lo, ci_hi=hi, min=min(xs), max=max(xs)))
with open(D / "SUMMARY_TABLE.csv", "w", newline="") as fh:
    w = csv.DictWriter(fh, fieldnames=list(rows[0].keys()) if rows else ["test"])
    w.writeheader(); w.writerows(rows)

key = {"latency": [1, 64, 1024, 65536, 1048576, 4194304],
       "bw": [1, 1024, 65536, 1048576, 2097152, 4194304]}
unit = {"latency": "us (lower is better)", "bw": "MB/s (higher is better)"}
med = {(r["test"], r["config"], r["size"]): r for r in rows}
cfgs = sorted({r["config"] for r in rows})
for test in ("latency", "bw"):
    print(f"\n== osu_{test}: median over repetitions [95% CI], {unit[test]}")
    print("size".rjust(9) + "".join(" " + c.rjust(31) for c in cfgs))
    for s in key[test]:
        line = str(s).rjust(9)
        for c in cfgs:
            r = med.get((test, c, s))
            line += " " + (f"{r['median']:.2f} [{r['ci_lo']:.2f},{r['ci_hi']:.2f}] n={r['n']}".rjust(31)
                     if r else "-".rjust(31))
        print(line)
    if ("ucx_ib" in cfgs) and ("default" in cfgs):
        print("   default / ucx_ib:" if test == "latency" else "   ucx_ib / default:",
              "  ".join(f"{s}:{(med[(test,'default',s)]['median']/med[(test,'ucx_ib',s)]['median'] if test=='latency' else med[(test,'ucx_ib',s)]['median']/med[(test,'default',s)]['median']):.1f}x"
                        for s in key[test] if (test,'default',s) in med and (test,'ucx_ib',s) in med))

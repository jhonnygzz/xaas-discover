#!/usr/bin/env python3
"""analyze_cpu_retarget.py RUNS.csv [RUNS2.csv ...]

Summarizes run_cpu_retarget.sh output.  Standard library only.
For each node and (threads, size) configuration, warm-up rounds removed:
  - median, interquartile range, mean, standard deviation per variant
  - ratio of medians to the generic build A, with a 95% bootstrap CI
  - Mann-Whitney U test against A (two-sided, normal approximation)
  - Cliff's delta effect size against A
  - gap closure (median(X) - median(A)) / (median(C) - median(A))
Writes SUMMARY_TABLE.csv beside the first input for plotting.
Medians and nonparametric statistics follow Hoefler and Belli (SC '15).
"""
import csv
import math
import random
import statistics as st
import sys
from collections import defaultdict
from pathlib import Path

random.seed(12345)
B = 10000


def q(xs, p):
    xs = sorted(xs)
    k = (len(xs) - 1) * p
    f, c = math.floor(k), math.ceil(k)
    return xs[f] if f == c else xs[f] + (xs[c] - xs[f]) * (k - f)


def boot_ratio(x, a):
    rs = []
    for _ in range(B):
        bx = [random.choice(x) for _ in x]
        ba = [random.choice(a) for _ in a]
        rs.append(st.median(bx) / st.median(ba))
    return q(rs, 0.025), q(rs, 0.975)


def mann_whitney(x, y):
    allv = sorted([(v, 0) for v in x] + [(v, 1) for v in y])
    ranks, i = {}, 0
    rk = [0.0] * len(allv)
    while i < len(allv):
        j = i
        while j + 1 < len(allv) and allv[j + 1][0] == allv[i][0]:
            j += 1
        for k in range(i, j + 1):
            rk[k] = (i + j) / 2 + 1
        i = j + 1
    r1 = sum(r for r, (_, g) in zip(rk, allv) if g == 0)
    n1, n2 = len(x), len(y)
    u = r1 - n1 * (n1 + 1) / 2
    mu = n1 * n2 / 2
    sd = math.sqrt(n1 * n2 * (n1 + n2 + 1) / 12)
    z = (u - mu) / sd if sd else 0.0
    p = math.erfc(abs(z) / math.sqrt(2))
    return u, p


def cliffs_delta(x, y):
    gt = sum(1 for a in x for b in y if a > b)
    lt = sum(1 for a in x for b in y if a < b)
    return (gt - lt) / (len(x) * len(y))


rows = []
for f in sys.argv[1:]:
    with open(f) as fh:
        rows += [r for r in csv.DictReader(fh) if r["warmup"] == "0" and r["fom_zps"]]
groups = defaultdict(lambda: defaultdict(list))
for r in rows:
    groups[(r["host"], r["threads"], r["size"])][r["variant"]].append(float(r["fom_zps"]))

out_rows = []
for (host, t, s), d in sorted(groups.items()):
    print(f"\n== {host}  threads={t}  size={s}  (figure of merit, higher is better)")
    print(f"{'var':4} {'n':>3} {'median':>9} {'IQR':>17} {'mean':>9} {'sd':>7} "
          f"{'x/A':>6} {'95% CI':>15} {'p(MWU)':>8} {'cliff':>6} {'gap':>6}")
    a = d.get("A", [])
    c = d.get("C", [])
    for v in ["A", "A2", "B1", "B2", "C"]:
        x = d.get(v)
        if not x:
            continue
        med = st.median(x)
        line = (f"{v:4} {len(x):3d} {med:9.1f} [{q(x,.25):7.1f},{q(x,.75):7.1f}] "
                f"{st.mean(x):9.1f} {st.stdev(x) if len(x)>1 else 0:7.1f}")
        rec = dict(host=host, threads=t, size=s, variant=v, n=len(x), median=med,
                   q1=q(x, .25), q3=q(x, .75), mean=st.mean(x),
                   sd=st.stdev(x) if len(x) > 1 else 0)
        if a and v != "A":
            lo, hi = boot_ratio(x, a)
            _, p = mann_whitney(x, a)
            cd = cliffs_delta(x, a)
            gap = ((med - st.median(a)) / (st.median(c) - st.median(a))
                   if c and st.median(c) != st.median(a) else float("nan"))
            line += f" {med/st.median(a):6.3f} [{lo:6.3f},{hi:6.3f}] {p:8.4f} {cd:6.2f} {gap:6.2f}"
            rec.update(ratio_to_A=med / st.median(a), ci_lo=lo, ci_hi=hi,
                       p_mwu=p, cliffs_delta=cd, gap_closure=gap)
        print(line)
        out_rows.append(rec)

if out_rows:
    dest = Path(sys.argv[1]).with_name("SUMMARY_TABLE.csv")
    keys = sorted({k for r in out_rows for k in r})
    with open(dest, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=keys)
        w.writeheader()
        w.writerows(out_rows)
    print(f"\nwrote {dest}")
print("\nRead 'gap' as the share of the generic-to-native gap that a variant "
      "recovers (1.0 = all of it).  It is undefined when C equals A.")

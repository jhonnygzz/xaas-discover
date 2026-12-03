#!/usr/bin/env python3
"""analyze_gpu_precision.py RESULT_DIR

Reads runs.csv, gemm.csv and outputs/*_b10.txt(.xz) from one GPU precision run and
prints the timing and accuracy summary; writes SUMMARY_TABLE.csv.
Timing: the first repetition of every launch is dropped (warm-up); the
statistic is the median kernel time with a 95% bootstrap CI.
Accuracy: every variant against the fp64 variant, which ran on the same
binary32 inputs.  Standard library only.
"""
import csv, lzma, math, random, statistics as st, sys
from collections import defaultdict
from pathlib import Path

random.seed(1)
D = Path(sys.argv[1])

def q(xs, p):
    xs = sorted(xs); k = (len(xs) - 1) * p; f, c = math.floor(k), math.ceil(k)
    return xs[f] if f == c else xs[f] + (xs[c] - xs[f]) * (k - f)

def boot_med(xs, n=5000):
    m = [st.median(random.choices(xs, k=len(xs))) for _ in range(n)]
    return q(m, .025), q(m, .975)

out = []
t = defaultdict(list)
with open(D / "runs.csv") as fh:
    for r in csv.DictReader(fh):
        if int(r["rep"]) > 1:
            t[(r["gpu"], int(r["boxes1d"]), r["variant"])].append(float(r["kernel_ms"]))
gpus = sorted({k[0] for k in t})
for g in gpus:
    for b in sorted({k[1] for k in t if k[0] == g}):
        med = {v: st.median(t[(g, b, v)]) for v in ["fp64", "fp32", "ds", "dsfull"] if (g, b, v) in t}
        print(f"\n== {g}  boxes1d={b}  kernel time (ms), median over rounds x reps 2..")
        R = med["fp64"] / med["fp32"]
        print(f"   kernel R = t64/t32 = {R:.2f}")
        for v, m in med.items():
            lo, hi = boot_med(t[(g, b, v)])
            k = m / med["fp32"]
            sp = med["fp64"] / m
            print(f"   {v:7} n={len(t[(g,b,v)]):3d}  {m:10.4f} [{lo:.4f}, {hi:.4f}]  k={k:6.2f}  vs fp64 {sp:6.2f}x")
            out.append(dict(gpu=g, boxes1d=b, variant=v, n=len(t[(g, b, v)]), median_ms=m,
                            ci_lo=lo, ci_hi=hi, k_vs_fp32=k, speedup_vs_fp64=sp, kernel_R=R))

if (D / "gemm.csv").exists():
    gm = defaultdict(list)
    with open(D / "gemm.csv") as fh:
        for r in csv.DictReader(fh):
            if r["tflops"]:
                gm[r["precision"]].append(float(r["tflops"]))
    if gm.get("fp32") and gm.get("fp64"):
        a, b = st.median(gm["fp32"]), st.median(gm["fp64"])
        print(f"\n== cuBLAS GEMM: fp32 {a:.3f} TFLOPS, fp64 {b:.3f} TFLOPS, measured ratio 1:{a/b:.1f}")

def load(v):
    for name in (f"{v}_b10.txt", f"{v}_b10.txt.xz"):
        p = D / "outputs" / name
        if p.exists():
            op = lzma.open if name.endswith(".xz") else open
            with op(p, "rt") as fh:
                return [float(x) for line in fh for x in line.split(",")]
    return None

ref = load("fp64")
if ref:
    big = max(abs(x) for x in ref)
    print("\n== accuracy against fp64 on identical inputs (boxes1d=10)")
    print("   variant  normwise     mean rel     median rel   max rel*     max abs")
    for v in ["fp32", "ds", "dsfull"]:
        y = load(v)
        if not y:
            continue
        num = sum((a - b) ** 2 for a, b in zip(y, ref))
        den = sum(b * b for b in ref)
        rel = [abs(a - b) / abs(b) for a, b in zip(y, ref) if abs(b) > 1e-6 * big]
        mx_abs = max(abs(a - b) for a, b in zip(y, ref))
        print(f"   {v:7} {math.sqrt(num/den):11.3e}  {st.mean(rel):11.3e}  {st.median(rel):11.3e}  "
              f"{max(rel):11.3e}  {mx_abs:11.3e}")
        out.append(dict(gpu=gpus[0] if gpus else "", boxes1d=10, variant=v,
                        normwise_err=math.sqrt(num / den), mean_rel=st.mean(rel),
                        median_rel=st.median(rel), max_rel=max(rel), max_abs=mx_abs))
    print("   *max rel over values with |ref| > 1e-6 * max|ref|; near-zero forces excluded")

if out:
    keys = sorted({k for r in out for k in r})
    with open(D / "SUMMARY_TABLE.csv", "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=keys); w.writeheader(); w.writerows(out)

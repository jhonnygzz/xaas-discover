#!/usr/bin/env python3
"""Compare fp32-vs-fp64 and DS-vs-fp64 lavaMD force output arrays, element-wise."""
import sys

def load(path):
    vals = []
    with open(path) as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            vals.extend(float(x) for x in line.split(","))
    return vals

def compare(name, ref, other):
    n = len(ref)
    assert n == len(other), f"{name}: length mismatch {n} vs {len(other)}"
    max_abs = 0.0
    sum_sq = 0.0
    max_rel = 0.0
    for r, o in zip(ref, other):
        abs_err = abs(o - r)
        if abs_err > max_abs:
            max_abs = abs_err
        sum_sq += abs_err * abs_err
        denom = abs(r) if abs(r) > 1e-12 else 1e-12
        rel_err = abs_err / denom
        if rel_err > max_rel:
            max_rel = rel_err
    rmse = (sum_sq / n) ** 0.5
    print(f"--- {name} vs fp64 (n={n} values) ---")
    print(f"  max abs error: {max_abs:.6e}")
    print(f"  RMSE:          {rmse:.6e}")
    print(f"  max rel error: {max_rel:.6e}")
    return max_abs, rmse, max_rel

if __name__ == "__main__":
    ref = load("fp64_output.txt")
    fp32 = load("fp32_output.txt")
    ds = load("ds_output.txt")
    compare("fp32", ref, fp32)
    compare("DS", ref, ds)

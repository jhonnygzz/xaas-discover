# xaas-discover

Deploy-time specialization discovery for XaaS IR containers.

## What it does

XaaS IR containers solve portability but leave two performance gaps frozen at build time:

1. **ISA selection** — bitcode is emitted with generic `x86-64` (SSE2-only) attributes, leaving AVX-512 or AVX2 performance on the table
2. **Precision selection** — workloads compiled for fp64 run 30–64× slower on consumer/workstation GPUs that throttle fp64

`xaas-discover` runs at deploy time, probes the hardware, and fills both gaps.

## Empirical results (Chameleon Cloud, 2026)

These match the thesis.  Earlier single-run figures in this file (+82% on
Skylake, 47x on the RTX 6000) were superseded by repeated measurements.

| Experiment | Result | Data |
|---|---|---|
| CPU detection, 5 systems | 4 of 5 correct; the A100 node's EPYC 7763 fell back to the flag table and got `znver1` (flag-name bug, fixed on branch `thesis-fixes`) | `results/*probe*.json` |
| LULESH, Xeon Gold 6126, 25 runs each | generic IR 417.4 (median 460.4), retargeted IR 456.1, native Clang 459.1 zones/s; retargeted = native (p = 0.55); no demonstrated gain over generic | `results/skylake_statrig/` |
| cuBLAS GEMM, Quadro RTX 6000 | 16.41 TFLOPS fp32, 0.55 TFLOPS fp64 (1:30; datasheet 1:32) | (log to be committed) |
| lava-md, RTX 6000 (1:32), 5 runs | fp32 40.9x and double-single 11.3x faster than fp64 | `results/rtx6000_rerun/` |
| lava-md, V100 (1:2), 5 runs | fp32 2.32x faster; double-single 0.63x (slower than fp64) | `results/v100_matched_rerun/` |

The double-single lava-md kernel (`benchmarks/lavaMD_ds_kernel.cu`) is a
reconstruction of the documented algorithm; the original source was not
preserved.

## Inter-node MPI baseline (Chameleon MI100 pair, October 2026)

Two 100 Gb/s InfiniBand ConnectX-6 nodes on the same fabric (SM LID 1),
using OSU Micro-Benchmarks 7.4 with OpenMPI 4.1.6 and UCX explicitly
selected (`--mca pml ucx`, `UCX_NET_DEVICES=mlx5_0:1`):

| Experiment | Result |
|---|---|
| OSU latency, 1-byte messages | **1.57 us** average |
| OSU bandwidth, 2 MiB messages | **11,236.16 MB/s** |

The OpenMPI default PML selected `ob1` in this environment, so the
unforced run used TCP despite UCX environment variables being set. Those
fallback measurements are retained separately and are not the InfiniBand
baseline. Full commands, diagnostics, and output are in
[`results/mpi_e2e_demo_multinode/`](./results/mpi_e2e_demo_multinode/).

## Package structure

```
xaas-discover/
├── xaas_discover/
│   ├── __init__.py
│   ├── __main__.py          # python -m xaas_discover
│   ├── probe.py             # unified system report
│   ├── cpu/
│   │   ├── detect.py        # ISA detection via llvmlite + flag table
│   │   └── retarget.py      # LLVM bitcode attribute rewriting
│   └── gpu/
│       ├── detect.py        # nvidia-smi / rocm-smi probe
│       └── profiles.py      # fp64/fp32 capability lookup table
├── benchmarks/
│   └── benchmark_precision.cu   # fp32 vs fp64 cuBLAS GEMM benchmark
└── tests/
    ├── test_cpu_retarget.py
    └── test_mpi.py           # MPI ABI detection + ABI-substitution regression
```

## Quick start

```bash
# Run the full system probe
python -m xaas_discover --pretty

# CI gate: exit 1 if GPU has weak fp64 support
python -m xaas_discover --check-gpu

# CPU retargeting (requires llvmlite)
python3 -c "
from xaas_discover.cpu import detect_cpu, retarget_bitcode_file
cpu = detect_cpu()
print(cpu)
retarget_bitcode_file('path/to/module.bc', cpu)
"

# GPU capability lookup
python3 -c "
from xaas_discover.gpu import get_recommendation
print(get_recommendation('NVIDIA', '7.5'))
"
```

## Building the fp32/fp64 benchmark

```bash
cd benchmarks/
nvcc -O3 -o bench_fp64 benchmark_precision.cu -lcublas -DUSE_DOUBLE
nvcc -O3 -o bench_fp32 benchmark_precision.cu -lcublas
./bench_fp64
./bench_fp32
```

## Hardware support

| NVIDIA compute cap | Architecture | fp64/fp32 ratio |
|---|---|---|
| 7.0 | Volta (V100) | 1:2 |
| 7.5 | Turing (RTX 6000, RTX 2080 Ti) | 1:32 |
| 8.0 | Ampere datacenter (A100) | 1:2 |
| 8.6 | Ampere consumer (RTX 3090) | 1:64 |
| 8.9 | Ada Lovelace (RTX 6000 Ada) | 1:64 |
| 9.0 | Hopper (H100) | 1:2 |

| AMD arch key | Hardware | fp64/fp32 ratio |
|---|---|---|
| cdna1 | MI100 | 1:2 |
| cdna2 | MI210/MI250/MI250X | 1:1 |
| rdna3 | RX 7900 series | 1:64 |

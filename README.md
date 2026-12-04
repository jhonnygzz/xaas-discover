# xaas-discover

Deploy-time specialization discovery for XaaS IR containers.

An XaaS IR container carries an application as LLVM IR so that one image can
run on many systems.  Some decisions still have to be made for the machine the
container lands on, and the image cannot make them at build time.
`xaas-discover` probes the host when the container is deployed and reports
three of them:

1. **Instruction set.**  It detects the host CPU's LLVM target and features and
   can rewrite the `target-cpu` / `target-features` attributes of the IR, so
   that the code can be optimized for the host instead of generic `x86-64`.
2. **Floating-point precision.**  It identifies each GPU's fp64:fp32
   throughput ratio and recommends whether double precision, single precision,
   or double-single arithmetic fits that GPU.
3. **MPI compatibility.**  It identifies the host MPI implementation and ABI
   family, checks it against the MPI the container was built with, and can
   resolve which MPI library a binary will actually load.

Every probe is read-only, needs no root access, and returns a status-tagged
answer instead of failing when a tool is missing.

This repository accompanies the MS thesis *Deterministic Discovery of
Deploy-Time Specializations for HPC Containers* (Jhonny Gonzalez, The University of Texas at El
Paso, 2026).  The thesis describes the design and the experiments; the
scripts and raw data for every result in it are here.

## Requirements

- Python 3.10 or later.  The library uses only the standard library.
- `llvmlite` (optional) for CPU detection through LLVM and for bitcode
  retargeting.  Without it, CPU detection uses the built-in flag table.
- The probes read `/proc/cpuinfo` and `/sys`, and call `nvidia-smi`,
  `rocm-smi`, `rocminfo`, `mpirun`, `mpicc`, `ldconfig` and `fi_info` when
  they are present; none of them is required.

## Usage

```bash
python3 -m xaas_discover --pretty        # full report as JSON
python3 -m xaas_discover --check-gpu     # exit 1 if a GPU is weak in fp64
```

From Python:

```python
from xaas_discover.cpu import detect_cpu, retarget_bitcode_file
from xaas_discover.gpu import probe_gpu, get_recommendation
from xaas_discover.mpi import detect_mpi, check_abi_compatibility
from xaas_discover.mpi.resolve import resolve_loaded_mpi

cpu = detect_cpu()                               # target CPU, features, provenance
retarget_bitcode_file("module.bc", cpu, "module.host.bc")

print(get_recommendation("NVIDIA", "7.5"))       # Turing: fp64 is 1:32

host = detect_mpi()
print(check_abi_compatibility("mpich-abi", host))       # before launch
print(resolve_loaded_mpi("./app"))                      # what ./app will load
```

## Layout

```
xaas_discover/
  probe.py            assembles the report from the three probes
  cpu/detect.py       CPU target and features (llvmlite, or the flag table)
  cpu/retarget.py     rewrites target attributes in LLVM IR and bitcode
  gpu/detect.py       NVIDIA and AMD GPU detection, with fallbacks for old drivers
  gpu/profiles.py     fp64:fp32 ratios by architecture, and recommendations
  mpi/detect.py       MPI implementation, ABI family, launcher, fabric
  mpi/resolve.py      the MPI library a binary resolves to through the loader
tests/                unit and regression tests (fixtures: real /proc/cpuinfo files)
experiments/          the thesis experiments, one directory each, with a README
tools/                environment capture and build helpers used by the experiments
benchmarks/           Rodinia lava-md in four precision variants; cuBLAS GEMM benchmark
results/              raw data and summaries of every run
```

## Tests

```bash
python3 tests/test_cpu_retarget.py
python3 tests/test_gpu.py
python3 tests/test_mpi.py    # three end-to-end cases need Open MPI and MPICH side by side
```

## Hardware coverage

GPU precision profiles cover NVIDIA compute capabilities 3.7 to 9.0 and the
AMD CDNA1, CDNA2 and RDNA3 architectures, for example:

| GPU | fp64:fp32 | Recommendation |
|---|---|---|
| Tesla K80, V100, A100, H100 | 1:3 to 1:2 | fp64 is well supported |
| Tesla M40, Quadro RTX 6000, RTX 30/40 series | 1:32 to 1:64 | avoid fp64 in compute-bound kernels |
| AMD MI100 (CDNA1) | 1:2 | fp64 is well supported |
| AMD MI210/MI250 (CDNA2) | 1:1 | fp64 is well supported |
| AMD RX 7900 (RDNA3) | 1:64 | avoid fp64 in compute-bound kernels |

The full table is in `xaas_discover/gpu/profiles.py`.

## Reproducing the thesis results

See [`experiments/README.md`](experiments/README.md).  Each experiment writes
its data to `results/<experiment>/<host>_<UTC time>/` together with a record
of the node it ran on.  Results from the first version of the experiments
(July to October 2026) are kept in [`results/early/`](results/early/).

## Third-party code

- `benchmarks/rodinia_lavamd/` is derived from Rodinia 3.1 lavaMD (University
  of Virginia); its license is in `benchmarks/rodinia_lavamd/LICENSE.rodinia`.
- The full double-single lava-md variant uses double-single-libm by
  Dr. C. Lauter (UTEP).  That library is not included; it is read from a local
  checkout at build time (`tools/make_libmds_cuda.sh`).
- The comparison with XaaS downloads the XaaS authors' `system_discovery.py`
  (BSD-3-Clause) at a pinned commit at run time; it is not included.

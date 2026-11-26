# Rodinia lava-md, four precision variants

Derived from Rodinia 3.1 `cuda/lavaMD` (University of Virginia; BSD-style
license in `LICENSE.rodinia`, which must stay with this code), as packaged at
https://github.com/yuhc/gpu-rodinia.  Changes for the thesis:

| Change | Why |
|---|---|
| `fp` set by `-DFP64`, `-DFP32`, `-DDS_ARITHMETIC`, `-DDS_FULL` | One source, four builds |
| Inputs generated as `(fp)(float)((rand()%10+1)/10.0)` with a fixed seed (`-seed`, default 42) | Every variant, fp64 included, sees the same binary32 inputs; before, fp64 saw 0.1 in double and the others 0.1 in float, and that difference (up to 4e-8) dominated the measured error |
| `-reps R`: run the kernel R times, each timed with CUDA events (`KERNEL_MS` lines) | Stable timing; rep 1 is treated as warm-up |
| `-out FILE`: forces written with `%.17g`, as hi + lo in double | The original `%f` kept 6 decimals; `DS_FULL` needs its low words |
| `DS_ARITHMETIC` kernel = `benchmarks/lavaMD_ds_kernel.cu` (the thesis's partial double-single kernel) | Continuity with the RTX 6000 and V100 numbers |
| `DS_FULL` kernel: every operation after the inputs in double-single, `exp` via `expds` from double-single-libm | Removes the single-precision `exp` and the collapse of r^2 to one float |
| Extra output array for low words (`d_fvlo_gpu`) | Used by `DS_FULL` only; zero otherwise |

double-single-libm (C. Lauter, UTEP, all rights reserved) is not stored
here.  `make LIBMDS_DIR=<your checkout> dsfull` generates
`build/libmds_cuda.cuh` with `tools/make_libmds_cuda.sh`.

Build: `make ARCH=sm_52` (fp64, fp32, ds) or `make ARCH=sm_52 LIBMDS_DIR=... all4`.
Run: `build/lavaMD_<variant> -boxes1d 10 -reps 5 -seed 42 [-out forces.txt]`.

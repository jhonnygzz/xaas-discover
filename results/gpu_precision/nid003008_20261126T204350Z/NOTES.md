# Perlmutter A100 GPU precision run: notes

## Status

Job `62051430` completed on 2026-11-26 with Slurm state `COMPLETED`, exit `0:0`, and elapsed time 2 minutes 7 seconds. The preregistered prediction was that both partial double-single (`ds`) and full double-single (`dsfull`) would be slower than FP64 on the A100. The prediction was recorded before the job was released. The measured kernel medians support the prediction at both tested sizes.

## Results

Median lava-md kernel time in milliseconds; the first of five repetitions per launch is excluded, leaving 40 measurements per variant and size across 10 rounds:

| boxes1d | FP64 | FP32 | DS | DSFull |
|---:|---:|---:|---:|---:|
| 10 | 2.4276 | 0.8251 | 3.4684 | 10.1669 |
| 20 | 18.1586 | 6.2451 | 26.5145 | 77.0716 |

DS was approximately 1.43–1.46 times slower than FP64; DSFull was approximately 4.19–4.24 times slower. This is one job on one GPU, not a between-job variability study.

For `boxes1d=10`, normwise error relative to the FP64 output on identical inputs was `7.970e-7` for FP32, `2.827e-8` for DS, and `3.135e-14` for DSFull. FP64 is the comparison baseline, not an exact reference. Median cuBLAS GEMM throughput was 19.040 TFLOPS for FP32 and 19.281 TFLOPS for FP64; this separate GEMM result should not be substituted for the lava-md kernel ratio.

The SASS counts show two FP64 instructions in each DS binary (DS: one DADD and one DMUL; DSFull: two DMUL). Do not describe the binaries as completely free of FP64 instructions.

## Validation and files

- [summary.txt](./summary.txt): timings, confidence intervals, GEMM and accuracy summary.
- [runs.csv](./runs.csv): 400 positive finite timing records; all 4 variants × 2 sizes × 10 rounds × 5 repetitions were present.
- [gemm.csv](./gemm.csv): 10 positive finite results for each of FP32 and FP64.
- [SUMMARY_TABLE.csv](./SUMMARY_TABLE.csv): exported summary.
- [sass_counts.csv](./sass_counts.csv) and `sass_*.txt`: instruction counts and disassembly.
- [outputs/](./outputs/): compressed accuracy outputs; all four files passed `xz -t`.
- [build_commands.log](./build_commands.log) and [env/](./env/): build and environment provenance.
- [Slurm log](../slurm-62051430.out) and [probe report](../perlmutter_probe_62051430.json).

Hardware and software: one NVIDIA A100-SXM4-40GB, compute capability 8.0, driver 580.196.07, CUDA 13.2, and Python 3.12.12. The job used `ARCH=sm_80`, `BOXES="10 20"`, `ROUNDS=10`, and `REPS=5`.

## Reproduction and provenance

The run used commit `d1114b047aecf2f3b317364f0eadf7fd3db0457d` plus four changes that were committed together with these results (commit `45c8d30`):

- `benchmarks/rodinia_lavamd/util/timer/timer.c`: include `<sys/time.h>` for `gettimeofday`.
- `benchmarks/rodinia_lavamd/Makefile`: link the C++ runtime.
- `experiments/gpu_precision/perlmutter_a100.sbatch`: load Python 3.12 and add the HPC SDK math-library path for cuBLAS linking.
- `experiments/gpu_precision/README.md`: document the module and link setup.

The double-single-libm library (C. Lauter) was installed at `~/double-single-libm-main`; it is not included in this repository. From the repository root, submit with:

```bash
sbatch -A <NERSC project> experiments/gpu_precision/perlmutter_a100.sbatch
```

Previous attempts `62050879` and `62051261` failed during building and yielded no timing results. The first lacked the timer header; the second could not locate cuBLAS during linking.

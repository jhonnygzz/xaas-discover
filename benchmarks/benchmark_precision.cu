/*
 * benchmark_precision.cu
 * ----------------------
 * Measures peak matrix-multiply throughput in fp32 and fp64 using cuBLAS
 * GEMM on the local GPU.  Compile and run twice:
 *
 *   nvcc -O3 -o bench_fp64 benchmark_precision.cu -lcublas -DUSE_DOUBLE
 *   nvcc -O3 -o bench_fp32 benchmark_precision.cu -lcublas
 *
 *   ./bench_fp64
 *   ./bench_fp32
 *
 * The reported TFLOPS ratio (fp64 / fp32) should closely match the
 * theoretical ratio for your GPU's compute capability:
 *
 *   Turing  SM 7.5  (Quadro RTX 6000):   1 / 32   ≈ 0.031
 *   Ampere  SM 8.0  (A100):              1 /  2   ≈ 0.500
 *   Ada     SM 8.9  (RTX 6000 Ada):      1 / 64   ≈ 0.016
 *
 * Results are written to stdout and can be redirected for logging:
 *   ./bench_fp64 | tee result_fp64.txt
 *
 * Chameleon node characterised (June 2026):
 *   GPU:   Quadro RTX 6000  (SM 7.5, 24 576 MiB)
 *   CUDA:  12.6  /  Driver 560.35.05
 */

#include <cuda_runtime.h>
#include <cublas_v2.h>
#include <stdio.h>
#include <stdlib.h>

/* Matrix dimension.  4096×4096 keeps the GPU saturated without exceeding
 * the 24 GB frame buffer.  Each fp64 matrix is 4096×4096×8 = 128 MiB;
 * three matrices fit comfortably.                                          */
#define N 4096

/* Number of timed GEMM calls.  10 iterations amortises kernel-launch
 * overhead and gives a stable average.                                     */
#define ITERATIONS 10

/* -------------------------------------------------------------------------
 * Precision selection
 * ---------------------------------------------------------------------- */
#ifdef USE_DOUBLE
    typedef double scalar_t;
    #define PRECISION_LABEL  "FP64 (double)"
    #define CUBLAS_GEMM      cublasDgemm
#else
    typedef float  scalar_t;
    #define PRECISION_LABEL  "FP32 (float)"
    #define CUBLAS_GEMM      cublasSgemm
#endif

/* -------------------------------------------------------------------------
 * CUDA error-checking helpers
 * ---------------------------------------------------------------------- */
#define CUDA_CHECK(call)                                                    \
    do {                                                                    \
        cudaError_t _e = (call);                                            \
        if (_e != cudaSuccess) {                                            \
            fprintf(stderr, "CUDA error at %s:%d — %s\n",                  \
                    __FILE__, __LINE__, cudaGetErrorString(_e));            \
            exit(EXIT_FAILURE);                                             \
        }                                                                   \
    } while (0)

#define CUBLAS_CHECK(call)                                                  \
    do {                                                                    \
        cublasStatus_t _s = (call);                                         \
        if (_s != CUBLAS_STATUS_SUCCESS) {                                  \
            fprintf(stderr, "cuBLAS error at %s:%d — status %d\n",         \
                    __FILE__, __LINE__, (int)_s);                           \
            exit(EXIT_FAILURE);                                             \
        }                                                                   \
    } while (0)

/* -------------------------------------------------------------------------
 * main
 * ---------------------------------------------------------------------- */
int main(void)
{
    /* Print device info ------------------------------------------------- */
    cudaDeviceProp prop;
    CUDA_CHECK(cudaGetDeviceProperties(&prop, 0));
    printf("Device:        %s\n", prop.name);
    printf("Compute cap:   %d.%d\n", prop.major, prop.minor);
    printf("VRAM:          %.0f MiB\n",
           (double)prop.totalGlobalMem / (1024.0 * 1024.0));
    printf("Precision:     %s\n", PRECISION_LABEL);
    printf("Matrix size:   %d × %d\n", N, N);
    printf("Iterations:    %d\n\n", ITERATIONS);

    /* Allocate device memory ------------------------------------------- */
    scalar_t *d_A, *d_B, *d_C;
    size_t bytes = (size_t)N * N * sizeof(scalar_t);
    CUDA_CHECK(cudaMalloc((void **)&d_A, bytes));
    CUDA_CHECK(cudaMalloc((void **)&d_B, bytes));
    CUDA_CHECK(cudaMalloc((void **)&d_C, bytes));

    /* Initialise to zero so the result is deterministic (not required for
     * a throughput benchmark, but avoids NaN-propagation warnings).       */
    CUDA_CHECK(cudaMemset(d_A, 0, bytes));
    CUDA_CHECK(cudaMemset(d_B, 0, bytes));
    CUDA_CHECK(cudaMemset(d_C, 0, bytes));

    /* cuBLAS handle ------------------------------------------------------ */
    cublasHandle_t handle;
    CUBLAS_CHECK(cublasCreate(&handle));

    scalar_t alpha = 1.0, beta = 0.0;

    /* Warm-up pass (not timed) ----------------------------------------- */
    CUBLAS_CHECK(CUBLAS_GEMM(handle,
                             CUBLAS_OP_N, CUBLAS_OP_N,
                             N, N, N,
                             &alpha, d_A, N,
                                     d_B, N,
                             &beta,  d_C, N));
    CUDA_CHECK(cudaDeviceSynchronize());

    /* Timed passes ------------------------------------------------------- */
    cudaEvent_t ev_start, ev_stop;
    CUDA_CHECK(cudaEventCreate(&ev_start));
    CUDA_CHECK(cudaEventCreate(&ev_stop));

    CUDA_CHECK(cudaEventRecord(ev_start));
    for (int i = 0; i < ITERATIONS; ++i) {
        CUBLAS_CHECK(CUBLAS_GEMM(handle,
                                 CUBLAS_OP_N, CUBLAS_OP_N,
                                 N, N, N,
                                 &alpha, d_A, N,
                                         d_B, N,
                                 &beta,  d_C, N));
    }
    CUDA_CHECK(cudaEventRecord(ev_stop));
    CUDA_CHECK(cudaDeviceSynchronize());

    float elapsed_ms = 0.0f;
    CUDA_CHECK(cudaEventElapsedTime(&elapsed_ms, ev_start, ev_stop));

    /* FLOP count: each N×N×N GEMM performs 2·N³ floating-point ops.     */
    double total_flops = 2.0 * (double)N * (double)N * (double)N * ITERATIONS;
    double elapsed_s   = (double)elapsed_ms / 1000.0;
    double tflops      = total_flops / elapsed_s / 1.0e12;

    printf("Total time:    %.3f ms  (%.6f s)\n", elapsed_ms, elapsed_s);
    printf("TFLOPS:        %.4f\n", tflops);
    printf("GFLOPS:        %.2f\n", tflops * 1000.0);

    /* Cleanup ----------------------------------------------------------- */
    CUDA_CHECK(cudaEventDestroy(ev_start));
    CUDA_CHECK(cudaEventDestroy(ev_stop));
    CUBLAS_CHECK(cublasDestroy(handle));
    CUDA_CHECK(cudaFree(d_A));
    CUDA_CHECK(cudaFree(d_B));
    CUDA_CHECK(cudaFree(d_C));

    return EXIT_SUCCESS;
}

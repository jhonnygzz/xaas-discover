# Rodinia lava-md, four precision variants (see README.md).
#
#   make ARCH=sm_52                       # fp64, fp32, ds  (no libm needed)
#   make ARCH=sm_52 LIBMDS_DIR=~/double-single-libm-main dsfull
#   make ARCH=sm_52 LIBMDS_DIR=... all4   # all four
#
# ARCH: sm_37 (K80, needs CUDA 11.x), sm_52 (M40), sm_70 (V100),
#       sm_75 (RTX 6000, T4), sm_80 (A100), sm_89 (L4).
# No --use_fast_math anywhere; it would let the compiler remove the
# double-single error terms.

NVCC   ?= nvcc
CC     ?= gcc
ARCH   ?= sm_52
CUFLAGS = -O3 -arch=$(ARCH)
CFLAGS  = -O3
LIBS    = -lm -lcudart -lgomp -lstdc++
CUDA_LIB ?= $(dir $(shell which $(NVCC)))../lib64
B = build

.PHONY: all all4 fp64 fp32 ds dsfull clean
all: fp64 fp32 ds
all4: all dsfull
fp64:   $(B)/lavaMD_fp64
fp32:   $(B)/lavaMD_fp32
ds:     $(B)/lavaMD_ds
dsfull: $(B)/lavaMD_dsfull

DEF_fp64   = -DFP64 -DVARIANT_NAME='"fp64"'
DEF_fp32   = -DFP32 -DVARIANT_NAME='"fp32"'
DEF_ds     = -DDS_ARITHMETIC -DVARIANT_NAME='"ds"'
DEF_dsfull = -DDS_FULL -DVARIANT_NAME='"dsfull"'

COMMON_OBJ = $(B)/num.o $(B)/timer.o $(B)/device.o

$(B):
	mkdir -p $(B)

$(B)/num.o: util/num/num.c | $(B)
	$(CC) $(CFLAGS) -c $< -o $@
$(B)/timer.o: util/timer/timer.c | $(B)
	$(CC) $(CFLAGS) -c $< -o $@
$(B)/device.o: util/device/device.cu | $(B)
	$(NVCC) $(CUFLAGS) -c $< -o $@

$(B)/libmds_cuda.cuh: | $(B)
	@test -n "$(LIBMDS_DIR)" || (echo "set LIBMDS_DIR to your double-single-libm checkout" && false)
	../../tools/make_libmds_cuda.sh $(LIBMDS_DIR) $@

$(B)/lavaMD_%: main.c main.h kernel/kernel_gpu_cuda.cu kernel/kernel_gpu_cuda_wrapper.cu $(COMMON_OBJ)
	$(CC) $(CFLAGS) $(DEF_$*) -c main.c -o $(B)/main_$*.o
	$(NVCC) $(CUFLAGS) $(DEF_$*) -I$(B) -c kernel/kernel_gpu_cuda_wrapper.cu -o $(B)/wrapper_$*.o
	$(CC) $(B)/main_$*.o $(B)/wrapper_$*.o $(COMMON_OBJ) -L$(CUDA_LIB) $(LIBS) -o $@

$(B)/lavaMD_dsfull: $(B)/libmds_cuda.cuh

clean:
	rm -rf $(B)

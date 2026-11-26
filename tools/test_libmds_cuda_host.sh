#!/usr/bin/env bash
# test_libmds_cuda_host.sh LIBMDS_DIR
# Checks that the generated CUDA header, compiled as host C++, gives
# bit-identical results to the original double-single-libm on 10 million
# random exp and log inputs.  Needs gcc and g++ only (no GPU).
set -euo pipefail
SRC="${1:?usage: test_libmds_cuda_host.sh LIBMDS_DIR}"
T="$(mktemp -d)"; HERE="$(cd "$(dirname "$0")" && pwd)"
"$HERE/make_libmds_cuda.sh" "$SRC" "$T/libmds_cuda.cuh" >/dev/null
cp "$SRC"/*.c "$SRC"/*.h "$T/"
sed -i 's/^void expds(/void expds_orig(/' "$T/exp.c"
sed -i 's/^void logds(/void logds_orig(/' "$T/log.c"
( cd "$T" && gcc -O2 -c exp.c log.c )
cat > "$T/t.cpp" <<'CPP'
#define HOST_TEST
#include "libmds_cuda.cuh"
#include <cstdio>
#include <cstdlib>
extern "C" { void expds_orig(float*,float*,float,float); void logds_orig(float*,float*,float,float); }
int main(){ srand(7); long bad=0, n=5000000;
 for(long i=0;i<n;i++){ double x=-87+175.0*rand()/RAND_MAX; float xh=x, xl=(float)(x-(double)xh);
  float a,b,c,d; expds(&a,&b,xh,xl); expds_orig(&c,&d,xh,xl); if(memcmp(&a,&c,4)||memcmp(&b,&d,4)) bad++;
  double y=1e-6+1e6*rand()/RAND_MAX; float yh=y, yl=(float)(y-(double)yh);
  logds(&a,&b,yh,yl); logds_orig(&c,&d,yh,yl); if(memcmp(&a,&c,4)||memcmp(&b,&d,4)) bad++; }
 printf("bitwise mismatches vs original: %ld of %ld\n", bad, 2*n); return bad!=0; }
CPP
g++ -O2 -Wno-attributes -I"$T" "$T/t.cpp" "$T/exp.o" "$T/log.o" -o "$T/t"
"$T/t"

#!/usr/bin/env bash
# collect_env.sh OUTDIR
# Records the hardware and software state of the node an experiment ran on.
# Run it once at the start of every experiment, on every node used, and
# commit the result with the data.  Every command is optional: a missing
# tool writes "not available" and the script carries on.
set -u
OUT="${1:?usage: collect_env.sh OUTDIR}"
mkdir -p "$OUT/env"
E="$OUT/env"
REPO="$(cd "$(dirname "$0")/.." && pwd)"

run() {  # run NAME CMD...   -> $E/NAME.txt
  local name="$1"; shift
  { echo "\$ $*"; "$@" 2>&1 || echo "[exit $?]"; } > "$E/$name.txt" 2>&1 \
    || echo "not available" > "$E/$name.txt"
}

date -u +%Y-%m-%dT%H:%M:%SZ          > "$E/timestamp_utc.txt"
hostname                              > "$E/hostname.txt"
run uname          uname -a
run os_release     cat /etc/os-release
run lscpu          lscpu
run cpuinfo_flags  bash -c "grep -m1 '^flags' /proc/cpuinfo"
run cpuinfo_model  bash -c "grep -m1 'model name' /proc/cpuinfo"
run numa           bash -c "numactl --hardware || lscpu | grep -i numa"
run governor       bash -c "cat /sys/devices/system/cpu/cpu0/cpufreq/scaling_governor; cat /sys/devices/system/cpu/intel_pstate/no_turbo 2>/dev/null; cat /sys/devices/system/cpu/cpufreq/boost 2>/dev/null"
run meminfo        bash -c "head -3 /proc/meminfo"
run python         bash -c "python3 --version; python3 -c 'import llvmlite, llvmlite.binding as l; print(\"llvmlite\", llvmlite.__version__, \"LLVM\", l.llvm_version_info)'"
run compilers      bash -c "clang --version; opt --version | head -3; llc --version | head -3; gcc --version | head -1; nvcc --version; hipcc --version"
run gpu_nvidia     nvidia-smi --query-gpu=index,name,compute_cap,driver_version,memory.total,power.limit,clocks.max.sm --format=csv
run gpu_nvidia_q   nvidia-smi -q
run gpu_amd        bash -c "rocm-smi --showproductname --showdriverversion; rocminfo | grep -E 'Name:|gfx' | head -20"
run mpi_versions   bash -c "mpirun --version; mpichversion; ompi_info --version"
run ompi_ucx       bash -c "ompi_info | grep -i -E 'ucx|pml|btl'"
run ompi_params    bash -c "cat /etc/openmpi/openmpi-mca-params.conf; env | grep OMPI_MCA"
run ucx            bash -c "ucx_info -v; ucx_info -d | grep -E 'Transport|Device' | sort -u"
run fabric         bash -c "ibstat; ibv_devinfo; fi_info --list"
run netlinks       bash -c "for i in \$(ls /sys/class/net | grep -v lo); do echo \$i \$(cat /sys/class/net/\$i/speed 2>/dev/null) Mb/s; done"
run xaas_commit    git -C "$REPO" rev-parse HEAD
run xaas_dirty     git -C "$REPO" status --short
( cd "$REPO" && python3 -m xaas_discover --pretty ) > "$E/xaas_probe.json" 2> "$E/xaas_probe.stderr"
echo "environment recorded in $E"

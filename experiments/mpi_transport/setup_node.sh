#!/usr/bin/env bash
# setup_node.sh — run on EACH of the two nodes, from the repo root:
#   ./experiments/mpi_transport/setup_node.sh
# Installs Open MPI, MPICH, InfiniBand tools and Apptainer, and builds the
# OSU Micro-Benchmarks 7.4 against Open MPI into ~/osu (same path on both
# nodes, which mpirun needs).
set -euo pipefail
sudo apt-get update
sudo apt-get install -y openmpi-bin libopenmpi-dev mpich libmpich-dev \
  infiniband-diags ibverbs-utils rdma-core ethtool python3 wget build-essential
if ! command -v apptainer >/dev/null; then
  sudo add-apt-repository -y ppa:apptainer/ppa && sudo apt-get update && sudo apt-get install -y apptainer
fi
OSU=osu-micro-benchmarks-7.4
if [ ! -x "$HOME/osu/libexec/osu-micro-benchmarks/mpi/pt2pt/standard/osu_latency" ]; then
  cd /tmp
  [ -f $OSU.tar.gz ] || wget -q https://mvapich.cse.ohio-state.edu/download/mvapich/$OSU.tar.gz
  rm -rf $OSU && tar xzf $OSU.tar.gz && cd $OSU
  ./configure CC=mpicc.openmpi CXX=mpicxx.openmpi --prefix="$HOME/osu" > /tmp/osu_configure.log
  make -j"$(nproc)" > /tmp/osu_make.log && make install > /tmp/osu_install.log
fi
find "$HOME/osu" -name osu_latency -o -name osu_bw | sort
ibv_devices
echo "setup done on $(hostname -s)"

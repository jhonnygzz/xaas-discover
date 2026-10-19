# Multi-Node MPI and InfiniBand Results

Completed on 2026-10-18 with two Chameleon MI100 nodes:

| Node | Private IP | Interface | IB device | SM LID |
|---|---|---|---|---|
| `container-cpu-mi100-01` | `10.52.2.137` | `enp65s0f0` | `mlx5_0` (100 Gb/s) | 1 |
| `container-cpu-mi100-02` | `10.52.3.31` | `enp65s0f0` | `mlx5_0` (100 Gb/s) | 1 |

Both nodes run Ubuntu 24.04, OpenMPI 4.1.6, and MPICH 4.2.0. The OSU
Micro-Benchmarks 7.4 tests were built with OpenMPI.

## Network setup

The OpenStack security groups allowed TCP ports 1024-65535 from
`10.52.0.0/22`, but arbitrary inter-node TCP still failed with
`[Errno 113] No route to host`. Both nodes had `firewalld` active in the
`public` zone, allowing SSH but rejecting other inbound TCP. The legacy
iptables chains were empty; firewalld was enforcing rules through nftables.

Persistent firewalld rich rules were added on each node, allowing TCP
ports 1024-65535 only from the other node's private IP (`/32`). Raw socket
probes then succeeded in both directions. The rules are recorded in
`node01_firewalld.txt` and `node02_diagnostics.txt`.

## MPI ABI demonstration

- The matched OpenMPI allreduce passed across nodes: both ranks reported
  `allreduce sum = 1`.
- With `--mca pml ucx` forced and `UCX_NET_DEVICES=mlx5_0:1`, OpenMPI
  selected its UCX PML on both nodes and the matched allreduce passed.
- The MPICH-linked binary launched under OpenMPI failed during
  `MPI_Init` with UCX queue-pair creation errors. The local preflight
  check correctly reported `BLOCKED before launch` and exited with status
  1.
- **Transport caveat:** without `--mca pml ucx`, OpenMPI selected `ob1`.
  The initial run therefore used TCP despite `UCX_TLS` and
  `UCX_NET_DEVICES` being set. Those TCP logs are preserved as diagnostics,
  not as IB measurements.

## OSU inter-node measurements

The InfiniBand benchmark commands explicitly selected OpenMPI's UCX PML,
restricted UCX transports to `rc,ud,dc,sm`, and selected
`mlx5_0:1`:

| Test | Result |
|---|---|
| OSU latency, 1 byte | 1.57 us average |
| OSU bandwidth, 2 MiB | 11,236.16 MB/s |
| OSU bandwidth, 4 MiB | 11,222.48 MB/s |

The default-PML TCP run measured 29.59 us for 1-byte latency and peaked
at 1,304.84 MB/s for 4 MiB; it is retained only to document the transport
selection issue.

## Artifacts

- `cross_node_matched_ucx.log` — forced-UCX matched allreduce and PML
  selection.
- `cross_node_mismatch.log`, `blocked_with_check.log` — mismatch failure
  and preflight block.
- `osu_latency_ucx_ib.log`, `osu_bw_ucx_ib.log` — UCX/InfiniBand
  measurements.
- `*_default_pml.log` — initial TCP fallback measurements.
- `node01_*` and `node02_diagnostics.txt` — IB, network, and firewalld
  diagnostics.
- `hostfile_ip` — tested two-node hostfile.

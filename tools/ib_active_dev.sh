#!/usr/bin/env bash
# Print the name of the first RDMA device whose port 1 is an ACTIVE InfiniBand
# port.  Device names differ between nodes (mlx5_0 on one, ibp161s0 on another
# after a rename) and RoCE adapters (link layer Ethernet) are listed alongside,
# so "the first device in ibv_devices" is not a safe choice.
# Exit status 1, with every device's state on stderr, if there is none.
found=""
for d in /sys/class/infiniband/*; do
  [ -e "$d/ports/1/link_layer" ] || continue
  ll="$(cat "$d/ports/1/link_layer")"; st="$(cat "$d/ports/1/state")"
  echo "$(basename "$d"): $ll, $st" >&2
  if [ -z "$found" ] && [ "$ll" = InfiniBand ] && [[ "$st" == *ACTIVE* ]]; then
    found="$(basename "$d")"
  fi
done
[ -n "$found" ] && echo "$found" || exit 1

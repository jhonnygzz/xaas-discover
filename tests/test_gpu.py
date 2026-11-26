#!/usr/bin/env python3
"""
tests/test_gpu.py — GPU module tests with mocked nvidia-smi output.
No GPU needed.  Prints PASS/FAIL per check; exits nonzero on failure.

The old-driver case reproduces the K80 node (driver 470.256.02), where
nvidia-smi rejected the compute_cap field and the probe reported an error.
"""
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import xaas_discover.gpu.detect as det  # noqa: E402

failures = 0


def check(label, cond, detail=""):
    global failures
    print(("  PASS  " if cond else "  FAIL  ") + label + ("" if cond else f"  ({detail})"))
    if not cond:
        failures += 1


def fake_run(responses):
    """responses: list of (returncode, stdout, stderr) consumed in order."""
    it = iter(responses)

    def run(cmd, capture_output=True, text=True, check=False):
        rc, out, err = next(it)
        if check and rc != 0:
            raise subprocess.CalledProcessError(rc, cmd, out, err)
        return SimpleNamespace(returncode=rc, stdout=out, stderr=err)
    return run


print("\n1. New driver: compute_cap from nvidia-smi")
det.subprocess.run = fake_run([(0, "0, Tesla M40, 5.2, 12288 MiB, 560.35.05\n", "")])
g = det._probe_nvidia()
check("one GPU", len(g) == 1)
check("compute cap 5.2", g[0]["compute_cap"] == "5.2")
check("source nvidia-smi", g[0]["compute_cap_source"] == "nvidia-smi")
check("ratio 1:32 (weak)", g[0].get("fp64_fp32_ratio") == "1:32")

print("\n2. Old driver (K80, 470): compute_cap rejected, CUDA driver answers")
det.subprocess.run = fake_run([
    (2, 'Field "compute_cap" is not a valid field to query.\n', ""),
    (0, "0, Tesla K80, 00000000:04:00.0, 11441 MiB, 470.256.02\n"
        "1, Tesla K80, 00000000:05:00.0, 11441 MiB, 470.256.02\n", ""),
])
det._cc_from_cuda_driver = lambda: {"04:00.0": "3.7", "05:00.0": "3.7"}
g = det._probe_nvidia()
check("two GPUs", len(g) == 2)
check("compute cap 3.7 on both", all(x["compute_cap"] == "3.7" for x in g))
check("source cuda_driver", all(x["compute_cap_source"] == "cuda_driver" for x in g))
check("ratio 1:3 (strong)", g[0].get("fp64_fp32_ratio") == "1:3")

print("\n3. Old driver, no libcuda: product-name fallback")
det.subprocess.run = fake_run([
    (2, 'Field "compute_cap" is not a valid field to query.\n', ""),
    (0, "0, Tesla K80, 00000000:04:00.0, 11441 MiB, 470.256.02\n", ""),
])
det._cc_from_cuda_driver = lambda: {}
g = det._probe_nvidia()
check("compute cap 3.7 from name", g[0]["compute_cap"] == "3.7")
check("source name_table", g[0]["compute_cap_source"] == "name_table")

print("\n4. Name table does not confuse A100 with A10")
check("A100 -> 8.0", det._cc_from_name("NVIDIA A100-SXM4-80GB") == "8.0")
check("A10 -> 8.6", det._cc_from_name("NVIDIA A10") == "8.6")
check("unknown -> None", det._cc_from_name("Mystery GPU") is None)

print()
print("All tests passed." if failures == 0 else f"{failures} test(s) FAILED.")
sys.exit(1 if failures else 0)

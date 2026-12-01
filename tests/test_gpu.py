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

print("\n5. AMD: gfx name from rocm-smi decides the architecture")
det.subprocess.run = fake_run([(0,
    'WARNING: something harmless\n{"card0": {"Card Series": "Arcturus GL-XL [Instinct MI100]", '
    '"Card Model": "0x738c", "GFX Version": "gfx908", "VRAM Total Memory (B)": "34342961152"}}\n', "")])
g = det._probe_amd()
check("one AMD GPU (warning line skipped)", len(g) == 1)
check("cdna1 from gfx908", g[0]["compute_cap"] == "cdna1")
check("arch_source gfx_version", g[0]["arch_source"] == "gfx_version")
check("ratio 1:2", g[0].get("fp64_fp32_ratio") == "1:2")

print("\n6a. AMD: no gfx in rocm-smi, KFD sysfs answers (no render group needed)")
_orig_sysfs = det._gfx_from_kfd_sysfs
det._gfx_from_kfd_sysfs = lambda: ["gfx908", "gfx908"]
det.subprocess.run = fake_run([(0, '{"card0": {"Card series": "0x738c"}, "card1": {"Card series": "0x738c"}}', "")])
g = det._probe_amd()
check("cdna1 via kfd_sysfs for both cards",
      [x["compute_cap"] for x in g] == ["cdna1", "cdna1"] and g[1]["arch_source"] == "kfd_sysfs")
det._gfx_from_kfd_sysfs = lambda: []

print("\n6. AMD: no gfx in rocm-smi, rocminfo answers")
det.subprocess.run = fake_run([
    (0, '{"card0": {"Card series": "0x738c", "VRAM Total Memory (B)": "1"}}', ""),
    (0, "Agent 1\n  Name:                    AMD EPYC 7763\nAgent 2\n  Name:                    gfx908\n", ""),
])
g = det._probe_amd()
check("cdna1 via rocminfo", g[0]["compute_cap"] == "cdna1" and g[0]["arch_source"] == "rocminfo")

print("\n7. AMD: neither gfx source, product name fallback; unknown gfx stays unknown")
det.subprocess.run = fake_run([
    (0, '{"card0": {"Card series": "AMD Instinct MI100"}}', ""),
    (1, "", "rocminfo failed"),
])
g = det._probe_amd()
check("cdna1 from name", g[0]["compute_cap"] == "cdna1" and g[0]["arch_source"] == "product_name")
det._gfx_from_kfd_sysfs = _orig_sysfs
check("gfx942 not guessed", det._amd_arch_from_gfx("gfx942").startswith("unknown_amd"))

print()
print("All tests passed." if failures == 0 else f"{failures} test(s) FAILED.")
sys.exit(1 if failures else 0)

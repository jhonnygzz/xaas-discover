# AMD GPU detection

Thesis Chapter 3.  Checks the AMD path of the GPU probe on real hardware and
keeps the raw output of every tool it reads, so the parsers can be tested
against it.

```bash
./experiments/gpu_amd_probe/run_amd_probe.sh     # a few minutes
```

The script installs Ubuntu's `rocm-smi` and `rocminfo` packages if they are
missing (a full ROCm installation is not needed), then saves:

| File | Contents |
|---|---|
| `raw/kfd_topology.txt` | the driver's topology files, including each GPU's `gfx_target_version` |
| `raw/rocm_smi_product.*`, `raw/rocminfo.txt` | the tools' output, with exit status |
| `raw/driver.txt`, `raw/lspci.txt`, `raw/versions.txt` | driver module, device files, PCI devices, package versions |
| `xaas_probe.json` | the library's report |
| `summary.txt` | one line per GPU: name, gfx target, architecture and where it came from, fp64:fp32 ratio |
| `test_gpu.txt` | output of `tests/test_gpu.py` on the node |

Results: `results/gpu_amd_probe/<host>_<UTC timestamp>/`.

The probe resolves the architecture in this order: `rocm-smi`, the driver's
`gfx_target_version` in `/sys/class/kfd`, `rocminfo`, and finally the product
name.  The field `arch_source` in the report says which one answered.

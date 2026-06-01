"""
Allow the package to be run as a module:
    python -m xaas_discover [--pretty] [--check-gpu]
"""

from __future__ import annotations

import argparse
import json
import sys

from .probe import generate_report


def _parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(
        description="xaas-discover: deploy-time hardware specialization probe",
    )
    p.add_argument(
        "--pretty", action="store_true",
        help="Pretty-print JSON output (indent=2)",
    )
    p.add_argument(
        "--check-gpu", action="store_true",
        help=(
            "Exit with code 1 if any GPU has a 'weak_fp64' recommendation. "
            "Useful as a CI gate before launching fp64-heavy workloads."
        ),
    )
    return p.parse_args()


def main() -> int:
    args = _parse_args()
    report = generate_report()

    indent = 2 if args.pretty else None
    print(json.dumps(report, indent=indent))

    if args.check_gpu:
        gpu_section = report.get("gpu", {})
        for gpu in gpu_section.get("gpus", []):
            rec = gpu.get("fp_recommendation", "")
            if "WARNING" in rec:
                print(
                    f"\n[check-gpu] FAIL: {gpu['name']} has weak fp64 support.",
                    file=sys.stderr,
                )
                return 1
        if gpu_section.get("status") == "no_gpu":
            print("[check-gpu] WARN: no GPU detected.", file=sys.stderr)
        else:
            print("[check-gpu] PASS: all GPUs have strong fp64 support.",
                  file=sys.stderr)

    return 0


if __name__ == "__main__":
    sys.exit(main())

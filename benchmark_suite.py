#!/usr/bin/env python3
"""
MBG Smart Logistics — IEEE Benchmark Suite (primary entry point)

Generates:
  - api_stability_bench.png
  - ai_pipeline_bench.png
  - routing_consistency_bench.png

Usage:
  pip install requests matplotlib seaborn pandas numpy
  python benchmark_suite.py

Environment:
  MBG_API_URL          http://localhost:8080/api
  MBG_AI_URL           http://localhost:9000
  MBG_BENCH_EMAIL      admin@mbg.com
  MBG_BENCH_PASSWORD   password
  BENCHMARK_OUTPUT_DIR   documentation/benchmark_results (default)
  MBG_API_SLA_MS       200
  MBG_ROUTING_TRIALS   10
  MBG_API_TRIALS       10
"""

from __future__ import annotations

import sys
from pathlib import Path

import matplotlib.pyplot as plt
import seaborn as sns

BENCHMARKS_DIR = Path(__file__).resolve().parent / "benchmarks"
if str(BENCHMARKS_DIR) not in sys.path:
    sys.path.insert(0, str(BENCHMARKS_DIR))

from _bench_api import run_api_stability_benchmark  # noqa: E402
from _bench_common import AI_SERVICE_URL, API_BASE_URL, OUTPUT_DIR  # noqa: E402
from _bench_routing import run_routing_consistency_benchmark  # noqa: E402
from _bench_vision import run_vision_pipeline_benchmark  # noqa: E402


def _configure_plots() -> None:
    plt.style.use("seaborn-v0_8-whitegrid")
    plt.rcParams.update(
        {
            "font.family": "serif",
            "font.size": 10,
            "axes.labelsize": 12,
            "axes.titlesize": 14,
            "figure.titlesize": 16,
        }
    )
    sns.set_palette("husl")


def main() -> None:
    _configure_plots()
    print("=" * 60)
    print("MBG SMART LOGISTICS — BENCHMARK SUITE")
    print(f"  API:    {API_BASE_URL}")
    print(f"  AI:     {AI_SERVICE_URL}")
    print(f"  Output: {OUTPUT_DIR}")
    print("=" * 60)

    run_api_stability_benchmark()
    run_vision_pipeline_benchmark()
    run_routing_consistency_benchmark()

    print("\n" + "=" * 60)
    print("All benchmarks completed.")
    print(f"Charts written to: {OUTPUT_DIR}")
    print("=" * 60)


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"\nBENCHMARK ABORTED: {exc}", file=sys.stderr)
        raise

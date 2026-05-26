#!/usr/bin/env python3
"""Legacy entry — runs API stability benchmark only."""

import sys
from pathlib import Path

BENCHMARKS_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(BENCHMARKS_DIR))

from _bench_api import run_api_stability_benchmark  # noqa: E402

if __name__ == "__main__":
    run_api_stability_benchmark()

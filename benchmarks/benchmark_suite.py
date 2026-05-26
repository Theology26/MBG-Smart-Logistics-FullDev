#!/usr/bin/env python3
"""Delegate to repo-root benchmark_suite.py."""

import runpy
from pathlib import Path

if __name__ == "__main__":
    root_suite = Path(__file__).resolve().parent.parent / "benchmark_suite.py"
    print(f"Delegating to {root_suite}...")
    runpy.run_path(str(root_suite), run_name="__main__")

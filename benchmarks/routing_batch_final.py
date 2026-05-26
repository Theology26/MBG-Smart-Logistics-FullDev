#!/usr/bin/env python3
"""
Routing batch helper — 5 kitchens × 10 schools (single pass).
For full IEEE suite use: python benchmark_suite.py
"""

import sys
import time
from pathlib import Path

import pandas as pd
import requests

BENCHMARKS_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(BENCHMARKS_DIR))

from _bench_common import AI_SERVICE_URL, build_routing_payload, generate_fleet  # noqa: E402

if __name__ == "__main__":
    kitchens, groups = generate_fleet()
    print("=" * 60)
    print("  ROUTING BATCH — 5 kitchens × 10 schools")
    print("=" * 60)
    rows = []
    for k_idx, (kitchen, schools) in enumerate(zip(kitchens, groups), 1):
        payload = build_routing_payload(kitchen["depot_lat"], kitchen["depot_lng"], schools)
        print(f"  [Kitchen {k_idx}/5] {kitchen['name']}...", end=" ", flush=True)
        t0 = time.perf_counter()
        resp = requests.post(f"{AI_SERVICE_URL}/routing/optimize", json=payload, timeout=60)
        ms = (time.perf_counter() - t0) * 1000
        if resp.status_code == 200:
            data = resp.json()
            rows.append({"kitchen": kitchen["name"], "latency_ms": ms, "schools": data.get("total_schools")})
            print(f"OK {ms:.0f}ms ({data.get('total_schools')} schools)")
        else:
            print(f"FAIL HTTP {resp.status_code}")
    if rows:
        print("\n" + pd.DataFrame(rows).to_string(index=False))

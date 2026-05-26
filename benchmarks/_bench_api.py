"""Golang backend API stability benchmark — 10 trials × concurrent levels 10/50/100."""

from __future__ import annotations

import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import List, Optional

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import requests
import seaborn as sns

from _bench_common import (
    API_BASE_URL,
    API_TRIALS,
    CONCURRENT_LEVELS,
    OUTPUT_DIR,
    SLA_MS,
    auth_headers,
    obtain_jwt,
)


def _api_endpoints(token: Optional[str]) -> List[tuple]:
    """(name, method, path, needs_auth) — real routes from backend-golang router."""
    headers = auth_headers(token)
    return [
        ("health", "GET", f"{API_BASE_URL}/health", False),
        ("settings", "GET", f"{API_BASE_URL}/settings", False),
        ("schools", "GET", f"{API_BASE_URL}/schools/", True),
        ("ingredients", "GET", f"{API_BASE_URL}/ingredients/", True),
        ("menus", "GET", f"{API_BASE_URL}/menus/", True),
        ("deliveries", "GET", f"{API_BASE_URL}/deliveries/", True),
        ("schedules", "GET", f"{API_BASE_URL}/schedules/", True),
    ]


def _single_request(method: str, url: str, headers: dict) -> Optional[float]:
    t0 = time.perf_counter()
    try:
        if method == "GET":
            r = requests.get(url, headers=headers, timeout=15)
        else:
            r = requests.post(url, headers=headers, timeout=15)
        if r.status_code < 500:
            return (time.perf_counter() - t0) * 1000
    except Exception:
        pass
    return None


def _run_concurrent_burst(level: int, endpoints: List[tuple], headers: dict) -> List[float]:
    latencies: List[float] = []

    def worker(_: int) -> Optional[float]:
        # Round-robin across endpoints to exercise schools, inventory, etc.
        idx = _ % len(endpoints)
        _name, method, url, needs_auth = endpoints[idx]
        hdrs = headers if needs_auth else {}
        return _single_request(method, url, hdrs)

    with ThreadPoolExecutor(max_workers=level) as pool:
        futures = [pool.submit(worker, i) for i in range(level)]
        for fut in as_completed(futures):
            ms = fut.result()
            if ms is not None:
                latencies.append(ms)
    return latencies


def run_api_stability_benchmark() -> pd.DataFrame:
    print("\n" + "=" * 60)
    print("[BENCHMARK 1] Golang Backend API Stability")
    print(f"  Concurrent levels: {CONCURRENT_LEVELS}")
    print(f"  Iterations per level: {API_TRIALS}")
    print(f"  Safe-zone threshold: {SLA_MS}ms")
    print("=" * 60)

    token = obtain_jwt()
    if token:
        print(f"  Authenticated as {API_BASE_URL}/auth/login OK")
    else:
        print("  [WARN] JWT login failed — protected endpoints may return 401")

    endpoints = _api_endpoints(token)
    headers = auth_headers(token)
    rows: List[dict] = []

    for level in CONCURRENT_LEVELS:
        print(f"\n  Load level: {level} concurrent users")
        for trial in range(1, API_TRIALS + 1):
            print(f"    [Trial {trial}/{API_TRIALS}] {level} users...", end=" ", flush=True)
            latencies = _run_concurrent_burst(level, endpoints, headers)
            avg = float(np.mean(latencies)) if latencies else float("nan")
            p95 = float(np.percentile(latencies, 95)) if latencies else float("nan")
            success_rate = (len(latencies) / level) * 100 if level else 0
            rows.append(
                {
                    "users": level,
                    "trial": trial,
                    "avg_ms": avg,
                    "p95_ms": p95,
                    "n_ok": len(latencies),
                    "success_pct": success_rate,
                }
            )
            print(f"avg={avg:.1f}ms p95={p95:.1f}ms ok={len(latencies)}/{level}")

    df = pd.DataFrame(rows)

    fig, ax = plt.subplots(figsize=(10, 6))
    sns.lineplot(
        data=df,
        x="trial",
        y="avg_ms",
        hue="users",
        marker="o",
        palette="viridis",
        linewidth=2.5,
        ax=ax,
    )
    ax.axhline(y=SLA_MS, color="#6b7280", linestyle=":", linewidth=2, label=f"Safe Zone ({SLA_MS:.0f}ms)")
    ax.fill_between(
        range(1, API_TRIALS + 1),
        0,
        SLA_MS,
        color="#10b981",
        alpha=0.08,
        label="Stable Zone",
    )
    ax.set_title("Golang Backend API Stability under Concurrent Load")
    ax.set_xlabel("Sustained Iteration (Trial)")
    ax.set_ylabel("Mean Response Time (ms)")
    ax.set_xticks(range(1, API_TRIALS + 1))
    ax.legend(title="Concurrent Users")
    fig.tight_layout()

    out = OUTPUT_DIR / "api_stability_bench.png"
    fig.savefig(out, dpi=300)
    plt.close(fig)
    print(f"\n  Saved {out}")
    return df

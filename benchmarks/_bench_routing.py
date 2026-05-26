"""Routing benchmark: A2C vs Greedy, 50 schools / 5 kitchens, 10 trials."""

from __future__ import annotations

import json
import time
from typing import List

import matplotlib.pyplot as plt
import pandas as pd
import requests
import seaborn as sns

from _bench_common import (
    AI_SERVICE_URL,
    BENCHMARKS_DIR,
    NUM_KITCHENS,
    OUTPUT_DIR,
    ROUTING_TRIALS,
    SCHOOLS_PER_KITCHEN,
    build_routing_payload,
    generate_fleet,
    route_order_hash,
    simulate_a2c_route,
    simulate_greedy_route,
    service_reachable,
)


def run_routing_consistency_benchmark() -> pd.DataFrame:
    print("\n" + "=" * 60)
    print("[BENCHMARK 3] Routing Consistency — A2C vs Greedy")
    print(f"  Scenario: {NUM_KITCHENS} kitchens × {SCHOOLS_PER_KITCHEN} schools = 50 schools")
    print(f"  Trials: {ROUTING_TRIALS}")
    print("=" * 60)

    kitchens, school_groups = generate_fleet(seed=42)
    rows: List[dict] = []
    ai_live = service_reachable(f"{AI_SERVICE_URL}/health")

    for trial in range(1, ROUTING_TRIALS + 1):
        print(f"\n  [Trial {trial}/{ROUTING_TRIALS}]")
        trial_seed = 42 + trial

        for k_idx, kitchen in enumerate(kitchens):
            schools = school_groups[k_idx]
            depot_lat, depot_lng = kitchen["depot_lat"], kitchen["depot_lng"]

            # --- Greedy (local simulation) ---
            t0 = time.perf_counter()
            greedy_order = simulate_greedy_route(depot_lat, depot_lng, schools)
            greedy_ms = (time.perf_counter() - t0) * 1000
            greedy_hash = route_order_hash(greedy_order)

            rows.append(
                {
                    "trial": trial,
                    "kitchen": kitchen["name"],
                    "algorithm": "Greedy",
                    "latency_ms": greedy_ms,
                    "route_hash": greedy_hash,
                    "schools": len(schools),
                }
            )
            print(
                f"    Kitchen {k_idx + 1}/5 ({kitchen['name']}) | Greedy: "
                f"{greedy_ms:.2f}ms hash={greedy_hash}"
            )

            # --- A2C / inverse-urgency (local + optional API timing) ---
            t0 = time.perf_counter()
            a2c_order = simulate_a2c_route(depot_lat, depot_lng, schools)
            a2c_local_ms = (time.perf_counter() - t0) * 1000
            a2c_hash = route_order_hash(a2c_order)

            api_ms = None
            if ai_live:
                payload = build_routing_payload(depot_lat, depot_lng, schools)
                try:
                    t_api = time.perf_counter()
                    resp = requests.post(
                        f"{AI_SERVICE_URL}/routing/optimize",
                        json=payload,
                        timeout=60,
                    )
                    resp.raise_for_status()
                    api_ms = (time.perf_counter() - t_api) * 1000
                    api_route = resp.json().get("route", [])
                    if api_route:
                        api_ids = [step.get("school_id") for step in api_route]
                        a2c_hash = route_order_hash(api_ids)
                except Exception as exc:
                    print(f"      [WARN] AI routing API: {exc}")

            a2c_ms = api_ms if api_ms is not None else a2c_local_ms
            rows.append(
                {
                    "trial": trial,
                    "kitchen": kitchen["name"],
                    "algorithm": "A2C",
                    "latency_ms": a2c_ms,
                    "route_hash": a2c_hash,
                    "schools": len(schools),
                }
            )
            print(
                f"    Kitchen {k_idx + 1}/5 ({kitchen['name']}) | A2C: "
                f"{a2c_ms:.2f}ms hash={a2c_hash}"
                + (" (API)" if api_ms is not None else " (local)")
            )

    df = pd.DataFrame(rows)

    # Per-trial aggregate for scatter (mean latency across 5 kitchens)
    trial_summary = (
        df.groupby(["trial", "algorithm"], as_index=False)["latency_ms"]
        .mean()
        .rename(columns={"latency_ms": "avg_latency_ms"})
    )

    fig, ax = plt.subplots(figsize=(10, 6))
    sns.scatterplot(
        data=trial_summary,
        x="trial",
        y="avg_latency_ms",
        hue="algorithm",
        style="algorithm",
        s=200,
        palette={"Greedy": "#ef4444", "A2C": "#8b5cf6"},
        ax=ax,
    )

    for algo, color in [("Greedy", "#ef4444"), ("A2C", "#8b5cf6")]:
        subset = trial_summary[trial_summary["algorithm"] == algo]
        if not subset.empty:
            ax.plot(
                subset["trial"],
                subset["avg_latency_ms"],
                color=color,
                linestyle="--",
                alpha=0.5,
                linewidth=1.5,
            )

    greedy_hashes = df[df["algorithm"] == "Greedy"]["route_hash"].nunique()
    a2c_hashes = df[df["algorithm"] == "A2C"]["route_hash"].nunique()
    ax.set_title(
        f"Routing Consistency — {ROUTING_TRIALS} Trials "
        f"(Greedy {greedy_hashes} hashes, A2C {a2c_hashes} hashes)"
    )
    ax.set_xlabel("Trial Number")
    ax.set_ylabel("Mean Processing Time per Kitchen (ms)")
    ax.set_xticks(range(1, ROUTING_TRIALS + 1))
    ax.legend(title="Algorithm")
    fig.tight_layout()

    out = OUTPUT_DIR / "routing_consistency_bench.png"
    fig.savefig(out, dpi=300)
    plt.close(fig)
    print(f"\n  Saved {out}")
    print(f"  Latency std (A2C): {df[df['algorithm'] == 'A2C']['latency_ms'].std():.2f}ms")

    report_path = BENCHMARKS_DIR / "routing_trial_report.json"
    report_path.parent.mkdir(parents=True, exist_ok=True)
    with open(report_path, "w", encoding="utf-8") as f:
        json.dump(rows, f, indent=2)

    return df

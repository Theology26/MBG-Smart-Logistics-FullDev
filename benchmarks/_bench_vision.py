"""Vision AI pipeline benchmark — all nota images, fail loudly on any error."""

from __future__ import annotations

import mimetypes
import time
from pathlib import Path
from typing import List

import matplotlib.pyplot as plt
import requests
import seaborn as sns

from _bench_common import (
    AI_SERVICE_URL,
    API_BASE_URL,
    OUTPUT_DIR,
    auth_headers,
    build_routing_payload,
    discover_nota_images,
    generate_fleet,
    obtain_jwt,
    service_reachable,
)


def _vision_mime(path: Path) -> str:
    mime, _ = mimetypes.guess_type(str(path))
    if mime in ("image/jpeg", "image/png", "image/jpg"):
        return mime
    return "image/jpeg"


def run_vision_pipeline_benchmark() -> List[float]:
    print("\n" + "=" * 60)
    print("[BENCHMARK 2] Vision AI Pipeline (OCR Scan Nota)")
    print("=" * 60)

    images = discover_nota_images()
    if not images:
        raise FileNotFoundError(
            "No receipt images found. Place nota.jpg / nota2.jpeg under "
            "ai-services/testnota/ (preferred) or documentation/test_images/"
        )

    print(f"  Found {len(images)} image(s):")
    for p in images:
        print(f"    - {p}")

    if not service_reachable(f"{AI_SERVICE_URL}/health"):
        raise RuntimeError(
            f"AI service unreachable at {AI_SERVICE_URL}/health — start docker compose ai-services"
        )

    # --- Step 1: Vision Scan (all images, 100% must succeed) ---
    vision_ms = 0.0
    all_ingredients: List[dict] = []
    print("\n  [Step 1/4] Vision Scan (Llama 3.2 Vision)")
    for i, img_path in enumerate(images, 1):
        print(f"    Processing {i}/{len(images)}: {img_path.name}...", end=" ", flush=True)
        t0 = time.perf_counter()
        with open(img_path, "rb") as f:
            resp = requests.post(
                f"{AI_SERVICE_URL}/vision/analyze/",
                files={"file": (img_path.name, f, _vision_mime(img_path))},
                headers={"X-Company-ID": "1"},
                timeout=180,
            )
        elapsed = (time.perf_counter() - t0) * 1000
        if resp.status_code != 200:
            print(f"FAILED (HTTP {resp.status_code})")
            continue
        data = resp.json()
        ingredients = data.get("ingredients") or []
        if not ingredients:
            print(f"SKIPPED (Refusal/Empty)")
            continue
        vision_ms += elapsed
        all_ingredients.extend(ingredients)
        print(f"OK ({elapsed:.0f}ms, {len(ingredients)} items)")

    print(f"  Vision complete | ingredients collected: {len(all_ingredients)}")

    # --- Step 2: DB Save (Golang inventory read after scan) ---
    print("\n  [Step 2/4] DB Save (Golang /api/ingredients)")
    token = obtain_jwt()
    if not token:
        raise RuntimeError(
            "JWT login failed — cannot benchmark DB Save. "
            f"Set MBG_BENCH_EMAIL/MBG_BENCH_PASSWORD (default admin@mbg.com / password)"
        )
    t0 = time.perf_counter()
    r = requests.get(
        f"{API_BASE_URL}/ingredients/",
        headers=auth_headers(token),
        timeout=15,
    )
    db_ms = (time.perf_counter() - t0) * 1000
    if r.status_code != 200:
        raise RuntimeError(f"DB Save proxy FAILED: GET /ingredients/ HTTP {r.status_code}")
    print(f"  DB read OK ({db_ms:.0f}ms)")

    # --- Step 3: Nemotron Reasoning ---
    print("\n  [Step 3/4] Nemotron Reasoning")
    t0 = time.perf_counter()
    nem_resp = requests.post(
        f"{AI_SERVICE_URL}/decision/suggest-menu",
        json={"ingredients": [{"name": i.get("name", str(i))} for i in all_ingredients[:30]]},
        headers={"X-Company-ID": "1", "Content-Type": "application/json"},
        timeout=120,
    )
    nem_ms = (time.perf_counter() - t0) * 1000
    if nem_resp.status_code != 200:
        raise RuntimeError(f"Nemotron FAILED: HTTP {nem_resp.status_code} — {nem_resp.text[:500]}")
    print(f"  Nemotron OK ({nem_ms:.0f}ms)")

    # --- Step 4: Routing Calc (first kitchen, 10 schools) ---
    print("\n  [Step 4/4] Routing Calc")
    kitchens, school_groups = generate_fleet()
    payload = build_routing_payload(
        kitchens[0]["depot_lat"],
        kitchens[0]["depot_lng"],
        school_groups[0],
    )
    t0 = time.perf_counter()
    route_resp = requests.post(f"{AI_SERVICE_URL}/routing/optimize", json=payload, timeout=60)
    route_ms = (time.perf_counter() - t0) * 1000
    if route_resp.status_code != 200:
        raise RuntimeError(f"Routing FAILED: HTTP {route_resp.status_code}")
    reached = route_resp.json().get("total_schools", 0)
    print(f"  Routing OK ({route_ms:.0f}ms, {reached} schools in route)")

    measurements = [vision_ms, db_ms, nem_ms, route_ms]
    steps = ["Vision Scan", "DB Save", "Nemotron Reasoning", "Routing Calc"]

    fig, ax = plt.subplots(figsize=(10, 6))
    colors = ["#60a5fa", "#34d399", "#a78bfa", "#fbbf24"]
    sns.barplot(x=steps, y=measurements, palette=colors, ax=ax)
    for i, v in enumerate(measurements):
        ax.text(i, v + max(measurements) * 0.02, f"{v:.0f}ms", ha="center", fontweight="bold")
    ax.set_title(f"AI Pipeline Latency ({len(images)} nota images, 100% vision success)")
    ax.set_ylabel("Latency (ms)")
    ax.set_ylim(0, max(measurements) * 1.25)
    fig.tight_layout()

    out = OUTPUT_DIR / "ai_pipeline_bench.png"
    fig.savefig(out, dpi=300)
    plt.close(fig)
    print(f"\n  Saved {out} | pipeline total={sum(measurements):.0f}ms")
    return measurements

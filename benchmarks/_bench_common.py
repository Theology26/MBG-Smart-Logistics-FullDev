"""Shared configuration and helpers for MBG benchmark scripts."""

from __future__ import annotations

import os
import random
import time
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import requests

REPO_ROOT = Path(__file__).resolve().parent.parent
BENCHMARKS_DIR = Path(__file__).resolve().parent

API_BASE_URL = os.getenv("MBG_API_URL", "http://127.0.0.1:8080/api").rstrip("/")
AI_SERVICE_URL = os.getenv("MBG_AI_URL", "http://127.0.0.1:9000").rstrip("/")
BENCHMARK_RESULTS_DIR = REPO_ROOT / "documentation" / "benchmark_results"
OUTPUT_DIR = Path(os.getenv("BENCHMARK_OUTPUT_DIR", BENCHMARK_RESULTS_DIR))
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

ROUTING_TRIALS = int(os.getenv("MBG_ROUTING_TRIALS", "10"))
API_TRIALS = int(os.getenv("MBG_API_TRIALS", "10"))
CONCURRENT_LEVELS = [10, 50, 100]
SLA_MS = float(os.getenv("MBG_API_SLA_MS", "200"))

NUM_KITCHENS = 5
SCHOOLS_PER_KITCHEN = 10
TOTAL_SCHOOLS = NUM_KITCHENS * SCHOOLS_PER_KITCHEN  # 50

BENCH_EMAIL = os.getenv("MBG_BENCH_EMAIL", "admin@mbg.com")
BENCH_PASSWORD = os.getenv("MBG_BENCH_PASSWORD", "password")

NOTA_SEARCH_DIRS = (
    REPO_ROOT / "ai-services" / "testnota",
    REPO_ROOT / "documentation" / "test_images",
    REPO_ROOT / "testnota",
    BENCHMARKS_DIR / "ai-services" / "testnota",
)

IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}

# Malang / East Java anchor (realistic coordinates)
MALANG_CENTER = (-7.9823, 112.6308)


def discover_nota_images() -> List[Path]:
    """Collect unique receipt images from all known test directories."""
    found: Dict[str, Path] = {}
    for directory in NOTA_SEARCH_DIRS:
        if not directory.is_dir():
            continue
        for path in sorted(directory.iterdir()):
            if path.is_file() and path.suffix.lower() in IMAGE_EXTENSIONS and path.stat().st_size > 0:
                found[path.name.lower()] = path
    return sorted(found.values(), key=lambda p: p.name.lower())


def jakarta_coords(rng: random.Random, center_lat: float, center_lng: float, spread: float = 0.04) -> Tuple[float, float]:
    lat = center_lat + rng.uniform(-spread, spread)
    lng = center_lng + rng.uniform(-spread, spread)
    return round(lat, 6), round(lng, 6)


def generate_fleet(seed: int = 42) -> Tuple[List[dict], List[List[dict]]]:
    """
    5 kitchens (Dapur), 50 schools — 10 schools assigned to each kitchen.
    Returns (kitchens, school_groups) where each group has exactly 10 schools.
    """
    rng = random.Random(seed)
    kitchens = []
    school_groups: List[List[dict]] = []

    kitchen_names = [
        "SPPG Blimbing",
        "SPPG Klojen",
        "SPPG Lowokwaru",
        "SPPG Sukun",
        "SPPG Kedungkandang",
    ]
    offsets = [(-0.03, 0.02), (0.0, 0.0), (0.02, -0.02), (-0.02, -0.03), (0.03, 0.01)]

    school_id = 1
    for k_idx, (name, (dlat, dlng)) in enumerate(zip(kitchen_names, offsets)):
        depot_lat, depot_lng = jakarta_coords(rng, MALANG_CENTER[0] + dlat, MALANG_CENTER[1] + dlng, spread=0.008)
        kitchens.append(
            {
                "id": k_idx + 1,
                "name": name,
                "depot_lat": depot_lat,
                "depot_lng": depot_lng,
            }
        )
        group = []
        for _ in range(SCHOOLS_PER_KITCHEN):
            lat, lng = jakarta_coords(rng, depot_lat, depot_lng, spread=0.025)
            group.append(
                {
                    "id": school_id,
                    "name": f"SDN Wilayah {school_id}",
                    "latitude": lat,
                    "longitude": lng,
                    "demand": rng.randint(20, 50),
                    "time_window_minutes": rng.randint(60, 240),
                }
            )
            school_id += 1
        school_groups.append(group)

    return kitchens, school_groups


def build_routing_payload(depot_lat: float, depot_lng: float, schools: List[dict]) -> dict:
    return {
        "depot_lat": depot_lat,
        "depot_lng": depot_lng,
        "schools": schools,
        "vehicle_capacity": 500,
        "max_time_minutes": 480,
    }


def haversine_m(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """Approximate distance in meters (equirectangular, sufficient for bench)."""
    dlat = (lat2 - lat1) * 111_320
    dlng = (lng2 - lng1) * 111_320 * max(0.3, abs(__import__("math").cos(lat1 * __import__("math").pi / 180)))
    return (dlat**2 + dlng**2) ** 0.5


def simulate_greedy_route(depot_lat: float, depot_lng: float, schools: List[dict]) -> List[int]:
    """Nearest-neighbor greedy visit order (school indices)."""
    remaining = list(range(len(schools)))
    order: List[int] = []
    cur_lat, cur_lng = depot_lat, depot_lng
    while remaining:
        best_j = min(
            remaining,
            key=lambda j: haversine_m(cur_lat, cur_lng, schools[j]["latitude"], schools[j]["longitude"]),
        )
        order.append(best_j)
        s = schools[best_j]
        cur_lat, cur_lng = s["latitude"], s["longitude"]
        remaining.remove(best_j)
    return order


def simulate_a2c_route(depot_lat: float, depot_lng: float, schools: List[dict]) -> List[int]:
    """Inverse-urgency weighted heuristic (matches ai-services scoring spirit)."""
    remaining = list(range(len(schools)))
    order: List[int] = []
    cur_lat, cur_lng = depot_lat, depot_lng
    while remaining:
        best_j, best_score = -1, -1.0
        for j in remaining:
            s = schools[j]
            dist = max(haversine_m(cur_lat, cur_lng, s["latitude"], s["longitude"]), 1.0)
            urgency = max(s.get("time_window_minutes", 120), 1)
            score = (1.0 / dist) + (urgency * 5.0)
            if score > best_score:
                best_score, best_j = score, j
        order.append(best_j)
        s = schools[best_j]
        cur_lat, cur_lng = s["latitude"], s["longitude"]
        remaining.remove(best_j)
    return order


def route_order_hash(order: List[int]) -> str:
    import hashlib

    return hashlib.md5(",".join(map(str, order)).encode()).hexdigest()[:12]


def service_reachable(url: str) -> bool:
    try:
        return requests.get(url, timeout=3).status_code == 200
    except Exception:
        return False


def obtain_jwt() -> Optional[str]:
    try:
        r = requests.post(
            f"{API_BASE_URL}/auth/login",
            json={"email": BENCH_EMAIL, "password": BENCH_PASSWORD},
            timeout=10,
        )
        if r.status_code == 200:
            body = r.json()
            payload = body.get("data")
            if isinstance(payload, dict) and payload.get("token"):
                return payload["token"]
            if body.get("token"):
                return body["token"]
    except Exception:
        pass
    return None


def auth_headers(token: Optional[str]) -> dict:
    if token:
        return {"Authorization": f"Bearer {token}"}
    return {}

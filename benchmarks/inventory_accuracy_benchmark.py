#!/usr/bin/env python3
"""
Inventory accuracy benchmark (field extraction vs ground truth).
Outputs vision_empiric_test.png — separate from benchmark_suite.py pipeline chart.

Requires: pip install tabulate
"""

from __future__ import annotations

import base64
import json
import os
import re
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import requests
from tabulate import tabulate

BENCHMARKS_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(BENCHMARKS_DIR))
from _bench_common import AI_SERVICE_URL, REPO_ROOT, discover_nota_images  # noqa: E402

if sys.platform == "win32":
    import codecs

    sys.stdout = codecs.getwriter("utf-8")(sys.stdout.detach())
    sys.stderr = codecs.getwriter("utf-8")(sys.stderr.detach())

FASTAPI_URL = f"{AI_SERVICE_URL}/vision/analyze/"
NVIDIA_API_KEY = os.getenv("NVIDIA_API_KEY", "")
LLAMA_VISION_MODEL = "meta/llama-3.2-90b-vision-instruct"
NVIDIA_API_URL = "https://integrate.api.nvidia.com/v1/chat/completions"

GROUND_TRUTH = {
    "nota2.jpeg": {
        "type": "Handwritten (Pasar 1)",
        "items": [
            {"name": "Beras Danau", "qty": 1.0, "unit": "sak", "requires_norm": False},
            {"name": "Kopi AAA", "qty": 1.0, "unit": "kg", "requires_norm": False},
            {"name": "Masako", "qty": 1.0, "unit": "ptg", "requires_norm": False},
            {"name": "Bawang Merah", "qty": 0.5, "unit": "kg", "requires_norm": True},
            {"name": "Bawang Putih", "qty": 1.0, "unit": "kg", "requires_norm": True},
        ],
    },
    "nota.jpg": {
        "type": "Printed (Grosir)",
        "items": [
            {"name": "Beras", "qty": 4000.0, "unit": "kg", "requires_norm": False},
            {"name": "Minyak Goreng", "qty": 1600.0, "unit": "kg", "requires_norm": False},
            {"name": "Gula Pasir", "qty": 1600.0, "unit": "kg", "requires_norm": False},
        ],
    },
}


def parse_ai_quantity(quantity_str):
    if not quantity_str:
        return 0.0, ""
    q_str = str(quantity_str).lower().strip()
    if "1/2" in q_str or "setengah" in q_str:
        qty = 0.5
        q_str = re.sub(r"1/2|setengah", "", q_str)
    else:
        num_match = re.search(r"([\d.,]+)", q_str)
        qty = 0.0
        if num_match:
            n_str = num_match.group(1)
            if "." in n_str and "," not in n_str and len(n_str.split(".")[-1]) == 3:
                n_str = n_str.replace(".", "")
            elif "." in n_str and n_str.count(".") > 1:
                n_str = n_str.replace(".", "")
            n_str = n_str.replace(",", ".")
            try:
                qty = float(n_str)
            except ValueError:
                pass
    unit = re.sub(r"[\d.,]", "", q_str).replace("/", "").strip()
    if unit == "ken":
        unit = "jerigen"
    return qty, unit


def normalize_string(s):
    if not s:
        return ""
    return re.sub(r"[^a-zA-Z0-9]", "", s.lower())


def calculate_match_score(gt_item, ai_item):
    score = 0
    max_score = 3
    gt_name_norm = normalize_string(gt_item["name"])
    ai_name_norm = normalize_string(ai_item.get("name", ""))
    if gt_name_norm in ai_name_norm or ai_name_norm in gt_name_norm:
        score += 1
    elif gt_name_norm[:5] in ai_name_norm:
        score += 1
    else:
        return -1, max_score, "Miss"
    ai_qty, ai_unit = parse_ai_quantity(ai_item.get("quantity", ""))
    gt_qty = gt_item["qty"]
    qty_match = abs(gt_qty - ai_qty) < 0.1 or abs(gt_qty - ai_qty * 1000) < 0.1 or abs(gt_qty / 1000 - ai_qty) < 0.1
    if qty_match:
        score += 1
    unit_match = gt_item["unit"].lower() == ai_unit or ai_unit in gt_item["unit"].lower()
    if unit_match:
        score += 1
    is_perfect = score == max_score
    status = "Perfect" if is_perfect else "Partial" if score > 0 else "Miss"
    return score, max_score, status


def call_fastapi_vision(image_path: Path):
    with open(image_path, "rb") as f:
        resp = requests.post(FASTAPI_URL, files={"file": (image_path.name, f, "image/jpeg")}, timeout=120)
    resp.raise_for_status()
    return resp.json().get("ingredients", [])


def call_nvidia_nim_direct(image_path: Path):
    if not NVIDIA_API_KEY:
        raise RuntimeError("NVIDIA_API_KEY not set for direct NIM fallback")
    with open(image_path, "rb") as f:
        b64_image = base64.b64encode(f.read()).decode("utf-8")
    payload = {
        "model": LLAMA_VISION_MODEL,
        "messages": [
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": "Extract ingredients JSON only."},
                    {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b64_image}"}},
                ],
            }
        ],
        "max_tokens": 1024,
        "temperature": 0.1,
    }
    resp = requests.post(
        NVIDIA_API_URL,
        headers={"Authorization": f"Bearer {NVIDIA_API_KEY}", "Content-Type": "application/json"},
        json=payload,
        timeout=120,
    )
    resp.raise_for_status()
    text = resp.json()["choices"][0]["message"]["content"]
    json_match = re.search(r"(\{.*\})", text, re.DOTALL)
    if json_match:
        return json.loads(json_match.group(1)).get("ingredients", [])
    return []


def get_ai_prediction(image_path: Path):
    try:
        return call_fastapi_vision(image_path)
    except Exception as exc:
        print(f"  [WARN] FastAPI failed: {exc}")
        return call_nvidia_nim_direct(image_path)


def _image_index() -> dict:
    return {p.name.lower(): p for p in discover_nota_images()}


def main():
    print("=" * 80)
    print("  MBG SMART LOGISTICS — INVENTORY ACCURACY BENCHMARK")
    print("=" * 80)

    index = _image_index()
    results = {}

    for filename, gt_data in GROUND_TRUTH.items():
        image_path = index.get(filename.lower())
        print(f"\n[{gt_data['type']}] {filename}")
        if not image_path:
            raise FileNotFoundError(f"Missing receipt image: {filename} (searched testnota paths)")

        ai_preds = get_ai_prediction(image_path)
        if not ai_preds:
            raise RuntimeError(f"Empty vision result for {filename}")

        table_rows = []
        total_fields = matched_fields = norm_targets = norm_success = 0
        available_ai = list(ai_preds)

        for i, gt in enumerate(gt_data["items"]):
            best_score, best_ai, best_status = -1, None, "Miss"
            for ai in available_ai:
                score, max_score, status = calculate_match_score(gt, ai)
                if score > best_score:
                    best_score, best_ai, best_status = score, ai, status
            if best_ai in available_ai and best_score >= 0:
                available_ai.remove(best_ai)
            total_fields += 3
            if best_score > -1:
                matched_fields += best_score
            if gt["requires_norm"]:
                norm_targets += 1
                if best_score > 0 and normalize_string(gt["name"]) in normalize_string(best_ai.get("name", "")):
                    norm_success += 1
            gt_text = f"{gt['name']} ({gt['qty']} {gt['unit']})"
            ai_text = f"{best_ai.get('name', 'N/A')} ({best_ai.get('quantity', 'N/A')})" if best_ai else "N/A"
            table_rows.append([f"Item {i+1}", gt_text, ai_text, best_status])

        accuracy = (matched_fields / total_fields) * 100 if total_fields else 0
        norm_rate = (norm_success / norm_targets) * 100 if norm_targets else 100
        results[gt_data["type"]] = {"accuracy": accuracy, "norm_rate": norm_rate}
        print(tabulate(table_rows, headers=["#", "Ground Truth", "Llama 3.2", "Status"], tablefmt="grid"))
        print(f"  Accuracy: {accuracy:.1f}% | Normalization: {norm_rate:.1f}%")

    labels = list(results.keys())
    fig, ax = plt.subplots(figsize=(9, 6))
    x = range(len(labels))
    width = 0.35
    ax.bar([i - width / 2 for i in x], [results[l]["accuracy"] for l in labels], width, label="Field Accuracy", color="#1A73E8")
    ax.bar([i + width / 2 for i in x], [results[l]["norm_rate"] for l in labels], width, label="Normalization", color="#00C853")
    ax.set_xticks(x)
    ax.set_xticklabels(labels)
    ax.set_ylim(0, 115)
    ax.legend()
    ax.set_title("Vision AI Benchmark — Context-Aware Extraction")
    out = REPO_ROOT / "documentation" / "benchmark_results" / "vision_empiric_test.png"
    fig.savefig(out, dpi=300, bbox_inches="tight")
    plt.close(fig)
    print(f"\nSaved {out}")


if __name__ == "__main__":
    main()

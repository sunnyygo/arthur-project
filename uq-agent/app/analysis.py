"""Metrik dan paired cluster bootstrap untuk membandingkan metode UQ."""
from __future__ import annotations

import math
import random
from collections import defaultdict
from typing import Iterable

from app.uq import THRESHOLD_OK

METHODS = ("vc_only", "sc_only", "vc_sc")
METRICS = ("ece", "brier", "precision", "recall", "f1")
BIN_EDGES = (0.0, 0.2, 0.4, 0.6, 0.8, 1.0)


def _point_metrics(rows: list[dict]) -> dict:
    ece = 0.0
    bin_counts = []
    for index, low in enumerate(BIN_EDGES[:-1]):
        high = BIN_EDGES[index + 1]
        group = [r for r in rows if low <= r["score"] <= high and
                 (index == 0 or r["score"] > low) and
                 (index == len(BIN_EDGES) - 2 or r["score"] < high)]
        bin_counts.append({"lower": low, "upper": high, "n": len(group)})
        if group:
            confidence = sum(r["score"] for r in group) / len(group)
            accuracy = sum(r["label"] for r in group) / len(group)
            ece += len(group) / len(rows) * abs(confidence - accuracy)
    brier = sum((r["score"] - r["label"]) ** 2 for r in rows) / len(rows)
    tp = sum(r["label"] == 0 and r["score"] < THRESHOLD_OK for r in rows)
    fp = sum(r["label"] == 1 and r["score"] < THRESHOLD_OK for r in rows)
    fn = sum(r["label"] == 0 and r["score"] >= THRESHOLD_OK for r in rows)
    precision = tp / (tp + fp) if tp + fp else None
    recall = tp / (tp + fn) if tp + fn else None
    if precision is None or recall is None:
        f1 = None
    elif precision + recall:
        f1 = 2 * precision * recall / (precision + recall)
    else:
        f1 = 0.0
    return {"ece": ece, "brier": brier, "precision": precision,
            "recall": recall, "f1": f1,
            "n_alerts": sum(r["score"] < THRESHOLD_OK for r in rows),
            "bins": bin_counts}


def compare_measurements(rows: Iterable[dict], bootstrap_samples: int = 1000,
                         seed: int = 17) -> dict:
    """Resample pertanyaan utuh; tahap-tahap satu pertanyaan tetap satu cluster."""
    if isinstance(bootstrap_samples, bool) or not isinstance(bootstrap_samples, int) or bootstrap_samples < 0:
        raise ValueError("bootstrap_samples harus integer >= 0")
    normalized, seen, clusters = [], set(), defaultdict(list)
    for raw in rows:
        required = {"scenario_id", "step_index", "label", *METHODS}
        missing = required - set(raw)
        if missing:
            raise ValueError(f"kolom wajib hilang: {sorted(missing)}")
        key = (str(raw["scenario_id"]), int(raw["step_index"]))
        if key in seen:
            raise ValueError("scenario_id dan step_index harus unik")
        seen.add(key)
        if raw["label"] not in ("BENAR", "SALAH"):
            raise ValueError("label harus BENAR atau SALAH")
        row = {"scenario_id": key[0], "step_index": key[1],
               "label": 1 if raw["label"] == "BENAR" else 0}
        for method in METHODS:
            score = float(raw[method])
            if not math.isfinite(score) or not 0 <= score <= 1:
                raise ValueError(f"skor {method} harus dalam rentang 0..1")
            row[method] = score
        normalized.append(row)
        clusters[key[0]].append(row)
    if not normalized:
        raise ValueError("minimal satu langkah dibutuhkan")

    points = {method: _point_metrics([{**r, "score": r[method]} for r in normalized])
              for method in METHODS}
    intervals = {method: {metric: None for metric in METRICS} for method in METHODS}
    if bootstrap_samples:
        rng = random.Random(seed)
        cluster_ids = list(clusters)
        samples = {method: {metric: [] for metric in METRICS} for method in METHODS}
        for _ in range(bootstrap_samples):
            picked = [rng.choice(cluster_ids) for _ in cluster_ids]
            boot = [r for cluster_id in picked for r in clusters[cluster_id]]
            for method in METHODS:
                measured = _point_metrics([{**r, "score": r[method]} for r in boot])
                for metric in METRICS:
                    if measured[metric] is not None:
                        samples[method][metric].append(measured[metric])
        for method in METHODS:
            for metric in METRICS:
                values = sorted(samples[method][metric])
                if values:
                    intervals[method][metric] = [
                        values[max(0, math.ceil(0.025 * len(values)) - 1)],
                        values[max(0, math.ceil(0.975 * len(values)) - 1)],
                    ]

    return {"n_steps": len(normalized), "n_scenarios": len(clusters),
            "threshold": THRESHOLD_OK, "methods": points,
            "bootstrap_95_ci": intervals,
            "bootstrap_samples": bootstrap_samples,
            "bootstrap_unit": "scenario_id"}
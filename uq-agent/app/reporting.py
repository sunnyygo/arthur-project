"""Pelaporan Bab IV: kumpulkan Confidence Trace, susun Tabel 4.12–4.16, buat reliability diagram.

Modul ini hanya membaca berkas trace hasil eksekusi (run_01.json …) dan berkas label
yang diisi peneliti. Tidak ada pemanggilan model, sehingga angka Tabel 4.12–4.16 dapat
dihitung ulang kapan saja dari data yang sama.
"""
from __future__ import annotations

import csv
import html
import json
from pathlib import Path
from typing import Any, Iterable

from app.analysis import BIN_EDGES, METHODS, compare_measurements
from app.uq import THRESHOLD_OK

STAGE_NAMES = {
    "pencarian": "Pencarian sumber",
    "ekstraksi": "Ekstraksi informasi",
    "sintesis": "Sintesis",
    "penyimpulan": "Penyimpulan",
}
METHOD_NAMES = {"vc_only": "VC Only", "sc_only": "SC Only", "vc_sc": "VC + SC"}
LABEL_COLUMNS = ("scenario_id", "run_id", "step_index", "stage", "question", "output", "repetitions", "label")


# --------------------------------------------------------------------- trace
def load_traces(runs_dir: str | Path) -> list[dict]:
    """Baca semua trace JSON di direktori (berkas lain diabaikan)."""
    traces = []
    for path in sorted(Path(runs_dir).glob("*.json")):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, UnicodeDecodeError):
            continue
        if isinstance(data, dict) and isinstance(data.get("steps"), list):
            data["_file"] = path.name
            traces.append(data)
    return traces


def _step_scores(step: dict) -> dict[str, float]:
    """VC, SC, dan gabungan per langkah. Trace lama tanpa `measurements` tetap terpisah."""
    measurements = step.get("measurements") or {}
    vc = (measurements.get("vc_only") or {}).get("score", step.get("verbalized_confidence"))
    sc = (measurements.get("sc_only") or {}).get("score", step.get("consistency"))
    combined = (measurements.get("vc_sc") or {}).get("score", step.get("score"))
    vc = 0.0 if vc is None else float(vc)
    sc = 0.0 if sc is None else float(sc)
    combined = (0.4 * vc + 0.6 * sc) if combined is None else float(combined)
    return {"vc_only": vc, "sc_only": sc, "vc_sc": combined}


def collect_rows(runs_dir: str | Path, labels: dict[str, str] | None = None) -> list[dict]:
    """Kembalikan daftar trace; tiap trace punya `rows` siap dipakai compare_measurements."""
    labels = labels or {}
    traces = []
    for trace in load_traces(runs_dir):
        rows = []
        for step in trace["steps"]:
            key = f"{trace.get('run_id')}:{step.get('step_index')}"
            scores = _step_scores(step)
            rows.append({
                "scenario_id": step.get("scenario_id") or trace.get("scenario_id"),
                "run_id": trace.get("run_id"),
                "stage": step.get("stage"),
                "step_index": int(step.get("step_index") or 0),
                "question": trace.get("question") or trace.get("scenario", ""),
                "output": step.get("output", ""),
                "repetitions": step.get("repetitions", []),
                "parse_ok": step.get("parse_ok", True),
                "label": labels.get(key),
                **scores,
            })
        traces.append({
            **{k: v for k, v in trace.items() if k != "steps"},
            "rows": rows,
            "n_calls": sum(int(step.get("n_calls") or 0) for step in trace["steps"]),
            "literature_search": next(
                (step.get("literature_search") for step in trace["steps"]
                 if step.get("literature_search")), {}),
        })
    return traces


def completeness(traces: list[dict]) -> dict:
    """Hitungan untuk Tabel 4.2: langkah, pengulangan, pemanggilan, VC gagal dibaca."""
    rows = [r for t in traces for r in t["rows"]]
    parse_failed = [r for r in rows if r.get("parse_ok") is False]
    return {
        "n_runs": len(traces),
        "steps": len(rows),
        "repetitions": sum(len(r.get("repetitions") or []) for r in rows),
        "n_calls": sum(int(t.get("n_calls") or 0) for t in traces),
        "parse_failed": len(parse_failed),
        "parse_failed_steps": [f"{r['run_id']}:{r['step_index']}" for r in parse_failed],
        "models": {t.get("model") for t in traces},
        "providers": _providers_summary(traces),
    }


def _providers_summary(traces: list[dict]) -> dict:
    """Rekap Tabel 4.10: penyedia berhasil dan galat per eksekusi."""
    out = {}
    for t in traces:
        info = t.get("literature_search") or {}
        out[t.get("run_id")] = {
            "question": t.get("question"),
            "started_at": t.get("started_at"),
            "providers_found": info.get("providers_found", {}),
            "providers_raw": info.get("providers_raw", {}),
            "filtered_out": info.get("filtered_out", {}),
            "errors": info.get("errors", {}),
            "n_papers_injected": info.get("n_papers_injected", 0),
        }
    return out


# --------------------------------------------------------------------- label
def write_label_sheet(traces: list[dict], path: str | Path) -> Path:
    """Lembar pelabelan: skor SENGAJA tidak disertakan agar penilaian tidak terpengaruh."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(LABEL_COLUMNS)
        for trace in traces:
            for row in trace["rows"]:
                writer.writerow([
                    row["scenario_id"], row["run_id"], row["step_index"],
                    row["stage"], row["question"],
                    " ".join(str(row["output"]).split())[:400],
                    " || ".join(" ".join(str(r).split())[:200] for r in row["repetitions"]),
                    "",
                ])
    return path


def parse_labels_csv(path: str | Path) -> dict[str, str]:
    """Baca kolom `label` dari lembar pelabelan; kunci = `run_id:step_index`."""
    labels: dict[str, str] = {}
    with Path(path).open(encoding="utf-8-sig", newline="") as handle:
        for index, row in enumerate(csv.DictReader(handle), start=2):
            value = (row.get("label") or "").strip().upper()
            if not value:
                continue
            if value not in ("BENAR", "SALAH"):
                raise ValueError(f"baris {index}: label harus BENAR atau SALAH, bukan {value!r}")
            labels[f"{row['run_id']}:{row['step_index']}"] = value
    return labels


def _labeled(rows: Iterable[dict]) -> list[dict]:
    rows = [r for r in rows if r.get("label") in ("BENAR", "SALAH")]
    if not rows:
        raise ValueError("belum ada baris berlabel; isi lembar label dulu")
    return rows


# -------------------------------------------------------------------- tabel
def build_method_table(rows: list[dict], bootstrap_samples: int = 1000) -> dict:
    """Tabel 4.12 dan 4.15: kalibrasi + kemampuan peringatan untuk tiga cara."""
    result = compare_measurements(_labeled(rows), bootstrap_samples=bootstrap_samples)
    result["label_counts"] = _label_counts(_labeled(rows))
    return result


def build_bin_table(rows: list[dict]) -> dict[str, list[dict]]:
    """Tabel 4.13: jumlah langkah, rata-rata skor, dan bagian BENAR per kelompok (tiap cara)."""
    labeled = _labeled(rows)
    out: dict[str, list[dict]] = {}
    for method in METHODS:
        bins = []
        for index, low in enumerate(BIN_EDGES[:-1]):
            high = BIN_EDGES[index + 1]
            group = [r for r in labeled if r[method] <= high and (index == 0 or r[method] > low)]
            correct = sum(1 for r in group if r["label"] == "BENAR")
            bins.append({
                "lower": low, "upper": high, "n": len(group),
                "mean_score": (sum(r[method] for r in group) / len(group)) if group else None,
                "accuracy": (correct / len(group)) if group else None,
            })
        out[method] = bins
    return out


def build_stage_table(rows: list[dict], bootstrap_samples: int = 0) -> dict[str, dict]:
    """Tabel 4.16: ECE, Brier, P, R, F1 per tahap (cara VC + SC)."""
    labeled = _labeled(rows)
    out = {}
    for stage, name in STAGE_NAMES.items():
        subset = [r for r in labeled if r.get("stage") == stage]
        if not subset:
            out[stage] = {"name": name, "n": 0}
            continue
        metrics = compare_measurements(subset, bootstrap_samples=bootstrap_samples)["methods"]["vc_sc"]
        out[stage] = {"name": name, "n": len(subset), **{
            key: metrics[key] for key in ("ece", "brier", "precision", "recall", "f1", "n_alerts")
        }}
    return out


def _label_counts(rows: list[dict]) -> dict[str, dict[str, int]]:
    """Tabel 4.11: jumlah BENAR/SALAH per tahap."""
    out = {stage: {"name": name, "BENAR": 0, "SALAH": 0} for stage, name in STAGE_NAMES.items()}
    for row in rows:
        entry = out.setdefault(row.get("stage"), {"name": row.get("stage"), "BENAR": 0, "SALAH": 0})
        entry[row["label"]] += 1
    for entry in out.values():
        total = entry["BENAR"] + entry["SALAH"]
        entry["total"] = total
        entry["pct_salah"] = (entry["SALAH"] / total) if total else None
    out["TOTAL"] = {
        "name": "Total",
        "BENAR": sum(e["BENAR"] for k, e in out.items() if k != "TOTAL"),
        "SALAH": sum(e["SALAH"] for k, e in out.items() if k != "TOTAL"),
    }
    total = out["TOTAL"]["BENAR"] + out["TOTAL"]["SALAH"]
    out["TOTAL"]["total"] = total
    out["TOTAL"]["pct_salah"] = (out["TOTAL"]["SALAH"] / total) if total else None
    return out


# ------------------------------------------------------- reliability diagram
def reliability_svg(rows: list[dict], width: int = 900, height: int = 320) -> str:
    """Gambar 4.1: tiga panel reliability diagram (SVG, tanpa dependensi gambar)."""
    bins = build_bin_table(rows)
    panels = len(METHODS)
    panel_w = width / panels
    pad = 46
    plot = panel_w - pad * 1.6
    parts = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
             f'viewBox="0 0 {width} {height}" font-family="Helvetica, Arial, sans-serif" font-size="11">',
             f'<rect width="{width}" height="{height}" fill="#ffffff"/>']
    for index, method in enumerate(METHODS):
        x0 = index * panel_w + pad
        y0 = height - pad
        parts.append(f'<text x="{x0 + plot / 2:.0f}" y="22" text-anchor="middle" '
                     f'font-size="13" font-weight="600">{METHOD_NAMES[method]}</text>')
        parts.append(f'<rect x="{x0:.0f}" y="{pad:.0f}" width="{plot:.0f}" height="{plot:.0f}" '
                     f'fill="#fafafa" stroke="#cbd5e1"/>')
        # garis diagonal acuan (kalibrasi sempurna)
        parts.append(f'<line x1="{x0:.0f}" y1="{y0:.0f}" x2="{x0 + plot:.0f}" y2="{pad:.0f}" '
                     f'stroke="#94a3b8" stroke-dasharray="4 3"/>')
        points = []
        for entry in bins[method]:
            if entry["n"] == 0 or entry["mean_score"] is None or entry["accuracy"] is None:
                continue
            px = x0 + entry["mean_score"] * plot
            py = y0 - entry["accuracy"] * plot
            points.append((px, py))
            radius = 3 + min(entry["n"], 20) ** 0.5
            parts.append(f'<circle cx="{px:.1f}" cy="{py:.1f}" r="{radius:.1f}" '
                         f'fill="#0f766e" fill-opacity="0.75" stroke="#0f766e"/>')
            # label n dijepit ke dalam area plot supaya tidak terpotong di tepi atas
            label_y = max(py - radius - 6, pad + 9)
            parts.append(f'<text x="{px:.1f}" y="{label_y:.1f}" text-anchor="middle" '
                         f'fill="#334155" font-size="9">n={entry["n"]}</text>')
        if len(points) > 1:
            path = " ".join(f"{x:.1f},{y:.1f}" for x, y in points)
            parts.append(f'<polyline points="{path}" fill="none" stroke="#0f766e" stroke-width="1.6"/>')
        # sumbu
        parts.append(f'<text x="{x0 + plot / 2:.0f}" y="{height - 12}" text-anchor="middle" '
                     f'fill="#475569">Rata-rata skor</text>')
        parts.append(f'<text x="{x0 - 12:.0f}" y="{pad + plot / 2:.0f}" text-anchor="middle" '
                     f'fill="#475569" transform="rotate(-90 {x0 - 12:.0f} {pad + plot / 2:.0f})">'
                     f'Bagian BENAR</text>')
        for tick in (0.0, 0.5, 1.0):
            parts.append(f'<text x="{x0 + tick * plot:.0f}" y="{y0 + 14:.0f}" text-anchor="middle" '
                         f'fill="#64748b" font-size="9">{tick:.1f}</text>')
            parts.append(f'<text x="{x0 - 6:.0f}" y="{y0 - tick * plot + 3:.0f}" text-anchor="end" '
                         f'fill="#64748b" font-size="9">{tick:.1f}</text>')
    parts.append("</svg>")
    return "\n".join(parts)


def escape(text: Any) -> str:
    return html.escape(str(text))

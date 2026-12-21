"""Hitung Tabel 4.2 dan 4.10–4.16 serta Gambar 4.1 dari trace + lembar label.

Langkah 9–14 pada Tabel 4.9. Tidak ada pemanggilan model; semua angka dihitung ulang dari
berkas trace yang sama, sehingga hasil dapat diperiksa ulang.

Keluaran di data/analisis/:
  ringkasan.json      semua angka (untuk dicek ulang)
  tabel.md            tabel siap salin ke Word
  reliability.svg     Gambar 4.1 (tiga panel)

Contoh:
    python scripts/analisis_final.py
    python scripts/analisis_final.py --labels data/labels.csv --bootstrap 1000
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.reporting import (  # noqa: E402
    METHOD_NAMES,
    STAGE_NAMES,
    build_bin_table,
    build_method_table,
    build_stage_table,
    collect_rows,
    completeness,
    parse_labels_csv,
    reliability_svg,
)
from scripts.common import BASE_DIR, RUNS_DIR  # noqa: E402

OUT_DIR = BASE_DIR / "data" / "analisis"


def _fmt(value, digits: int = 3) -> str:
    if value is None:
        return "tidak dapat dihitung"
    if isinstance(value, (list, tuple)):
        return "[" + ", ".join(_fmt(v, digits) for v in value) + "]"
    if isinstance(value, bool):
        return "ya" if value else "tidak"
    if isinstance(value, int):
        return str(value)
    return f"{value:.{digits}f}"


def _counts_table(counts: dict) -> list[str]:
    lines = ["| Tahap | BENAR | SALAH | Jumlah | % SALAH |", "|---|---|---|---|---|"]
    for key, entry in counts.items():
        lines.append(f"| {entry['name']} | {entry['BENAR']} | {entry['SALAH']} | "
                     f"{entry['total']} | {_fmt(entry['pct_salah'], 1)} |")
    return lines


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--runs", default=str(RUNS_DIR))
    parser.add_argument("--labels", default=str(BASE_DIR / "data" / "labels.csv"))
    parser.add_argument("--bootstrap", type=int, default=1000)
    parser.add_argument("--out", default=str(OUT_DIR))
    args = parser.parse_args(argv)

    labels_path = Path(args.labels)
    if not labels_path.is_file():
        print(f"Lembar label belum ada: {labels_path}\nJalankan scripts/label_sheet.py dulu.", file=sys.stderr)
        return 1
    labels = parse_labels_csv(labels_path)
    traces = collect_rows(args.runs, labels=labels)
    if not traces:
        print(f"Belum ada trace di {args.runs}.", file=sys.stderr)
        return 1

    info = completeness(traces)
    rows = [r for t in traces for r in t["rows"]]
    berlabel = [r for r in rows if r["label"] in ("BENAR", "SALAH")]
    if not berlabel:
        print("Belum ada langkah berlabel. Isi kolom `label` di lembar label.", file=sys.stderr)
        return 1

    methods = build_method_table(rows, bootstrap_samples=args.bootstrap)
    bins = build_bin_table(rows)
    stages = build_stage_table(rows, bootstrap_samples=0)

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    payload = {
        "dibuat": datetime.now().isoformat(timespec="seconds"),
        "kelengkapan": {k: v for k, v in info.items() if k != "providers"},
        "per_eksekusi": info["providers"],
        "label": methods["label_counts"],
        "tabel_4_12_4_15": methods,
        "tabel_4_13": bins,
        "tabel_4_16": stages,
    }
    (out / "ringkasan.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2, default=str),
                                        encoding="utf-8")
    (out / "reliability.svg").write_text(reliability_svg(rows), encoding="utf-8")

    md: list[str] = ["# Hasil pengolahan (otomatis)", "",
                     f"Dibuat: {payload['dibuat']} · bootstrap: {args.bootstrap} · "
                     f"statistical_inference: {_fmt(methods.get('statistical_inference'))}", ""]
    if methods.get("warnings"):
        md += ["> **Peringatan**"] + [f"> - {w}" for w in methods["warnings"]] + [""]

    md += ["## Tabel 4.2 Kelengkapan data", "",
           f"- Eksekusi: {info['n_runs']} · langkah: {info['steps']} · "
           f"pengulangan: {info['repetitions']} · pemanggilan model: {info['n_calls']}",
           f"- VC gagal dibaca (nilai netral 0,5): {info['parse_failed']} langkah "
           f"{('(' + ', '.join(info['parse_failed_steps']) + ')') if info['parse_failed_steps'] else ''}",
           f"- Model: {', '.join(sorted(m for m in info['models'] if m)) or '-'}", ""]

    md += ["## Tabel 4.10 Penyedia literatur per eksekusi", "",
           "| Run | Pertanyaan | Penyedia berhasil | Ditolak saringan | Dipakai | Galat |",
           "|---|---|---|---|---|---|"]
    for run, entry in info["providers"].items():
        ok = ", ".join(f"{k}={v}" for k, v in (entry["providers_found"] or {}).items() if v) or "-"
        dropped = sum((entry.get("filtered_out") or {}).values())
        raw = sum((entry.get("providers_raw") or {}).values())
        err = "; ".join(entry["errors"]) or "tidak ada"
        md.append(f"| {run} | {(entry['question'] or '-')[:60]} | {ok} | "
                  f"{dropped} dari {raw} | {entry['n_papers_injected']} | {err} |")
    md.append("")

    md += ["## Tabel 4.11 Distribusi label", ""] + _counts_table(methods["label_counts"]) + [""]

    md += ["## Tabel 4.12 Kalibrasi tiga cara", "",
           "| Cara | ECE | Interval 95% ECE | Brier | Interval 95% Brier |", "|---|---|---|---|---|"]
    for method, metrics in methods["methods"].items():
        ci = methods["bootstrap_95_ci"][method]
        md.append(f"| {METHOD_NAMES[method]} | {_fmt(metrics['ece'])} | {_fmt(ci['ece'])} | "
                  f"{_fmt(metrics['brier'])} | {_fmt(ci['brier'])} |")
    md.append("")

    md += ["## Tabel 4.13 Sebaran langkah per kelompok skor", "",
           "| Cara | Kelompok | n | Rata-rata skor | Bagian BENAR |", "|---|---|---|---|---|"]
    for method, groups in bins.items():
        for entry in groups:
            label = f"{entry['lower']:.2f}–{entry['upper']:.2f}"
            md.append(f"| {METHOD_NAMES[method]} | {label} | {entry['n']} | "
                      f"{_fmt(entry['mean_score'])} | {_fmt(entry['accuracy'])} |")
    md.append("")

    md += ["## Tabel 4.15 Kemampuan peringatan", "",
           "| Cara | Precision | Recall | F1 | Ditandai (C<0,75) | Interval 95% F1 |",
           "|---|---|---|---|---|---|"]
    for method, metrics in methods["methods"].items():
        md.append(f"| {METHOD_NAMES[method]} | {_fmt(metrics['precision'])} | "
                  f"{_fmt(metrics['recall'])} | {_fmt(metrics['f1'])} | {metrics['n_alerts']} | "
                  f"{_fmt(methods['bootstrap_95_ci'][method]['f1'])} |")
    md.append("")

    md += ["## Selisih berpasangan (interval bootstrap per pertanyaan)", "",
           "| Pasangan | Metrik | Selisih | Interval 95% | Kesimpulan |", "|---|---|---|---|---|"]
    for pair, metrics in methods["paired_differences"].items():
        for metric in ("ece", "brier", "precision", "recall", "f1"):
            entry = metrics[metric]
            md.append(f"| {pair} | {metric} | {_fmt(entry['point'])} | {_fmt(entry['ci_95'])} | "
                      f"{entry['conclusion']} |")
    md.append("")

    md += ["## Tabel 4.16 Hasil per tahap (VC + SC)", "",
           "| Tahap | n | ECE | Brier | Precision | Recall | F1 |", "|---|---|---|---|---|---|---|"]
    for stage, entry in stages.items():
        name = STAGE_NAMES.get(stage, entry.get("name", stage))
        if entry.get("n", 0) == 0:
            md.append(f"| {name} | 0 | - | - | - | - | - |")
            continue
        md.append(f"| {name} | {entry['n']} | {_fmt(entry['ece'])} | {_fmt(entry['brier'])} | "
                  f"{_fmt(entry['precision'])} | {_fmt(entry['recall'])} | {_fmt(entry['f1'])} |")
    md.append("")
    md += ["Gambar 4.1: `reliability.svg` (satu panel per cara).", ""]

    (out / "tabel.md").write_text("\n".join(md), encoding="utf-8")
    print(f"Tersimpan di {out}: ringkasan.json, tabel.md, reliability.svg\n")
    print("\n".join(md[:40]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

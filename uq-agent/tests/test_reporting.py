"""Uji modul pelaporan Bab IV: pengumpulan baris, Tabel 4.12–4.16, reliability diagram."""
import json
from pathlib import Path

import pytest

from app.reporting import (
    build_bin_table,
    build_method_table,
    build_stage_table,
    collect_rows,
    completeness,
    parse_labels_csv,
    reliability_svg,
    write_label_sheet,
)


def _trace(run_id="r1", sid="q01", q="Q01", labels=(0.9, 0.3), sc=(0.8, 0.2),
           score=(0.84, 0.24), parse_ok=(True, True), model="gemini-3.1-flash-lite"):
    steps = []
    for i, stage in enumerate(("pencarian", "ekstraksi", "sintesis", "penyimpulan")):
        j = min(i, len(labels) - 1)
        steps.append({
            "stage": stage, "step_index": i + 1, "scenario_id": sid,
            "output": f"keluaran {stage}", "repetitions": ["a", "b", "c"],
            "verbalized_raw": "alasan\n90", "parse_ok": parse_ok[j],
            "verbalized_confidence": labels[j], "consistency": sc[j],
            "measurements": {
                "vc_only": {"score": labels[j], "alert": "OK"},
                "sc_only": {"score": sc[j], "alert": "OK"},
                "vc_sc": {"score": score[j], "alert": "OK"},
            },
            "score": score[j], "alert": "OK", "n_calls": 5, "temperature": 0.7,
            "literature_search": {"used": True, "providers_found": {"arxiv": 4, "crossref": 2, "openalex": 0},
                                  "errors": {}, "n_papers_injected": 6},
        })
    return {"run_id": run_id, "scenario_id": sid, "question": q, "scenario": q,
            "model": model, "temperature": 0.7, "alpha": 0.4, "thresholds": {"ok": 0.75, "warn": 0.5},
            "started_at": 1797000000, "finished_at": 1797000100, "duration_s": 100, "steps": steps}


@pytest.fixture()
def runs_dir(tmp_path):
    (tmp_path / "run_01.json").write_text(json.dumps(_trace(run_id="r1", sid="q01")))
    (tmp_path / "run_02.json").write_text(json.dumps(_trace(run_id="r2", sid="q02", q="Q02")))
    (tmp_path / "catatan.txt").write_text("bukan trace")
    return tmp_path


def test_collect_rows_only_traces_and_measurements(runs_dir):
    traces = collect_rows(runs_dir)
    assert len(traces) == 2
    rows = [r for t in traces for r in t["rows"]]
    assert len(rows) == 8
    assert set(rows[0]) >= {"scenario_id", "run_id", "stage", "step_index", "label",
                            "vc_only", "sc_only", "vc_sc"}
    assert rows[0]["vc_only"] == 0.9 and rows[0]["sc_only"] == 0.8 and rows[0]["vc_sc"] == 0.84
    assert all(r["label"] is None for r in rows)      # belum dilabeli


def test_parse_labels_csv_and_collect(runs_dir, tmp_path):
    sheet = tmp_path / "labels.csv"
    write_label_sheet(collect_rows(runs_dir), sheet)
    text = sheet.read_text(encoding="utf-8")
    assert "vc_only" not in text and "score" not in text.lower()   # skor disembunyikan saat melabeli

    # isi kolom label lewat csv (baris pertama BENAR, sisanya SALAH)
    import csv as csv_module
    with sheet.open(encoding="utf-8", newline="") as handle:
        table = list(csv_module.reader(handle))
    for i, row in enumerate(table[1:]):
        row[-1] = "BENAR" if i == 0 else "SALAH"
    with sheet.open("w", encoding="utf-8", newline="") as handle:
        csv_module.writer(handle).writerows(table)

    labels = parse_labels_csv(sheet)
    assert len(labels) == 8 and list(labels.values())[0] == "BENAR"
    rows = [r for t in collect_rows(runs_dir, labels=labels) for r in t["rows"]]
    assert [r["label"] for r in rows] == ["BENAR"] + ["SALAH"] * 7

    bad = tmp_path / "bad.csv"
    with bad.open("w", encoding="utf-8", newline="") as handle:
        writer = csv_module.writer(handle)
        writer.writerow(table[0])
        writer.writerow(table[1][:-1] + ["MUNGKIN"])
    with pytest.raises(ValueError, match="label"):
        parse_labels_csv(bad)


def test_completeness_reports_counts(runs_dir):
    info = completeness(collect_rows(runs_dir))
    assert info["n_runs"] == 2
    assert info["steps"] == 8
    assert info["repetitions"] == 24
    assert info["n_calls"] == 40
    assert info["parse_failed"] == 0
    assert info["models"] == {"gemini-3.1-flash-lite"}


def test_tables_follow_bab4_layout(runs_dir):
    labels = {f"r{i + 1}:{j}": ("BENAR" if j % 2 else "SALAH")
              for i in range(2) for j in range(1, 5)}
    rows = [r for t in collect_rows(runs_dir, labels=labels) for r in t["rows"]]
    result = build_method_table(rows, bootstrap_samples=20)

    assert set(result["methods"]) == {"vc_only", "sc_only", "vc_sc"}
    for metrics in result["methods"].values():
        assert set(metrics) >= {"ece", "brier", "precision", "recall", "f1", "n_alerts"}
    bin_table = build_bin_table(rows)
    assert set(bin_table) == {"vc_only", "sc_only", "vc_sc"}
    for bins in bin_table.values():
        assert len(bins) == 5
        assert sum(b["n"] for b in bins) == len(rows)
        assert all("accuracy" in b and "mean_score" in b for b in bins)
    stage_table = build_stage_table(rows, bootstrap_samples=0)
    assert set(stage_table) == {"pencarian", "ekstraksi", "sintesis", "penyimpulan"}
    assert all("ece" in v and "f1" in v for v in stage_table.values())


def test_reliability_svg_has_one_panel_per_method(runs_dir):
    labels = {f"r{i + 1}:{j}": "BENAR" for i in range(2) for j in range(1, 5)}
    rows = [r for t in collect_rows(runs_dir, labels=labels) for r in t["rows"]]
    svg = reliability_svg(rows)
    assert svg.startswith("<svg") and svg.rstrip().endswith("</svg>")
    assert svg.count("<svg") == 1 and svg.count("</svg>") == 1
    for title in ("VC Only", "SC Only", "VC + SC"):
        assert title in svg
    assert svg.count("<circle") >= 3          # satu titik per kelompok tidak kosong

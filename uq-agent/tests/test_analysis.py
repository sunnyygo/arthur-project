"""Analisis berpasangan tiga pengukuran pada langkah yang sama."""
import pytest

from app.analysis import compare_measurements


def test_compare_measurements_reports_calibration_and_alert_metrics():
    rows = [
        {"scenario_id": "a", "step_index": 1, "label": "BENAR",
         "vc_only": 0.9, "sc_only": 0.8, "vc_sc": 0.84},
        {"scenario_id": "a", "step_index": 2, "label": "SALAH",
         "vc_only": 0.8, "sc_only": 0.2, "vc_sc": 0.44},
        {"scenario_id": "b", "step_index": 1, "label": "BENAR",
         "vc_only": 0.7, "sc_only": 0.9, "vc_sc": 0.82},
        {"scenario_id": "b", "step_index": 2, "label": "SALAH",
         "vc_only": 0.3, "sc_only": 0.1, "vc_sc": 0.18},
        {"scenario_id": "c", "step_index": 1, "label": "BENAR",
         "vc_only": 0.9, "sc_only": 0.9, "vc_sc": 0.9},
    ]
    result = compare_measurements(rows, bootstrap_samples=50, seed=7)
    assert result["n_steps"] == 5
    assert result["n_scenarios"] == 3
    assert set(result["methods"]) == {"vc_only", "sc_only", "vc_sc"}
    for metrics in result["methods"].values():
        assert set(metrics) == {"ece", "brier", "precision", "recall", "f1", "n_alerts", "bins"}
        assert 0 <= metrics["ece"] <= 1
        assert 0 <= metrics["brier"] <= 1
    assert result["methods"]["vc_only"]["precision"] == pytest.approx(0.5)
    assert result["methods"]["vc_only"]["recall"] == pytest.approx(0.5)
    assert result["methods"]["vc_only"]["f1"] == pytest.approx(0.5)
    for method in ("sc_only", "vc_sc"):
        assert result["methods"][method]["precision"] == pytest.approx(1)
        assert result["methods"][method]["recall"] == pytest.approx(1)
        assert result["methods"][method]["f1"] == pytest.approx(1)
    assert set(result["bootstrap_95_ci"]["vc_sc"]) == {"ece", "brier", "precision", "recall", "f1"}
    for ci in result["bootstrap_95_ci"]["vc_sc"].values():
        assert len(ci) == 2 and ci[0] <= ci[1]
    paired = result["paired_differences"]["vc_only-vc_sc"]["f1"]
    assert paired["point"] == pytest.approx(-0.5)
    assert paired["conclusion"] == "right_better"
    assert len(paired["ci_95"]) == 2 and paired["ci_95"][0] <= paired["ci_95"][1]


def test_compare_measurements_groups_repeat_runs_by_scenario():
    rows = [
        {"scenario_id": "same-question", "run_id": "r1", "step_index": 1, "label": "BENAR",
         "vc_only": .9, "sc_only": .8, "vc_sc": .84},
        {"scenario_id": "same-question", "run_id": "r2", "step_index": 1, "label": "SALAH",
         "vc_only": .3, "sc_only": .2, "vc_sc": .8},
    ]
    result = compare_measurements(rows, bootstrap_samples=20, seed=7)
    assert result["n_steps"] == 2
    assert result["n_scenarios"] == 1
    assert result["statistical_inference"] is False
    assert any("beberapa run pada tugas yang sama" in warning for warning in result["warnings"])
    assert any("kurang dari 10" in warning for warning in result["warnings"])


def test_compare_measurements_rejects_duplicate_step_or_invalid_score():
    row = {"scenario_id": "a", "step_index": 1, "label": "BENAR",
           "vc_only": 0.2, "sc_only": 0.3, "vc_sc": 0.4}
    with pytest.raises(ValueError, match="unik"):
        compare_measurements([row, row], bootstrap_samples=0)
    bad = {**row, "vc_only": 1.1}
    with pytest.raises(ValueError, match="0..1"):
        compare_measurements([bad], bootstrap_samples=0)


def test_compare_measurements_counts_scores_exactly_on_bin_edges():
    """Skor tepat di batas kelompok (0,2/0,4/0,6/0,8) harus masuk satu kelompok."""
    scores = [0.0, 0.2, 0.4, 0.6, 0.8, 1.0]
    rows = [
        {"scenario_id": f"q{i}", "step_index": 1, "label": "BENAR",
         "vc_only": score, "sc_only": score, "vc_sc": score}
        for i, score in enumerate(scores)
    ]
    result = compare_measurements(rows, bootstrap_samples=0)
    bins = result["methods"]["vc_only"]["bins"]
    assert sum(b["n"] for b in bins) == len(scores), bins
    # kelompok pertama 0,0–0,2 memuat 0,0 dan 0,2; kelompok terakhir >0,8–1,0 memuat 0,8 dan 1,0
    assert bins[0]["n"] == 2 and bins[1]["n"] == 1 and bins[2]["n"] == 1
    assert bins[3]["n"] == 1 and bins[4]["n"] == 1
    # semua BENAR dengan skor rata-rata 0,5 -> ECE = |0,5 - 1| = 0,5
    assert result["methods"]["vc_only"]["ece"] == pytest.approx(0.5)


def test_compare_measurements_handles_no_positive_alerts_and_small_bins():
    rows = [{"scenario_id": "a", "step_index": 1, "label": "BENAR",
             "vc_only": 0.9, "sc_only": 0.9, "vc_sc": 0.9}]
    result = compare_measurements(rows, bootstrap_samples=0)
    assert result["methods"]["vc_only"]["precision"] is None
    assert result["methods"]["vc_only"]["recall"] is None
    assert result["methods"]["vc_only"]["f1"] is None

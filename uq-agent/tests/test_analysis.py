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
    ]
    result = compare_measurements(rows, bootstrap_samples=50, seed=7)
    assert result["n_steps"] == 4
    assert result["n_scenarios"] == 2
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


def test_compare_measurements_rejects_duplicate_step_or_invalid_score():
    row = {"scenario_id": "a", "step_index": 1, "label": "BENAR",
           "vc_only": 0.2, "sc_only": 0.3, "vc_sc": 0.4}
    with pytest.raises(ValueError, match="unik"):
        compare_measurements([row, row], bootstrap_samples=0)
    bad = {**row, "vc_only": 1.1}
    with pytest.raises(ValueError, match="0..1"):
        compare_measurements([bad], bootstrap_samples=0)


def test_compare_measurements_handles_no_positive_alerts_and_small_bins():
    rows = [{"scenario_id": "a", "step_index": 1, "label": "BENAR",
             "vc_only": 0.9, "sc_only": 0.9, "vc_sc": 0.9}]
    result = compare_measurements(rows, bootstrap_samples=0)
    assert result["methods"]["vc_only"]["precision"] is None
    assert result["methods"]["vc_only"]["recall"] is None
    assert result["methods"]["vc_only"]["f1"] is None

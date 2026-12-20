"""Tests API: jalankan skenario, list riwayat, detail run, health."""
import json
import pytest
from fastapi.testclient import TestClient
from app import main
from app.main import app


@pytest.fixture()
def client():
    return TestClient(app)


def test_health(client):
    r = client.get("/api/health")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"


def test_run_scenario_returns_trace_without_persistence(client):
    """v1.2: hasil riset disimpan di browser (localStorage), BUKAN di VPS."""
    r = client.post("/api/run", json={"scenario": "Apakah verbalized confidence bisa diandalkan?"})
    assert r.status_code == 200
    body = r.json()
    assert body["scenario"].startswith("Apakah")
    assert len(body["steps"]) == 4
    assert body["steps"][0]["stage"] == "pencarian"
    assert set(body["steps"][0]["measurements"]) == {"vc_only", "sc_only", "vc_sc"}
    assert client.post("/api/run", json={"scenario": "ulang", "scenario_id": "task-fixed"}).json()["scenario_id"] == "task-fixed"
    # v1.2: server tidak lagi punya penyimpanan (DATA_DIR dihapus dari main)
    assert not hasattr(main, "DATA_DIR")


def test_each_run_independent_scenario_id_without_caller_id(client):
    from app.engine import ResearchEngine, MockBackend
    question = "Apa hubungan X dengan Y?"
    engine = ResearchEngine(backend=MockBackend())
    first = engine.run_scenario(question, scenario_id=None)
    second = engine.run_scenario(question, scenario_id=None)
    assert first["run_id"] != second["run_id"]
    assert first["scenario_id"] == second["scenario_id"]


def test_list_runs_endpoint_removed(client):
    """v1.2: endpoint riwayat server dihapus — riwayat pindah ke localStorage."""
    client.post("/api/run", json={"scenario": "skenario A"})
    assert client.get("/api/runs").status_code == 404
    assert client.get("/api/runs/abc123").status_code == 404


def test_get_run_404(client):
    assert client.get("/api/runs/tidakada").status_code == 404


def test_empty_scenario_rejected(client):
    assert client.post("/api/run", json={"scenario": "  "}).status_code == 422


def test_compare_endpoint_returns_metrics_without_server_storage(client):
    payload = {"rows": [
        {"scenario_id": "a", "run_id": "run-a", "step_index": 1, "label": "BENAR", "vc_only": .9, "sc_only": .8, "vc_sc": .84},
        {"scenario_id": "a", "run_id": "run-b", "step_index": 1, "label": "SALAH", "vc_only": .3, "sc_only": .2, "vc_sc": .8},
    ], "bootstrap_samples": 20}
    response = client.post("/api/compare", json=payload)
    assert response.status_code == 200
    result = response.json()
    assert set(result["methods"]) == {"vc_only", "sc_only", "vc_sc"}
    assert result["bootstrap_unit"] == "scenario_id"
    assert result["statistical_inference"] is False
    assert result["warnings"]
    assert result["n_steps"] == 2
    assert result["n_scenarios"] == 1
    assert "vc_only-vc_sc" in result["paired_differences"]
    assert set(result["paired_differences"]["vc_only-vc_sc"]) == {"ece", "brier", "precision", "recall", "f1"}


def test_compare_endpoint_rejects_bad_rows(client):
    assert client.post("/api/compare", json={"rows": []}).status_code == 422


def test_index_serves_user_only_ui(client):
    response = client.get("/")
    assert response.status_code == 200
    html = response.text
    assert 'id="scenario"' in html
    assert "riwayat riset" not in html.lower()
    assert "ground_truth" not in html
    assert "Analisis 3 pengukuran" not in html
    assert "VC saja" not in html and "SC saja" not in html
    assert "Tetap verifikasi" in html


def test_research_page_and_api_require_basic_auth(client, monkeypatch):
    monkeypatch.setenv("UQ_RESEARCH_USER", "peneliti")
    monkeypatch.setenv("UQ_RESEARCH_PASSWORD", "test-secret")
    assert client.get("/penelitian").status_code == 401
    assert client.get("/penelitian", auth=("peneliti", "wrong")).status_code == 401
    page = client.get("/penelitian", auth=("peneliti", "test-secret"))
    assert page.status_code == 200
    assert "Analisis 3 pengukuran" in page.text
    assert client.post("/api/research/compare", json={"rows": []}).status_code == 401
    assert client.post("/api/research/compare", json={"rows": []}, auth=("peneliti", "test-secret")).status_code == 422


def test_private_research_routes_disabled_without_password(client, monkeypatch):
    monkeypatch.delenv("UQ_RESEARCH_USER", raising=False)
    monkeypatch.delenv("UQ_RESEARCH_PASSWORD", raising=False)
    assert client.get("/penelitian", auth=("peneliti", "anything")).status_code == 503


def test_public_run_response_does_not_expose_research_measurements(client, monkeypatch):
    from types import SimpleNamespace
    trace = {
        "run_id": "private-run", "scenario_id": "private-task", "scenario": "pertanyaan",
        "model": "private-model", "score": 0.8, "temperature": 0.7,
        "steps": [
            {"stage": "pencarian", "output": "Sumber: Paper A", "score": 0.9,
             "measurements": {"vc_only": {"score": .9}, "sc_only": {"score": .8}, "vc_sc": {"score": .84}},
             "repetitions": ["private repetition"], "verbalized_raw": "private VC raw"},
            {"stage": "penyimpulan", "output": "Kesimpulan", "score": .8,
             "measurements": {"vc_only": {"score": .9}, "sc_only": {"score": .8}, "vc_sc": {"score": .84}},
             "repetitions": ["private repetition"]},
        ],
    }
    monkeypatch.setattr(main, "resolve_backend", lambda: object())
    monkeypatch.setattr(main, "ResearchEngine", lambda backend: SimpleNamespace(run_scenario=lambda scenario, scenario_id=None: trace))
    response = client.post("/api/run", json={"scenario": "pertanyaan"})
    assert response.status_code == 200
    body = response.json()
    assert body["answer"] == "Kesimpulan"
    assert "run_id" not in body and "scenario_id" not in body and "model" not in body
    encoded = json.dumps(body)
    for secret_field in ("measurements", "verbalized_confidence", "repetitions", "private VC raw", "private-model", "private-run", "private-task"):
        assert secret_field not in encoded
    assert body["guidance"]


def test_public_comparison_api_is_not_available(client):
    assert client.post("/api/compare", json={"rows": []}).status_code == 404


def test_public_index_is_not_research_page(client):
    assert client.get("/").text != client.get("/penelitian", auth=("peneliti", "password")).text

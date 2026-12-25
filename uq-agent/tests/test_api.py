"""Tests API: endpoint publik (user) vs endpoint penelitian (privat)."""
import json
import pytest
from fastapi.testclient import TestClient
from app import main
from app.main import app

RESEARCH_AUTH = ("peneliti", "test-secret")


@pytest.fixture()
def client():
    return TestClient(app)


@pytest.fixture()
def research_env(monkeypatch):
    monkeypatch.setenv("UQ_RESEARCH_USER", RESEARCH_AUTH[0])
    monkeypatch.setenv("UQ_RESEARCH_PASSWORD", RESEARCH_AUTH[1])


def test_health(client):
    r = client.get("/api/health")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"


def test_public_run_returns_only_user_fields(client):
    r = client.post("/api/run", json={"scenario": "Apakah verbalized confidence bisa diandalkan?"})
    assert r.status_code == 200
    body = r.json()
    assert set(body) == {"answer", "confidence", "guidance", "sources", "ringkasan"}
    assert body["confidence"] in {"cukup yakin", "perlu dicek", "kurang yakin", "tidak diketahui"}
    assert body["guidance"]


def test_public_run_ringkasan_tanpa_medan_penelitian(client):
    """Ringkasan di halaman pengguna tidak boleh memuat angka mentah penelitian."""
    body = client.post("/api/run", json={"scenario": "Apa itu uji coba?"}).json()
    ringkas = body["ringkasan"]
    assert len(ringkas["tahap"]) == 4
    assert ringkas["keyakinan_akhir"] in {"cukup yakin", "perlu dicek", "kurang yakin", "tidak diketahui"}
    teks = json.dumps(ringkas)
    for terlarang in ("measurements", "vc_only", "sc_only", "repetitions",
                      "verbalized_raw", "consistency", "run_id", "scenario_id"):
        assert terlarang not in teks
    # nama model tidak ditampilkan ke pengguna (hanya untuk peneliti)
    assert ringkas["model"] == ""
    # sumber yang tampil harus sama dengan daftar sumber publik
    assert [s["judul"] for s in ringkas["sumber"]] == [s["title"] for s in body["sources"]]


def test_research_run_returns_full_trace_without_persistence(client, research_env):
    r = client.post("/api/research/run", json={"scenario": "Apakah verbalized confidence bisa diandalkan?"}, auth=RESEARCH_AUTH)
    assert r.status_code == 200
    body = r.json()
    assert body["scenario"].startswith("Apakah")
    assert len(body["steps"]) == 4
    assert body["steps"][0]["stage"] == "pencarian"
    assert set(body["steps"][0]["measurements"]) == {"vc_only", "sc_only", "vc_sc"}
    assert client.post(
        "/api/research/run", json={"scenario": "ulang", "scenario_id": "task-fixed"}, auth=RESEARCH_AUTH
    ).json()["scenario_id"] == "task-fixed"
    # v1.2: server tidak punya penyimpanan (DATA_DIR dihapus dari main)
    assert not hasattr(main, "DATA_DIR")


def test_research_run_requires_auth(client, research_env):
    assert client.post("/api/research/run", json={"scenario": "x"}).status_code == 401


def test_each_run_independent_scenario_id_without_caller_id():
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


def test_research_compare_returns_metrics_without_server_storage(client, research_env):
    payload = {"rows": [
        {"scenario_id": "a", "run_id": "run-a", "step_index": 1, "label": "BENAR", "vc_only": .9, "sc_only": .8, "vc_sc": .84},
        {"scenario_id": "a", "run_id": "run-b", "step_index": 1, "label": "SALAH", "vc_only": .3, "sc_only": .2, "vc_sc": .8},
    ], "bootstrap_samples": 20}
    response = client.post("/api/research/compare", json=payload, auth=RESEARCH_AUTH)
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


def test_research_compare_rejects_bad_rows(client, research_env):
    assert client.post("/api/research/compare", json={"rows": []}, auth=RESEARCH_AUTH).status_code == 422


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


def test_research_page_and_api_require_basic_auth(client, research_env):
    assert client.get("/penelitian").status_code == 401
    assert client.get("/penelitian", auth=("peneliti", "wrong")).status_code == 401
    page = client.get("/penelitian", auth=RESEARCH_AUTH)
    assert page.status_code == 200
    assert "Analisis 3 pengukuran" in page.text
    assert "/api/research/compare" in page.text
    assert "/api/research/run" in page.text
    assert client.post("/api/research/compare", json={"rows": []}).status_code == 401
    assert client.post("/api/research/compare", json={"rows": []}, auth=RESEARCH_AUTH).status_code == 422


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
    assert body["confidence"] == "cukup yakin"
    assert "run_id" not in body and "scenario_id" not in body and "model" not in body
    encoded = json.dumps(body)
    for secret_field in ("measurements", "verbalized_confidence", "repetitions", "private VC raw", "private-model", "private-run", "private-task"):
        assert secret_field not in encoded
    assert body["guidance"]


def test_public_sources_parsed_from_search_step():
    steps = [{"stage": "pencarian", "output": '```json\n[{"title":"Paper A","authors":["Ani"],"year":"2025","url":"https://x"}]\n```'}]
    sources = main._public_sources(steps)
    assert sources == [{"title": "Paper A", "url": "https://x", "authors": "Ani", "year": "2025"}]


def test_public_comparison_api_is_not_available(client):
    assert client.post("/api/compare", json={"rows": []}).status_code == 404


def test_public_index_is_not_research_page(client, research_env):
    assert client.get("/").text != client.get("/penelitian", auth=RESEARCH_AUTH).text


def test_model_failure_returns_clear_error_not_traceback(client, monkeypatch):
    """Tabel 4.18 no. 9: layanan model gagal -> pesan galat jelas, bukan 500 tanpa keterangan."""
    def boom(*args, **kwargs):
        raise RuntimeError("Server error '503 Service Unavailable'")

    monkeypatch.setattr(main, "ResearchEngine", lambda backend: type("E", (), {"run_scenario": boom})())
    response = client.post("/api/run", json={"scenario": "pertanyaan uji"})
    assert response.status_code == 502
    detail = response.json()["detail"]
    assert "model" in detail.lower() and "ulangi" in detail.lower()


def test_model_failure_returns_clear_error_on_research_route(client, research_env, monkeypatch):
    def boom(*args, **kwargs):
        raise RuntimeError("timeout")

    monkeypatch.setattr(main, "ResearchEngine", lambda backend: type("E", (), {"run_scenario": boom})())
    response = client.post("/api/research/run", json={"scenario": "pertanyaan uji"}, auth=RESEARCH_AUTH)
    assert response.status_code == 502
    assert "model" in response.json()["detail"].lower()

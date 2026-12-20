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


def test_index_contains_manual_labels_and_comparison_workflow(client):
    html = client.get("/").text
    assert "ground_truth" in html
    assert "compareMeasurements" in html
    assert "Analisis 3 pengukuran" in html
    assert "validateComparisonRows" in html
    assert "Paired ΔF1" in html
    assert "bootstrap per pertanyaan" in html
    assert "PERLU DICEK" in html
    assert "PRIORITAS DICEK" in html


def test_index_serves_light_chat_ui(client):
    r = client.get("/")
    assert r.status_code == 200
    assert "text/html" in r.headers["content-type"]
    html = r.text
    # light mode (bukan dark)
    assert 'data-theme="light"' in html
    # alur chat: bubble user + kartu agent + composer terpisah
    assert "msg-user" in html and "msg-agent" in html
    # sidebar riwayat terpisah dari area ketik
    assert "Riset Terbaru" in html
    # riwayat disimpan lokal di browser
    assert "localStorage" in html
    assert "VC saja" in html and "SC saja" in html and "VC + SC" in html
    assert "measurements" in html
    # v1.3: sidebar posisinya di KIRI (disebut eksplisit di komentar CSS)
    assert "sidebar kiri" in html
    # v1.3: UX interaktif — animasi kecil + penghormatan reduced-motion
    assert "@keyframes" in html
    assert "prefers-reduced-motion" in html
    # skeleton loader menggantikan spinner teks polos
    assert "skeleton" in html
    # transisi halus di elemen interaktif + feedback tekan
    assert ":active" in html
    assert "transition" in html
    # v1.3.1: tombol clear chat — konfirmasi via modal custom (v1.3.3, bukan confirm() bawaan)
    assert "hapusRiwayat" in html
    # v1.3.2: tombol tutup thread chat yang terbuka
    assert "tutupThread" in html
    # v1.3.2: jam pada bubble chat (user & agent)
    assert "msg-time" in html
    assert "jamSekarang" in html
    # v1.3.3: modal persetujuan custom di tengah halaman (bukan confirm() bawaan)
    assert "modal-overlay" in html
    assert "mintaPersetujuan" in html
    # v1.3.3: dedup — klik riset sama langsung fokus ke chat terbuka
    assert "klikRiset" in html
    assert "fokusThread" in html
    # v1.3.3: heading hero kembali saat tidak ada riset terbuka
    assert "pulihkanHero" in html
    # v1.3.4: keluaran agent user-friendly — JSON diparse jadi kartu sumber & daftar klaim
    assert "formatOutput" in html
    assert "parseJsonBlock" in html
    assert "src-card" in html
    # v1.3.5: ringkasan sumber literatur selalu tampil di kartu agent, lebih jelas
    assert "lit-box" in html and "Sumber literatur" in html and "src-num" in html
    # v1.3.6: scenario terpollusi grounding dibersihkan saat render + klaim tanpa nama sumber
    assert "bersihkanScenario" in html
    assert "claim-src" not in html
    # v1.3.7: parseJsonBlock nangkep JSON tanpa fence (raw array) — kasus query non-teknologi
    assert "JSON.parse(raw)" in html
    assert "claim-item" in html
    # v1.3.8: modal warna primer (teal), tombol riset setinggi textarea, penulis di bawah judul
    assert "btn-accent" in html and "align-self: stretch" in html
    assert "flex-direction: column" in html and "src-head" in html
    # v1.3.9: tombol modal kembali merah, box modal solid putih (--card gak ada), composer kecil
    assert 'class="btn-danger" id="modalYa"' in html
    assert "background: var(--panel); border-radius: 14px" in html
    assert "min-height: 42px" in html

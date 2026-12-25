"""Endpoint ringkasan trace: pengguna menerima .txt / .svg, bukan JSON."""
from __future__ import annotations

from fastapi.testclient import TestClient

from app.main import app

RESEARCH_AUTH = ("peneliti", "test-secret")

TRACE = {
    "question": "Pengaruh tulangan longitudinal bambu pada kolom",
    "model": "gemini-3.1-flash-lite",
    "duration_s": 72.4,
    "steps": [
        {"stage": "pencarian", "score": 0.9, "alert": "OK",
         "output": '```json\n[{"title": "Paper Bambu A", "authors": "Ani", '
                   '"year": 2022, "url": "http://contoh/a"}]\n```'},
        {"stage": "ekstraksi", "score": 0.6, "alert": "PERLU DICEK"},
        {"stage": "sintesis", "score": 0.55, "alert": "PERLU DICEK"},
        {"stage": "penyimpulan", "score": 0.4, "alert": "PRIORITAS DICEK"},
    ],
}


def _client() -> TestClient:
    return TestClient(app)


def test_unduh_teks_mengembalikan_txt_bukan_json():
    r = _client().post("/api/trace/text", json={"trace": TRACE})
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/plain")
    assert "attachment" in r.headers.get("content-disposition", "")
    assert r.text.startswith("CONFIDENCE TRACE")
    assert "Paper Bambu A" in r.text
    assert not r.text.lstrip().startswith("{")


def test_unduh_gambar_mengembalikan_svg():
    r = _client().post("/api/trace/image", json={"trace": TRACE})
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("image/svg+xml")
    assert "attachment" in r.headers.get("content-disposition", "")
    assert r.text.startswith("<svg")
    assert "Keyakinan akhir" in r.text


def test_unduh_tidak_membocorkan_medan_penelitian():
    """Ringkasan hanya memuat isi yang boleh dilihat pengguna."""
    teks = _client().post("/api/trace/text", json={"trace": TRACE}).text
    for terlarang in ("measurements", "vc_only", "sc_only", "consistency",
                      "verbalized_confidence", "scenario_id", "run_id"):
        assert terlarang not in teks


def test_trace_kosong_tetap_memberi_berkas():
    r = _client().post("/api/trace/text", json={"trace": {}})
    assert r.status_code == 200
    assert "CONFIDENCE TRACE" in r.text


def test_tanpa_trace_ditolak():
    r = _client().post("/api/trace/text", json={})
    assert r.status_code == 422


def test_trace_bukan_objek_ditolak():
    r = _client().post("/api/trace/text", json={"trace": [1, 2, 3]})
    assert r.status_code == 422


def test_trace_terlalu_besar_ditolak():
    """Endpoint publik tanpa auth: payload raksasa harus ditolak, bukan diproses."""
    gemuk = {"question": "x", "steps": [{"stage": "pencarian", "output": "A" * (6 * 1024 * 1024)}]}
    for jalur in ("/api/trace/text", "/api/trace/image"):
        r = _client().post(jalur, json={"trace": gemuk})
        assert r.status_code == 422, jalur  # ditolak validator, tidak diproses


def test_nama_berkas_tidak_bisa_diselundupkan():
    """`question` dari peramban tidak boleh jadi nama berkas mentah."""
    jahat = dict(TRACE, question="../../etc/passwd\r\nX-Evil: 1")
    r = _client().post("/api/trace/text", json={"trace": jahat})
    assert r.status_code == 200
    disposisi = r.headers["content-disposition"]
    assert "\n" not in disposisi and ".." not in disposisi.split("filename=")[-1]

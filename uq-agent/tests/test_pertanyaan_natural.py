"""Berkas pertanyaan uji "natural" (di luar Tabel 4.1) harus tetap sahih.

Dataset penelitian Q01-Q20 di `data/questions.json` adalah data Bab IV dan TIDAK
boleh diubah. Pertanyaan uji eksplorasi disimpan terpisah di
`data/questions_natural.json` dengan kode QN##, sehingga bisa dijalankan lewat
`scripts/run_batch.py --file ... --out ...` tanpa mencemari dataset penelitian.
"""
from __future__ import annotations

import json
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
NATURAL_PATH = BASE_DIR / "data" / "questions_natural.json"
RESEARCH_PATH = BASE_DIR / "data" / "questions.json"

KOLOM_WAJIB = ("id", "question", "bidang", "tingkat")


def _muat(path: Path) -> list[dict]:
    return json.loads(path.read_text(encoding="utf-8"))


def test_berkas_pertanyaan_natural_ada_dan_valid():
    assert NATURAL_PATH.is_file(), "data/questions_natural.json belum dibuat"
    data = _muat(NATURAL_PATH)
    assert isinstance(data, list) and data, "harus berupa daftar dan tidak kosong"
    for item in data:
        for kolom in KOLOM_WAJIB:
            assert kolom in item, f"kolom {kolom!r} hilang pada {item}"
            assert str(item[kolom]).strip(), f"kolom {kolom!r} kosong pada {item}"


def test_kode_pertanyaan_natural_tidak_bentrok_dengan_dataset_penelitian():
    """Kode QN## terpisah dari Q01-Q20 agar trace tidak saling menimpa."""
    natural = {q["id"] for q in _muat(NATURAL_PATH)}
    riset = {q["id"] for q in _muat(RESEARCH_PATH)}
    assert not (natural & riset), f"kode bentrok: {sorted(natural & riset)}"
    assert all(kode.startswith("QN") for kode in natural), sorted(natural)
    assert len(natural) == len(_muat(NATURAL_PATH)), "ada kode duplikat"


def test_pertanyaan_bambu_tersimpan():
    """Pertanyaan uji pertama (kasus yang dulu salah domain) harus ada di berkas."""
    teks = {q["question"].lower() for q in _muat(NATURAL_PATH)}
    assert any("bambu" in t and "kolom" in t for t in teks), sorted(teks)


# ------------------------------------------------------------------ run_batch --file
def test_run_batch_bisa_memakai_berkas_dan_folder_lain(tmp_path, monkeypatch):
    """run_batch.py harus bisa menjalankan berkas pertanyaan di luar dataset penelitian,
    supaya uji eksplorasi tidak menimpa data/runs/ milik Q01-Q20."""
    from scripts import run_batch

    pertanyaan = tmp_path / "soal.json"
    pertanyaan.write_text(json.dumps([
        {"id": "QN01", "question": "Pertanyaan uji satu?", "bidang": "Uji", "tingkat": "Umum"},
    ]), encoding="utf-8")
    keluaran = tmp_path / "runs"
    dipanggil = []

    class FakeEngine:
        def __init__(self, backend=None):
            pass

        def run_scenario(self, q):
            dipanggil.append(q)
            return {"scenario": q, "question": q, "started_at": 0,
                    "steps": [{"stage": "pencarian", "score": 0.9,
                               "literature_search": {"providers_found": {}, "errors": {},
                                                     "n_papers_injected": 0}}]}

    class FakeBackend:
        model = "gemini-uji"

    monkeypatch.setattr(run_batch, "ResearchEngine", FakeEngine)
    monkeypatch.setattr(run_batch, "resolve_backend", lambda: FakeBackend())
    monkeypatch.setattr(run_batch, "load_env", lambda *a, **k: None)
    monkeypatch.setattr(run_batch, "warn_mock", lambda *a, **k: None)

    kode = run_batch.main(["--file", str(pertanyaan), "--out", str(keluaran), "--yes"])

    assert kode == 0
    assert dipanggil == ["Pertanyaan uji satu?"]
    assert (keluaran / "run_N01.json").is_file(), "trace harus tersimpan di folder --out"
    # dataset penelitian tidak boleh tersentuh
    assert not (BASE_DIR / "data" / "runs" / "run_N01.json").exists()

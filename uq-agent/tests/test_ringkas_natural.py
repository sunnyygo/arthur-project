"""scripts/ringkas_natural.py: angka laporan dihitung ulang dari trace, tanpa model."""
from __future__ import annotations

import json
from pathlib import Path

from scripts import ringkas_natural


def _trace(nama: str, **lit) -> dict:
    pencarian = {"providers_found": lit.pop("providers_found", {}),
                 "errors": lit.pop("errors", {}),
                 "n_papers_injected": lit.pop("n_papers_injected", 0),
                 "unguided_search": lit.pop("unguided_search", False)}
    return {"scenario": nama, "question": nama,
            "steps": [
                {"stage": "pencarian", "score": 0.5, "literature_search": pencarian},
                {"stage": "ekstraksi", "score": 0.6},
                {"stage": "sintesis", "score": 0.9},
                {"stage": "penyimpulan", "score": 0.95},
            ]}


def test_ringkasan_menghitung_terarah_dan_paper(tmp_path):
    (tmp_path / "run_N01.json").write_text(json.dumps(_trace(
        "soal satu", providers_found={"arxiv": 0, "crossref": 3, "openalex": 0},
        n_papers_injected=3)), encoding="utf-8")
    (tmp_path / "run_N02.json").write_text(json.dumps(_trace(
        "soal dua", providers_found={"arxiv": 4}, n_papers_injected=0,
        unguided_search=True)), encoding="utf-8")

    traces = ringkas_natural.baca_trace(tmp_path)
    rows = [ringkas_natural.baris(t) for t in traces]
    angka = ringkas_natural.ringkasan(rows)

    assert angka["jumlah_pertanyaan"] == 2
    assert angka["pencarian_terarah"] == 1
    assert angka["pencarian_tak_terarah"] == 1
    assert angka["total_paper_dipakai"] == 3
    assert angka["rata_skor_per_tahap"]["sintesis"] == 0.9


def test_trace_rusak_dilewati_bukan_menggagalkan(tmp_path):
    (tmp_path / "run_N01.json").write_text(json.dumps(_trace("sah")), encoding="utf-8")
    (tmp_path / "run_N02.json").write_text("{bukan json", encoding="utf-8")
    assert len(ringkas_natural.baca_trace(tmp_path)) == 1


def test_tabel_markdown_memuat_penanda_tak_terarah(tmp_path):
    rows = [ringkas_natural.baris(_trace("a", unguided_search=True)),
            ringkas_natural.baris(_trace("b", providers_found={"crossref": 2},
                                         n_papers_injected=2))]
    md = ringkas_natural.tabel_markdown(rows)
    assert "**tidak**" in md and "ya" in md
    assert md.count("\n") == 3  # header + pemisah + 2 baris


def test_berkas_keluaran_dibuat(tmp_path, capsys):
    (tmp_path / "run_N01.json").write_text(json.dumps(_trace(
        "soal", providers_found={"crossref": 1}, n_papers_injected=1)), encoding="utf-8")
    assert ringkas_natural.main(["--out", str(tmp_path)]) == 0
    assert (tmp_path / "ringkasan.json").is_file()
    assert (tmp_path / "tabel.md").is_file()
    isi = json.loads((tmp_path / "ringkasan.json").read_text(encoding="utf-8"))
    assert isi["ringkasan"]["jumlah_pertanyaan"] == 1
    assert "soal" in capsys.readouterr().out


def test_folder_kosong_mengembalikan_kode_gagal(tmp_path):
    assert ringkas_natural.main(["--out", str(tmp_path)]) == 1

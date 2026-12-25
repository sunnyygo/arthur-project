"""scripts/label_kerja.py: lembar label bisa diarahkan ke folder trace mana pun."""
from __future__ import annotations

import csv
from pathlib import Path

from scripts import label_kerja


def _trace(nama: str) -> dict:
    keluaran = ('```json\n[{"title": "Paper A", "authors": "X", "year": 2024, '
                '"url": "http://contoh/a", "abstract": "isi"}]\n```')
    return {"run_id": nama, "scenario_id": "s", "question": nama, "scenario": nama,
            "steps": [{"stage": "pencarian", "step_index": 1, "output": keluaran,
                       "score": 0.9},
                      {"stage": "penyimpulan", "step_index": 2, "output": "jawaban",
                       "score": 0.8}]}


def test_arahkan_ke_folder_lain(tmp_path, monkeypatch):
    """Tanpa --out, lembar label selalu dari data/runs (dataset penelitian)."""
    runs = tmp_path / "runs_natural"
    runs.mkdir()
    (runs / "run_N01.json").write_text(__import__("json").dumps(_trace("soal natural")),
                                       encoding="utf-8")
    keluar = tmp_path / "label_natural.csv"

    kode = label_kerja.main(["--out", str(runs), "--csv", str(keluar)])
    assert kode == 0
    assert keluar.is_file()

    with keluar.open(encoding="utf-8-sig") as fh:
        baris = list(csv.DictReader(fh))
    assert baris, "lembar label tidak boleh kosong"
    assert {b["pertanyaan"] for b in baris} == {"soal natural"}
    assert "Paper A" in baris[0]["judul_sumber"]


def test_folder_kosong_mengembalikan_kode_gagal(tmp_path, capsys):
    kosong = tmp_path / "kosong"
    kosong.mkdir()
    kode = label_kerja.main(["--out", str(kosong), "--csv", str(tmp_path / "x.csv")])
    assert kode == 1
    assert "Tidak ada trace" in capsys.readouterr().err

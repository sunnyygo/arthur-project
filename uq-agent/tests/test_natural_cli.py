"""scripts/natural.py: jalur tetap agar pertanyaan apa pun memakai sistem terbaru."""
from __future__ import annotations

import json
from pathlib import Path

from scripts import natural


def _berkas(tmp_path: Path) -> Path:
    return tmp_path / "natural.json"


def test_tambah_memberi_kode_berurutan(tmp_path):
    p = _berkas(tmp_path)
    a = natural.tambah("Pertanyaan pertama?", path=p)
    b = natural.tambah("Pertanyaan kedua?", path=p)
    c = natural.tambah("Pertanyaan ketiga?", path=p)
    assert [a["id"], b["id"], c["id"]] == ["QN01", "QN02", "QN03"]


def test_pertanyaan_kembar_tidak_digandakan(tmp_path):
    p = _berkas(tmp_path)
    natural.tambah("Pengaruh  meditasi terhadap tidur?", path=p)
    ulang = natural.tambah("pengaruh meditasi terhadap tidur?", path=p)  # beda spasi & huruf
    assert ulang["id"] == "QN01"
    assert len(json.loads(p.read_text(encoding="utf-8"))) == 1


def test_tambah_pertanyaan_kosong_ditolak(tmp_path):
    import pytest
    with pytest.raises(ValueError):
        natural.tambah("   ", path=_berkas(tmp_path))


def test_kode_lanjut_dari_nomor_tertinggi(tmp_path):
    p = _berkas(tmp_path)
    natural.simpan([{"id": "QN07", "question": "a", "bidang": "x", "tingkat": "Natural"}], path=p)
    assert natural.tambah("pertanyaan baru?", path=p)["id"] == "QN08"


def test_perintah_tanpa_run_tetap_mengeksekusi(tmp_path, monkeypatch):
    """Menambah pertanyaan harus langsung dijalankan, bukan menggantung di berkas."""
    p = _berkas(tmp_path)
    folder = tmp_path / "runs"
    dipanggil = {}

    def fake_main(argv):
        dipanggil["argv"] = argv
        return 0

    monkeypatch.setattr(natural, "BERKAS", p)
    monkeypatch.setattr(natural, "FOLDER", folder)
    monkeypatch.setattr(natural.run_batch, "main", fake_main)

    kode = natural.main(["Bagaimana pengaruh pajak karbon terhadap harga BBM?"])

    assert kode == 0
    assert dipanggil["argv"][:2] == ["--file", str(p)]
    assert "--out" in dipanggil["argv"] and str(folder) in dipanggil["argv"]
    assert json.loads(p.read_text(encoding="utf-8"))[0]["id"] == "QN01"


def test_add_tidak_menjalankan_batch(tmp_path, monkeypatch):
    """--add hanya menyimpan. Bila ikut menjalankan batch, memasukkan beberapa
    pertanyaan berturut-turut mengeksekusi ulang semuanya dan menghabiskan kuota."""
    p = _berkas(tmp_path)
    monkeypatch.setattr(natural, "BERKAS", p)

    def boom(argv):
        raise AssertionError("--add tidak boleh menjalankan batch")

    monkeypatch.setattr(natural.run_batch, "main", boom)
    assert natural.main(["--add", "Pertanyaan yang cuma disimpan?"]) == 0
    assert json.loads(p.read_text(encoding="utf-8"))[0]["id"] == "QN01"


def test_list_tidak_menjalankan_apa_pun(tmp_path, monkeypatch, capsys):
    p = _berkas(tmp_path)
    natural.simpan([{"id": "QN01", "question": "Soal?", "bidang": "Uji", "tingkat": "Natural"}], path=p)
    monkeypatch.setattr(natural, "BERKAS", p)

    def boom(argv):
        raise AssertionError("--list tidak boleh menjalankan batch")

    monkeypatch.setattr(natural.run_batch, "main", boom)
    assert natural.main(["--list"]) == 0
    assert "QN01" in capsys.readouterr().out


def test_tidak_menyentuh_dataset_penelitian():
    """Berkas dan folder uji natural harus terpisah dari data penelitian."""
    assert natural.BERKAS.name == "questions_natural.json"
    assert natural.FOLDER.name == "runs_natural"
    assert natural.BERKAS.parent == natural.FOLDER.parent

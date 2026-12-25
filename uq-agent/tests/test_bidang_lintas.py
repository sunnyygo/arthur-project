"""Pengunci perilaku pencarian: 20 pertanyaan skripsi tidak boleh berubah.

User (Patasani): "samakan aja sama sistem dengan 20 pertanyaan, tapi diubah hanya pada
perluasan bidang, jangan cuma ai dan ml aja".

Maksudnya: mesinnya tetap sama (kamus + expander + fail-closed), yang kurang cuma
CAKUPAN bidang. Tes ini menjaga dua hal sekaligus:

1. Q01–Q20 (data Bab IV) menghasilkan istilah & query yang IDENTIK dengan sebelum
   perluasan. Kalau ini gagal, reproducibility skripsi rusak.
2. Pertanyaan di luar AI/ML mendapat istilah spesifik bidangnya, tidak jatuh ke
   istilah umum ("open-ended", "trend projection") yang menarik paper bidang lain.
"""

import json
import pathlib

import pytest

from app.search import arxiv_query, english_query_text, is_relevant, query_terms

AKAR = pathlib.Path(__file__).resolve().parents[1]
GOLDEN = AKAR / "tests" / "data" / "golden_terms_20.json"


def _soal(nama: str) -> dict[str, str]:
    isi = json.loads((AKAR / "data" / nama).read_text(encoding="utf-8"))
    return {it["id"]: it["question"] for it in isi}


def test_golden_20_pertanyaan_tersedia():
    assert GOLDEN.exists(), "berkas pengunci Q01-Q20 hilang"
    assert len(json.loads(GOLDEN.read_text())) == 20


@pytest.mark.parametrize("kode", [f"Q{i:02d}" for i in range(1, 21)])
def test_istilah_20_pertanyaan_tidak_berubah(kode: str):
    """Reproducibility Bab IV: istilah tiap pertanyaan harus sama persis."""
    golden = json.loads(GOLDEN.read_text(encoding="utf-8"))[kode]
    q = _soal("questions.json")[kode]
    assert sorted(query_terms(q)) == golden["terms"], f"{kode} berubah"
    assert arxiv_query(q) == golden["arxiv"], f"{kode} query arXiv berubah"
    assert english_query_text(q) == golden["eng"], f"{kode} query Inggris berubah"


# Pertanyaan natural: (pertanyaan, istilah bidang yang WAJIB muncul)
BIDANG_WAJIB = [
    ("Pengaruh Pendekatan Open-Ended terhadap Kemampuan Representasi Matematis "
     "dan Mathematical Habits of Mind",
     ["mathematical representation", "habits of mind"]),
    ("Pengaruh Lembar kerja elektronik terhadap literasi matematika",
     ["mathematical literacy", "electronic worksheet"]),
    ("Pengembangan Ronway Berdasarkan Metode Trend Projection dengan regresi",
     ["time series forecasting", "trend analysis"]),
    ("Penekanan pellet silika terhadap mikrostruktur plat panel keramik komposit",
     ["silica", "ceramic composite"]),
]


@pytest.mark.parametrize("pertanyaan,istilah", BIDANG_WAJIB)
def test_pertanyaan_lintas_bidang_dapat_istilah_spesifik(pertanyaan: str, istilah: list[str]):
    """Bidang selain AI/ML harus punya istilah domain sendiri, bukan istilah umum."""
    terms = query_terms(pertanyaan)
    for wajib in istilah:
        assert wajib in terms, f"'{wajib}' tidak ada di {sorted(terms)}"


def test_open_ended_tidak_jadi_istilah_dominan():
    """'open-ended' di arXiv mayoritas sistem evolusi, bukan pendidikan matematika.

    Query harus mengarah ke pendidikan, bukan menaruh open-ended sebagai istilah utama.
    """
    q = ("Pengaruh Pendekatan Open-Ended terhadap Kemampuan Representasi Matematis "
         "dan Mathematical Habits of Mind")
    terms = query_terms(q)
    assert "open-ended" not in terms or "mathematics education" in terms
    assert arxiv_query(q) != 'all:"Open-Ended" OR all:"representation"'


def test_paper_bidang_lain_tetap_ditolak():
    """Sumber yang topiknya beda harus tetap gugur, meski satu istilah cocok."""
    q = ("Pengaruh Pendekatan Open-Ended terhadap Kemampuan Representasi Matematis "
         "dan Mathematical Habits of Mind")
    terms = query_terms(q)
    paper_ai = {"title": "Self-Modifying Code in Open-Ended Evolutionary Systems",
                "abstract": "open-ended evolutionary systems and self-modifying code"}
    assert not is_relevant(paper_ai, terms), "paper sistem evolusi lolos"


def test_istilah_bidang_baru_tidak_dibuang_saringan():
    """Istilah yang sudah ditambahkan harus benar-benar meloloskan paper sebidang."""
    q = ("Pengaruh Lembar kerja elektronik terhadap literasi matematika")
    terms = query_terms(q)
    paper_benar = {"title": "Developing an Electronic Student Worksheet to Improve "
                            "Mathematical Literacy of Junior High School Students",
                   "abstract": "electronic worksheet mathematics education"}
    assert is_relevant(paper_benar, terms), f"paper sebidang ditolak, istilah={sorted(terms)}"

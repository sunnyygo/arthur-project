"""Pengunci prompt + saringan tahap pencarian: dilarang mengarang sumber.

Akar masalah (trace nyata di repo):
`_call_stage("pencarian", ...)` selalu meminta "kembalikan 3 sumber". Ketika hasil API
kosong atau semua tersaring, konteks hanya berisi pertanyaan -> model mengarang judul +
URL palsu:
  - "https://jurnal.teknik.ac.id/index.php/jti/article/view/112"   (run_N03)
  - "https://jurnal.unimed.ac.id/2022/index.php/jpm/article/view/12345" (run_N04)
Selain itu `format_for_prompt` menyuruh model menambah "maksimal 2 sumber lain", sehingga
paper yang tidak ada di hasil API ikut jadi sumber (mis. "Attention Is All You Need").
"""

import json
import re

from app.engine import prompt_stage, saring_sumber_palsu


KONTEKS_ADA_SUMBER = (
    "HASIL PENCARIAN LITERATUR (API akademik real-time):\n"
    "1. Judul uji (2020) — A. Penulis. arXiv. http://arxiv.org/abs/1802.03500v1\n"
)

KONTEKS_KOSONG = "Bagaimana pengaruh perubahan iklim terhadap hasil panen padi?"

KONTEKS_LENGKAP = (
    "HASIL PENCARIAN LITERATUR (API akademik real-time):\n"
    "1. A veracity preserving model for electricity load profiles (2018) — "
    "Yunyou Huang, Jianfeng Zhan. arXiv. http://arxiv.org/abs/1802.03500v1\n"
    "   ABSTRAK: Electricity users are the major players of the electric systems.\n"
    "\n\nPakai HANYA sumber di atas."
)


def test_prompt_tanpa_sumber_melarang_mengarang_dan_tidak_minta_3_sumber():
    teks = prompt_stage("pencarian", KONTEKS_KOSONG)
    assert re.search(r"jangan\s+mengarang", teks, re.IGNORECASE), teks
    assert not re.search(r"kembalikan\s+3\s+sumber", teks, re.IGNORECASE), teks
    # wajib boleh menjawab kosong supaya jujur, bukan mengarang
    assert "[]" in teks or "kosong" in teks.lower()


def test_prompt_dengan_sumber_menyuruh_salin_url_apa_adanya():
    teks = prompt_stage("pencarian", KONTEKS_ADA_SUMBER)
    assert re.search(r"jangan\s+mengarang", teks, re.IGNORECASE)
    assert "http://arxiv.org/abs/1802.03500v1" in teks


def test_saring_membuang_sumber_yang_urlnya_tidak_ada_di_hasil_api():
    keluaran = json.dumps([
        {"title": "Sumber asli", "url": "http://arxiv.org/abs/1802.03500v1"},
        {"title": "Sumber karangan", "url": "https://jurnal.teknik.ac.id/x/112"},
    ])
    hasil = json.loads(saring_sumber_palsu(keluaran, KONTEKS_ADA_SUMBER))
    judul = [p["title"] for p in hasil]
    assert judul == ["Sumber asli"], judul


def test_saring_masih_menerima_url_yang_dinormalkan_model():
    """Model kadang menulis ulang http->https atau menambah garis miring di akhir."""
    keluaran = json.dumps([
        {"title": "Sumber asli", "url": "https://arxiv.org/abs/1802.03500v1/"},
    ])
    hasil = json.loads(saring_sumber_palsu(keluaran, KONTEKS_ADA_SUMBER))
    assert [p["title"] for p in hasil] == ["Sumber asli"]


def test_saring_mempertahankan_keluaran_bila_bukan_json():
    teks = "Maaf, tidak ada sumber yang bisa dipastikan."
    assert saring_sumber_palsu(teks, KONTEKS_ADA_SUMBER) == teks


def test_kalau_model_menjawab_kosong_pakai_sumber_dari_hasil_api():
    """Model kadang menjawab [] walau hasil API ada. Sumber API tetap dipakai.

    Sumber dari API nyata dan bisa dibuka, jadi lebih baik daripada tahap pencarian
    kosong (yang membuat tahap ekstraksi kehilangan bahan).
    """
    hasil = json.loads(saring_sumber_palsu("[]", KONTEKS_LENGKAP))
    assert len(hasil) == 1
    assert hasil[0]["url"] == "http://arxiv.org/abs/1802.03500v1"
    assert hasil[0]["title"].startswith("A veracity preserving")


def test_sumber_dari_hasil_api_terurai_dengan_benar():
    """Penulis dan venue tidak boleh tercampur saat membaca ulang blok hasil API."""
    hasil = json.loads(saring_sumber_palsu("[]", KONTEKS_LENGKAP))
    assert hasil[0]["authors"] == ["Yunyou Huang", "Jianfeng Zhan"]
    assert hasil[0]["venue"] == "arXiv"
    assert hasil[0]["year"] == "2018"
    assert "Electricity users" in hasil[0]["abstract"]


def test_saring_tidak_menyentuh_apa_pun_bila_tidak_ada_sumber_disuntik():
    keluaran = json.dumps([{"title": "A", "url": "https://contoh.ac.id/1"}])
    assert saring_sumber_palsu(keluaran, KONTEKS_KOSONG) == keluaran

"""Pengunci anti-karangan sumber.

Keluhan user: "sumbernya jadi banyak yang salah dan tidak bisa dibuka".

Dua penyebab nyata ditemukan pada trace yang sudah ter-commit:
1. `format_for_prompt` MENYURUH model menambah "maksimal 2 sumber lain yang kamu
   ketahui pasti ada" -> judul yang tidak ada di hasil API (mis. "Attention Is All
   You Need" pada run_18) ikut masuk sebagai sumber.
2. Prompt tahap pencarian selalu meminta "kembalikan 3 sumber", termasuk ketika
   pencarian API kosong/gagal -> model mengarang judul + URL (mis. run_N03
   "jurnal.teknik.ac.id/.../112", run_N04 ".../view/12345").
"""

import re

import pytest

from app.search import format_for_prompt


PAPERS = [
    {
        "title": "A veracity preserving model for electricity load profiles",
        "authors": ["Yunyou Huang", "Jianfeng Zhan"],
        "year": "2018",
        "url": "http://arxiv.org/abs/1802.03500v1",
        "venue": "arXiv",
        "abstract": "Electricity users are the major players of the electric systems.",
    },
]


def test_format_for_prompt_tidak_menyuruh_menambah_sumber_lain():
    teks = format_for_prompt(PAPERS)
    assert "menambahkan" not in teks.lower(), (
        "prompt masih menyuruh model menambah sumber di luar hasil API: " + teks[-200:]
    )
    assert "sumber lain" not in teks.lower()


def test_format_for_prompt_menegaskan_hanya_pakai_hasil_api():
    teks = format_for_prompt(PAPERS)
    assert "HANYA" in teks or "hanya" in teks
    # larangan mengarang harus tertulis eksplisit
    assert re.search(r"jangan\s+mengarang", teks, re.IGNORECASE)


def test_format_for_prompt_memuat_url_asli_apa_adanya():
    teks = format_for_prompt(PAPERS)
    assert "http://arxiv.org/abs/1802.03500v1" in teks

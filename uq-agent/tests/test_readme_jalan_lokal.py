"""Penjaga dokumentasi: perintah di README harus benar-benar jalan.

Bug nyata yang dijaga di sini: `uvicorn app.main:app --reload` tanpa `--env-file`
membuat `/penelitian` selalu 503 karena app membaca os.environ, bukan berkas .env.
"""

import pathlib
import re

README = pathlib.Path(__file__).resolve().parents[1] / "README.md"


def _isi() -> str:
    return README.read_text(encoding="utf-8")


def test_perintah_uvicorn_memuat_env_file():
    """Setiap perintah uvicorn di README wajib menyertakan --env-file .env."""
    perintah = [b for b in re.findall(r"python -m uvicorn[^\n`]*", _isi())]
    assert perintah, "README harus memuat perintah uvicorn"
    for b in perintah:
        assert "--env-file" in b, f"perintah uvicorn tanpa --env-file: {b!r}"


def test_ada_peringatan_soal_env_tidak_terbaca():
    """README harus menjelaskan gejala 503 bila .env tidak dimuat."""
    isi = _isi()
    assert "503" in isi, "README harus menyebut gejala 503"
    assert "env-file" in isi.lower(), "README harus menyebut env-file"

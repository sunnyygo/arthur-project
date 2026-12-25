"""Ringkasan trace untuk pengguna: teks dan SVG, bukan JSON mentah."""
from __future__ import annotations

import json

from app.ringkasan_trace import gambar_trace, ringkas_trace, teks_trace


def _trace(**ubah) -> dict:
    langkah = [
        {"stage": "pencarian", "score": 0.9, "alert": "OK",
         "measurements": {"vc_sc": {"score": 0.9, "alert": "OK"}},
         "output": '```json\n[{"title": "Paper Bambu A", "authors": "Ani, Budi", '
                   '"year": 2022, "url": "http://contoh/a"}]\n```'},
        {"stage": "ekstraksi", "score": 0.6, "alert": "PERLU DICEK",
         "measurements": {"vc_sc": {"score": 0.6, "alert": "PERLU DICEK"}}},
        {"stage": "sintesis", "score": 0.55, "alert": "PERLU DICEK",
         "measurements": {"vc_sc": {"score": 0.55, "alert": "PERLU DICEK"}}},
        {"stage": "penyimpulan", "score": 0.4, "alert": "PRIORITAS DICEK",
         "measurements": {"vc_sc": {"score": 0.4, "alert": "PRIORITAS DICEK"}}},
    ]
    data = {"question": "Pengaruh tulangan longitudinal bambu pada kolom",
            "model": "gemini-3.1-flash-lite", "duration_s": 72.4567,
            "steps": langkah}
    data.update(ubah)
    return data


def test_teks_tanpa_baris_model_bila_tidak_dicatat():
    """Halaman pengguna menyembunyikan model; teks tidak boleh menulis "(tidak dicatat)"."""
    ringkas = ringkas_trace(_trace(), publik=True)
    assert ringkas["model"] == ""
    teks = teks_trace(ringkas)
    assert "Model" not in teks
    assert "tidak dicatat" not in teks


def test_gambar_membungkus_judul_panjang_tanpa_terpotong():
    """Judul panjang di gambar harus utuh (dibungkus), bukan dipotong "…"."""
    judul = ("Longitudinal compression constitutive model of original bamboo "
             "and buckling simulation of bamboo column under axial load")
    trace = _trace()
    trace["steps"][0]["output"] = json.dumps([{"title": judul, "authors": "Zhou", "year": "2022"}])
    svg = gambar_trace(trace)
    assert "…" not in svg
    for kata in judul.split():
        assert kata in svg, kata


def _trace_penuh() -> dict:
    """Trace lengkap: tiap tahap punya keluaran nyata (JSON untuk pencarian/ekstraksi)."""
    ekstraksi = [{"claim": "Kolom beton bertulang bambu cocok untuk perumahan biaya rendah.",
                  "source_title": "Experimental study on bamboo-reinforced concrete columns",
                  "quote": "bamboo-reinforced concrete columns can be used in low-cost housing"}]
    return {"question": "Pengaruh tulangan longitudinal bambu pada kolom",
            "model": "gemini-3.1-flash-lite", "duration_s": 72.4,
            "steps": [
                {"stage": "pencarian", "score": 0.9, "alert": "OK",
                 "output": "```json\n" + json.dumps(
                     [{"title": "Paper Bambu A", "authors": "Ani, Budi", "year": 2022,
                       "url": "http://contoh/a"}]) + "\n```"},
                {"stage": "ekstraksi", "score": 0.6, "alert": "PERLU DICEK",
                 "output": "```json\n" + json.dumps(ekstraksi) + "\n```"},
                {"stage": "sintesis", "score": 0.55, "alert": "PERLU DICEK",
                 "output": "Bambu meningkatkan kapasitas beban kolom.\nKinerjanya bergantung perlakuan."},
                {"stage": "penyimpulan", "score": 0.4, "alert": "PRIORITAS DICEK",
                 "output": "Bambu layak sebagai alternatif tulangan pada elemen non-kritis."},
            ]}


def test_ringkasan_memuat_isi_setiap_tahap():
    """Unduhan harus berisi hasil tiap tahap, bukan cuma label keyakinan."""
    r = ringkas_trace(_trace_penuh())
    isi = {t["nama"]: t["isi"] for t in r["tahap"]}
    assert set(isi) == {"Pencarian sumber", "Ekstraksi informasi", "Sintesis", "Penyimpulan"}
    assert any("Paper Bambu A" in b for b in isi["Pencarian sumber"])
    assert any("perumahan biaya rendah" in b for b in isi["Ekstraksi informasi"])
    assert any("kapasitas beban kolom" in b for b in isi["Sintesis"])
    assert any("elemen non-kritis" in b for b in isi["Penyimpulan"])
    # isi harus teks bersih, bukan JSON mentah
    gabung = " ".join(b for v in isi.values() for b in v)
    assert "```" not in gabung and "{" not in gabung and "claim" not in gabung


def test_teks_memuat_isi_tiap_tahap():
    teks = teks_trace(_trace_penuh())
    assert "Paper Bambu A" in teks
    assert "perumahan biaya rendah" in teks
    assert "kapasitas beban kolom" in teks
    assert "elemen non-kritis" in teks
    assert "```" not in teks


def test_gambar_memuat_isi_tiap_tahap():
    svg = gambar_trace(_trace_penuh())
    assert "Paper Bambu A" in svg
    assert "perumahan biaya rendah" in svg
    assert "kapasitas beban kolom" in svg
    assert "```" not in svg


def test_isi_kosong_tidak_menggagalkan_unduhan():
    """Tahap tanpa keluaran tetap tampil dengan keterangan, bukan crash."""
    trace = {"question": "q", "steps": [{"stage": "sintesis", "score": 0.9, "output": ""}]}
    r = ringkas_trace(trace)
    assert r["tahap"][0]["isi"] == []
    assert "(tidak ada keluaran" in teks_trace(trace)


def test_gambar_isi_bernomor_pakai_indent_menggantung():
    """Baris lanjutan item bernomor harus sejajar isinya, bukan menempel di nomor."""
    ekstraksi = [{"claim": "Kolom beton bertulang bambu cocok untuk perumahan berbiaya "
                           "rendah di daerah pedesaan tropis", "source_title": "Paper X"}]
    svg = gambar_trace({"question": "q",
                        "steps": [{"stage": "ekstraksi", "output": json.dumps(ekstraksi),
                                   "score": 0.9}]})
    # baris pertama item ada di x=52, baris lanjutannya di x yang lebih dalam
    assert '<text x="52"' in svg
    assert '<text x="72"' in svg, svg


def test_ringkas_trace_idempoten():
    """Ringkasan yang sudah jadi boleh diringkas ulang tanpa berubah.

    Endpoint unduh menerima dua bentuk: trace penuh (dari /penelitian) dan
    ringkasan (dari halaman pengguna), jadi fungsinya harus idempoten.
    """
    sekali = ringkas_trace(_trace())
    dua_kali = ringkas_trace(sekali)
    assert dua_kali == sekali


def test_ringkasan_tidak_memuat_medan_penelitian():
    r = ringkas_trace(_trace())
    teks = json.dumps(r)
    for terlarang in ("measurements", "vc_only", "sc_only", "repetitions",
                      "verbalized_raw", "consistency", "run_id", "scenario_id"):
        assert terlarang not in teks


def test_ringkasan_memakai_skor_gabungan_dan_teks_ramah():
    r = ringkas_trace(_trace())
    assert [t["nama"] for t in r["tahap"]] == [
        "Pencarian sumber", "Ekstraksi informasi", "Sintesis", "Penyimpulan"]
    assert [t["label"] for t in r["tahap"]] == [
        "cukup yakin", "perlu dicek", "perlu dicek", "kurang yakin"]
    assert r["keyakinan_akhir"] == "kurang yakin"
    assert r["durasi_detik"] == 72.4567


def test_sumber_terbaca_dari_keluaran_pencarian():
    r = ringkas_trace(_trace())
    assert r["sumber"] == [{"judul": "Paper Bambu A", "url": "http://contoh/a",
                            "penulis": "Ani, Budi", "tahun": "2022"}]


def test_trace_tanpa_measurements_tetap_terbaca():
    """Trace lama hanya punya `score`; jangan sampai gagal. Skor 0.66 -> perlu dicek."""
    trace = {"question": "q", "steps": [{"stage": "penyimpulan", "score": 0.66,
                                         "alert": "PERLU DICEK"}]}
    r = ringkas_trace(trace)
    assert r["keyakinan_akhir"] == "perlu dicek"
    assert r["sumber"] == []


def test_teks_tidak_memuat_json_mentah():
    teks = teks_trace(_trace())
    assert "```" not in teks and "{" not in teks
    assert "CONFIDENCE TRACE" in teks
    assert "Pengaruh tulangan longitudinal bambu pada kolom" in teks
    assert "Paper Bambu A" in teks
    assert "TAUTAN SUMBER" in teks and "http://contoh/a" in teks
    assert "kurang yakin" in teks
    # angka skor mentah tidak ditampilkan
    assert "0.4" not in teks and "0.55" not in teks


def test_teks_kosong_tetap_terbaca():
    teks = teks_trace({})
    assert "CONFIDENCE TRACE" in teks
    assert "(kosong)" in teks  # pertanyaan kosong tetap ditandai, bukan crash
    assert "Keyakinan akhir" in teks
    assert "TIDAK DIKETAHUI" in teks.upper()


def test_gambar_svg_valid_dan_tanpa_json():
    svg = gambar_trace(_trace())
    assert svg.startswith("<svg") and svg.rstrip().endswith("</svg>")
    assert "Paper Bambu A" in svg
    assert "Keyakinan akhir: kurang yakin" in svg
    assert "```" not in svg and "{" not in svg
    assert svg.count("<text") >= 6


def test_gambar_aman_dari_karakter_khusus():
    svg = gambar_trace({"question": "A & B <script>alert(1)</script>",
                        "steps": [{"stage": "penyimpulan", "score": 0.9}]})
    assert "<script>" not in svg
    assert "&amp;" in svg and "&lt;script&gt;" in svg


def test_sumber_banyak_tampil_semua_tanpa_dipotong():
    """Unduhan untuk laporan: jangan ada sumber yang disembunyikan."""
    langkah = [{"stage": "pencarian", "output": json.dumps(
        [{"title": f"Paper {i}", "year": 2020, "url": f"http://x/{i}"} for i in range(9)])},
        {"stage": "penyimpulan", "score": 0.8}]
    svg = gambar_trace({"question": "q", "steps": langkah})
    teks = teks_trace({"question": "q", "steps": langkah})
    for i in range(9):
        assert f"Paper {i}" in svg, i
        assert f"Paper {i}" in teks, i
    assert "sumber lain" not in svg
    # semua URL ikut tercatat di versi teks, dengan penanda nomor yang sama
    for i in range(9):
        assert f"{i + 1}. http://x/{i}" in teks


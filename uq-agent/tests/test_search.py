"""Unit test untuk app/search.py (pencarian literatur real-time).

Provider eksternal di-mock (tidak ada network) — yang diuji logika:
parsing, dedup, filter sitasi, fallback, dan ketahanan terhadap error.
Pengujian API asli ada di test_search_live.py (ditandai, jalan manual).
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.search import (  # noqa: E402
    _dedup,
    format_for_prompt,
    search_literature,
)


# -----------------------------------------------------------------_dedup
class TestDedup:
    def test_hapus_duplicat_judul_sama(self):
        papers = [
            {"title": "A Survey on LLM Agents", "year": "2024", "authors": [], "url": "u1"},
            {"title": "A Survey on LLM Agents", "year": "2024", "authors": [], "url": "u2"},
        ]
        assert len(_dedup(papers)) == 1

    def test_judul_beda_tetap_dua(self):
        papers = [
            {"title": "Paper A", "year": "2024", "authors": [], "url": "u1"},
            {"title": "Paper B", "year": "2023", "authors": [], "url": "u2"},
        ]
        assert len(_dedup(papers)) == 2

    def test_judul_kosong_dibuang(self):
        papers = [{"title": "", "year": "", "authors": [], "url": "u"}]
        assert _dedup(papers) == []


# ------------------------------------------------------------format prompt
class TestFormatForPrompt:
    def test_kosong_menghasilkan_string_kosong(self):
        assert format_for_prompt([]) == ""

    def test_format_memuat_judul_url_dan_sitasi(self):
        papers = [{
            "title": "Survey Agen", "year": "2024", "authors": ["Ani", "Budi"],
            "url": "https://doi.org/10.1/x", "venue": "Jurnal AI", "cited_by": 42,
        }]
        teks = format_for_prompt(papers)
        assert "Survey Agen" in teks
        assert "https://doi.org/10.1/x" in teks
        assert "42" in teks
        assert "Ani" in teks

    def test_limit_bekerja(self):
        papers = [
            {"title": f"P{i}", "year": "2024", "authors": [], "url": f"u{i}"}
            for i in range(10)
        ]
        teks = format_for_prompt(papers, limit=3)
        baris_entri = [ln for ln in teks.splitlines() if ln[:2].rstrip(".").isdigit()]
        assert len(baris_entri) == 3

    def test_abstrak_disertakan_kalau_ada(self):
        papers = [{
            "title": "Grounded Extraction", "year": "2024", "authors": ["A B"],
            "url": "u", "abstract": "Agents plan before they act in unknown domains.",
        }]
        teks = format_for_prompt(papers)
        assert "ABSTRAK:" in teks
        assert "Agents plan before they act" in teks

    def test_tanpa_abstrak_tidak_muncul_baris_kosong(self):
        papers = [{"title": "No Abs", "year": "2024", "authors": [], "url": "u"}]
        teks = format_for_prompt(papers)
        assert "ABSTRAK:" not in teks

    def test_openalex_inverted_index_direkonstruksi(self):
        from app.search import _abstract_openalex
        inv = {"Agents": [0], "plan": [1], "ahead": [2]}
        assert _abstract_openalex(inv) == "Agents plan ahead"
        assert _abstract_openalex(None) == ""
        assert _abstract_openalex({}) == ""

    def test_pilihan_campur_penyedia_dan_utamakan_abstrak(self):
        """arXiv 4 + Crossref 4 + OpenAlex 4: tiap penyedia tetap kebagian slot."""
        papers = (
            [{"title": f"Arxiv {i}", "year": "2024", "authors": [], "url": f"a{i}",
              "abstract": "abstrak arxiv " + "x" * 20} for i in range(4)]
            + [{"title": f"Crossref {i}", "year": "2024", "authors": [], "url": f"c{i}"} for i in range(4)]
            + [{"title": f"OpenAlex {i}", "year": "2024", "authors": [], "url": f"o{i}",
                "abstract": "abstrak openalex " + "y" * 20} for i in range(4)]
        )
        teks = format_for_prompt(papers, limit=8)
        assert "OpenAlex 0" in teks and "OpenAlex 3" in teks   # OpenAlex tidak tersisih
        assert "Crossref 3" not in teks                        # Crossref tanpa abstrak kalah prioritas
        assert "Arxiv 0" in teks
        baris_entri = [ln for ln in teks.splitlines() if ln[:2].rstrip(".").isdigit()]
        assert len(baris_entri) == 8

    def test_sumber_berabstrak_diutamakan_bila_slot_kurang(self):
        papers = [
            {"title": "Tanpa Abstrak", "year": "2024", "authors": [], "url": "n1"},
            {"title": "Dengan Abstrak", "year": "2024", "authors": [], "url": "y1",
             "abstract": "isi abstrak yang cukup panjang"},
        ]
        teks = format_for_prompt(papers, limit=1)
        assert "Dengan Abstrak" in teks and "Tanpa Abstrak" not in teks


# ------------------------------------------------------- relevansi sumber
class TestQueryTerms:
    """A: kamus topik dua bahasa — pertanyaan Indonesia -> istilah Inggris."""

    def test_istilah_diambil_dari_kamus(self):
        from app.search import query_terms
        terms = query_terms("Bagaimana kalibrasi verbalized confidence pada model bahasa besar?")
        # padanan Inggris (untuk sumber internasional) ...
        assert "confidence" in terms
        assert "calibration" in terms
        assert "language model" in terms
        # ... dan frasa teknis utuh, bukan potongan kata
        assert "verbalized confidence" in terms

    def test_padanan_indonesia_ikut_diambil(self):
        """Sumber berbahasa Indonesia (Crossref/OpenAlex) harus tetap lolos saringan."""
        from app.search import query_terms
        terms = query_terms("Bagaimana pengaruh gamifikasi terhadap motivasi belajar siswa sekolah menengah?")
        assert "gamifikasi" in terms and "motivasi belajar" in terms
        assert "gamification" in terms and "students" in terms

    def test_istilah_teknis_latin_ikut_diambil(self):
        from app.search import query_terms
        terms = query_terms("Bagaimana MobileNetV3 dibandingkan MobileNetV2?")
        assert "mobilenetv3" in terms and "mobilenetv2" in terms

    def test_kata_indonesia_umum_tidak_jadi_istilah(self):
        """Kata fungsi bahasa Indonesia tidak boleh dianggap istilah topik."""
        from app.search import query_terms
        terms = query_terms("Bagaimana pengaruh dan apakah bisa diandalkan?")
        assert "bagaimana" not in terms and "pengaruh" not in terms and "bisa" not in terms


class TestRelevanceFilter:
    """A: buang sumber yang tidak menyentuh topik sebelum masuk prompt."""

    def test_frasa_cocok_satu_kali_cukup(self):
        from app.search import is_relevant
        terms = {"temperature scaling", "calibration"}
        paper = {"title": "Temperature Scaling Is Not Enough: Calibration Gaps", "abstract": ""}
        assert is_relevant(paper, terms) is True

    def test_kata_umum_tunggal_tidak_cukup(self):
        """'temperature-quenched 2D superfluids' bukan soal temperature scaling."""
        from app.search import is_relevant
        terms = {"temperature scaling", "calibration", "neural network"}
        paper = {"title": "Fundamental connection between temperature-quenched 2D superfluids",
                 "abstract": "quantum turbulence in two dimensions"}
        assert is_relevant(paper, terms) is False

    def test_dua_kata_distingtif_cukup(self):
        from app.search import is_relevant
        # dua kata spesifik (bukan GENERIC_TERMS), masing-masing 1x, cukup bersama
        terms = {"gamification", "motivation", "students"}
        paper = {"title": "Gamification and Student Motivation in Classrooms", "abstract": ""}
        assert is_relevant(paper, terms) is True

    def test_satu_kata_distingtif_belum_cukup(self):
        from app.search import is_relevant
        terms = {"gamification", "motivation", "students"}
        paper = {"title": "Motivation in Physical Education", "abstract": ""}
        assert is_relevant(paper, terms) is False

    def test_filter_mengembalikan_yang_dibuang(self):
        from app.search import filter_relevant
        terms = {"temperature scaling"}
        papers = [
            {"title": "Temperature Scaling for Calibration", "abstract": "ok"},
            {"title": "Integer points in dilates of polytopes", "abstract": "math"},
            {"title": "Coarse-Grained Finite-Temperature Theory", "abstract": "physics"},
        ]
        kept, dropped = filter_relevant(papers, terms)
        assert [p["title"] for p in kept] == ["Temperature Scaling for Calibration"]
        assert len(dropped) == 2

    def test_tanpa_istilah_tidak_menyaring(self):
        from app.search import filter_relevant
        papers = [{"title": "Apa saja", "abstract": ""}]
        kept, dropped = filter_relevant(papers, set())
        assert kept == papers and dropped == []

    def test_sumber_indonesia_tetap_lolos(self):
        """Q19: artikel berbahasa Indonesia relevan tidak boleh ikut terbuang."""
        from app.search import filter_relevant, query_terms
        terms = query_terms("Bagaimana pengaruh gamifikasi terhadap motivasi belajar siswa sekolah menengah?")
        papers = [
            {"title": "PENGARUH GAMIFIKASI DALAM PEMBELAJARAN ONLINE TERHADAP MOTIVASI BELAJAR SISWA", "abstract": ""},
            {"title": "Partition function of 1-, 2-, and 3-D monatomic ideal gas", "abstract": ""},
            {"title": "Pengaruh Perangkat Server Terhadap Kualitas Pengontrolan Jarak Jauh", "abstract": ""},
        ]
        kept, dropped = filter_relevant(papers, terms)
        assert [p["title"][:14] for p in kept] == ["PENGARUH GAMIF"]
        assert len(dropped) == 2


class TestArxivQuery:
    """B: arXiv diberi query Inggris, karena arXiv nyaris tanpa artikel Indonesia."""

    def test_query_indonesia_jadi_inggris(self):
        from app.search import arxiv_query
        q = arxiv_query("Bagaimana kalibrasi model bahasa besar dibandingkan probabilitas token?")
        assert q.startswith("all:") and "Bagaimana" not in q

    def test_istilah_spesifik_diutamakan_daripada_umum(self):
        """Bug: 'language model' terlalu umum -> semua pertanyaan AI dapat hasil yang sama."""
        from app.search import arxiv_query
        q = arxiv_query("Bagaimana pengaruh retrieval-augmented generation terhadap tingkat halusinasi model bahasa besar?")
        assert "hallucination" in q
        assert "language model" not in q

    def test_kata_spesifik_tunggal_tidak_dibuang(self):
        from app.search import arxiv_query
        q = arxiv_query("Apakah temperature scaling memperbaiki kalibrasi jaringan saraf?")
        assert "temperature scaling" in q

    def test_dua_pertanyaan_berbeda_tidak_kembar(self):
        from app.search import arxiv_query
        q02 = arxiv_query("Bagaimana pengaruh retrieval-augmented generation terhadap tingkat halusinasi model bahasa besar?")
        q12 = arxiv_query("Bagaimana kalibrasi verbalized confidence pada model bahasa besar dibandingkan dengan probabilitas token?")
        assert q02 != q12

    def test_maksimal_dua_istilah(self):
        from app.search import arxiv_query
        q = arxiv_query("Bagaimana kalibrasi verbalized confidence pada model bahasa besar?")
        # satu frasa, atau dua frasa yang digabung OR
        assert q.count(" OR ") <= 1 and q.count(" AND ") == 0

    def test_huruf_asli_istilah_teknis_dipertahankan(self):
        """arXiv peka huruf besar/kecil: 'MobileNetV3' ada, 'mobilenetv3' nol hasil."""
        from app.search import arxiv_query
        q = arxiv_query("Bagaimana MobileNetV3 dibandingkan MobileNetV2?")
        assert "MobileNetV3" in q and "MobileNetV2" in q
        assert "mobilenetv3" not in q

    def test_dua_istilah_digabung_or_bukan_and(self):
        """AND terlalu ketat: MobileNetV3 dan MobileNetV2 hampir tak disebut bersama."""
        from app.search import arxiv_query
        q = arxiv_query("Bagaimana MobileNetV3 dibandingkan MobileNetV2?")
        assert "MobileNetV2" in q and "MobileNetV3" in q
        assert " OR " in q and " AND " not in q

    def test_dua_pertanyaan_energi_tidak_kembar(self):
        """Q07 (panel surya) vs Q09 (kendaraan listrik) tidak boleh dapat query sama."""
        from app.search import arxiv_query
        q07 = arxiv_query("Apakah pemasangan panel surya atap menurunkan emisi karbon rumah tangga?")
        q09 = arxiv_query("Bagaimana emisi karbon kendaraan listrik sepanjang siklus hidupnya dibandingkan kendaraan berbahan bakar bensin?")
        assert q07 != q09

    def test_semua_pertanyaan_dapat_query_berbeda(self):
        """Regresi: dulu semua pertanyaan AI jatuh ke query kembar 'language model'."""
        import json
        from pathlib import Path
        from app.search import arxiv_query
        path = Path(__file__).resolve().parent.parent / "data" / "questions.json"
        questions = json.loads(path.read_text(encoding="utf-8"))
        queries = [arxiv_query(q["question"]) for q in questions]
        duplicates = {q for q in queries if queries.count(q) > 1}
        assert not duplicates, f"query kembar: {duplicates}"

    def test_pertanyaan_indonesia_murni_kembali_ke_query_asli(self):
        """Tanpa istilah teknis latin & tanpa padanan kamus: jangan mengarang query."""
        from app.search import arxiv_query
        q = "Bagaimana pengaruh tersebut terhadap sesuatu yang baru?"
        assert arxiv_query(q) == q


class TestArxivRequest:
    """Bug: `search_arxiv` menambah 'all:' dan membuang kutip -> 'all:all:...' = nol hasil."""

    def test_query_siap_pakai_tidak_digandakan(self, monkeypatch):
        import app.search as s
        captured = {}

        class Resp:
            text = "<feed xmlns='http://www.w3.org/2005/Atom'></feed>"

            def raise_for_status(self):
                pass

        class Client:
            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

            def get(self, url):
                captured["url"] = url
                return Resp()

        monkeypatch.setattr(s, "_client", lambda: Client())
        s.search_arxiv('all:"language model" AND all:"calibration"')
        url = captured["url"]
        assert "all:all:" not in url
        assert url.count("search_query=") == 1
        assert "%22language%20model%22" in url or '"language model"' in url

    def test_query_biasa_tetap_diberi_all(self, monkeypatch):
        import app.search as s
        captured = {}

        class Resp:
            text = "<feed xmlns='http://www.w3.org/2005/Atom'></feed>"

            def raise_for_status(self):
                pass

        class Client:
            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

            def get(self, url):
                captured["url"] = url
                return Resp()

        monkeypatch.setattr(s, "_client", lambda: Client())
        s.search_arxiv("gamification")
        assert "all:gamification" in captured["url"]


class TestSearchLiteratureRelevance:
    def test_penyedia_menyimpan_hitungan_mentah_dan_tersaring(self, monkeypatch):
        import app.search as s
        monkeypatch.setattr(s, "search_arxiv", lambda q, m: [
            {"title": "Temperature Scaling for Calibration", "abstract": "x", "authors": [], "url": "a"},
            {"title": "Integer points in dilates of polytopes", "abstract": "", "authors": [], "url": "b"},
        ])
        monkeypatch.setattr(s, "search_crossref", lambda q, m: [])
        monkeypatch.setattr(s, "search_openalex", lambda q, m: [])
        r = s.search_literature("Apakah temperature scaling memperbaiki kalibrasi?")
        assert r["providers_found"]["arxiv"] == 1          # setelah saring
        assert r["providers_raw"]["arxiv"] == 2            # sebelum saring
        assert r["filtered_out"]["arxiv"] == 1
        assert [p["title"] for p in r["merged"]] == ["Temperature Scaling for Calibration"]

    def test_semua_tersaring_jadi_fallback_llm(self, monkeypatch):
        """Penyedia mengembalikan hasil tapi TAK ADA yang cocok -> jaring pengaman aktif."""
        import app.search as s
        monkeypatch.setattr(s, "search_arxiv", lambda q, m: [
            {"title": "Partition function of monatomic ideal gas", "abstract": "", "authors": [], "url": "a"}])
        monkeypatch.setattr(s, "search_crossref", lambda q, m: [])
        monkeypatch.setattr(s, "search_openalex", lambda q, m: [])
        r = s.search_literature("Apakah temperature scaling memperbaiki kalibrasi?")
        # jaring pengaman: sumber mentah dipakai, bukan dikosongkan
        assert r["filter_disabled"] is True
        assert len(r["merged"]) == 1
        assert r["fallback_llm"] is False

    def test_jeda_antar_penyedia_untuk_hindari_429(self, monkeypatch):
        """OpenAlex membalas 429 bila dipanggil rapat; jeda mengurangi risikonya."""
        import app.search as s
        calls = []
        monkeypatch.setattr(s, "time", type("T", (), {"sleep": staticmethod(lambda d: calls.append(d))}))
        monkeypatch.setattr(s, "search_arxiv", lambda q, m: [])
        monkeypatch.setattr(s, "search_crossref", lambda q, m: [])
        monkeypatch.setattr(s, "search_openalex", lambda q, m: [])
        s.search_literature("q", pause=1.0)
        assert calls == [1.0, 1.0]        # jeda sebelum Crossref dan OpenAlex


# ------------------------------------------------------- pertanyaan umum
class TestPertanyaanDiLuarKamus:
    """Kamus adalah PENINGKAT, bukan gerbang: pertanyaan di luar kamus harus tetap jalan."""

    def test_kata_indonesia_panjang_tidak_menyaring_semua(self):
        """Regresi: dulu istilah 'jaringan/syaraf/tiruan' membuang SEMUA sumber."""
        from app.search import filter_relevant, query_terms
        terms = query_terms("Apa itu jaringan syaraf tiruan?")
        papers = [{"title": "A Survey of Artificial Neural Networks", "abstract": "neural nets"}]
        kept, dropped = filter_relevant(papers, terms)
        assert kept == papers and dropped == []

    def test_kata_is_a_inggris_di_pertanyaan_indonesia_lewat_kamus(self):
        """'confidence' pada 'kalibrasi verbalized confidence' tetap jadi istilah lewat kamus."""
        from app.search import is_relevant, query_terms
        terms = query_terms("Bagaimana kalibrasi verbalized confidence pada model bahasa besar?")
        paper = {"title": "Verbalized Confidence Calibration in LLMs", "abstract": ""}
        assert is_relevant(paper, terms) is True

    def test_tanpa_padanan_inggris_tidak_menyaring(self, monkeypatch):
        """Pertanyaan Indonesia di luar kamus: jangan buang semua sumber (dulu 0 sumber)."""
        import app.search as s
        monkeypatch.setattr(s, "search_arxiv", lambda q, m: [
            {"title": "A Survey of Artificial Neural Networks", "abstract": "neural nets", "authors": [], "url": "a"},
            {"title": "Blockchain Consensus Mechanisms", "abstract": "proof of work", "authors": [], "url": "b"},
        ])
        monkeypatch.setattr(s, "search_crossref", lambda q, m: [])
        monkeypatch.setattr(s, "search_openalex", lambda q, m: [])
        r = s.search_literature("Apa itu jaringan syaraf tiruan?")
        assert len(r["merged"]) == 2            # tidak dibuang
        assert r["fallback_llm"] is False       # tetap ada bahan untuk model

    def test_jaring_pengaman_bila_saringan_buang_semua(self, monkeypatch):
        """Saringan yang membuang semua sumber = sinyal saringannya salah, bukan sumbernya."""
        import app.search as s
        monkeypatch.setattr(s, "query_terms", lambda q: {"syarat-yang-tak-akan-cocok-xyz"})
        monkeypatch.setattr(s, "search_arxiv", lambda q, m: [
            {"title": "A Survey of Artificial Neural Networks", "abstract": "", "authors": [], "url": "a"}])
        monkeypatch.setattr(s, "search_crossref", lambda q, m: [])
        monkeypatch.setattr(s, "search_openalex", lambda q, m: [])
        r = s.search_literature("Apa itu jaringan syaraf tiruan?")
        assert r["filter_disabled"] is True
        assert len(r["merged"]) == 1          # sumber mentah dipakai
        assert r["filtered_out"]["arxiv"] == 0
        assert r["fallback_llm"] is False

    def test_jaring_pengaman_tidak_aktif_bila_penyedia_memang_kosong(self, monkeypatch):
        import app.search as s
        monkeypatch.setattr(s, "query_terms", lambda q: {"xyz"})
        monkeypatch.setattr(s, "search_arxiv", lambda q, m: [])
        monkeypatch.setattr(s, "search_crossref", lambda q, m: [])
        monkeypatch.setattr(s, "search_openalex", lambda q, m: [])
        r = s.search_literature("q")
        assert r["filter_disabled"] is False
        assert r["fallback_llm"] is True

    def test_istilah_teknis_tetap_menyaring(self, monkeypatch):
        """Sebaliknya: kalau ada istilah teknis, saringan tetap bekerja."""
        import app.search as s
        monkeypatch.setattr(s, "search_arxiv", lambda q, m: [
            {"title": "LSTM for Time Series", "abstract": "", "authors": [], "url": "a"},
            {"title": "Quantum Superfluids", "abstract": "", "authors": [], "url": "b"},
        ])
        monkeypatch.setattr(s, "search_crossref", lambda q, m: [])
        monkeypatch.setattr(s, "search_openalex", lambda q, m: [])
        r = s.search_literature("Apa itu LSTM?")
        assert [p["title"] for p in r["merged"]] == ["LSTM for Time Series"]

    def test_pertanyaan_inggris_tetap_menyaring(self, monkeypatch):
        import app.search as s
        monkeypatch.setattr(s, "search_arxiv", lambda q, m: [
            {"title": "Photosynthesis in Plants", "abstract": "", "authors": [], "url": "a"},
            {"title": "Quantum Superfluids", "abstract": "", "authors": [], "url": "b"},
        ])
        monkeypatch.setattr(s, "search_crossref", lambda q, m: [])
        monkeypatch.setattr(s, "search_openalex", lambda q, m: [])
        r = s.search_literature("How does photosynthesis work in plants?")
        assert [p["title"] for p in r["merged"]] == ["Photosynthesis in Plants"]


# -------------------------------------------------------search_literature
class TestSearchLiterature:
    def test_semua_provider_gagal_tetap_return_tanpa_raise(self, monkeypatch):
        import app.search as s

        def boom(*a, **kw):
            raise RuntimeError("network down")

        monkeypatch.setattr(s, "search_arxiv", boom)
        monkeypatch.setattr(s, "search_crossref", boom)
        monkeypatch.setattr(s, "search_openalex", boom)
        r = search_literature("test query")
        assert r["total"] == 0
        assert r["fallback_llm"] is True
        assert set(r["errors"]) == {"arxiv", "crossref", "openalex"}

    def test_hasil_gabungan_dan_dedup(self, monkeypatch):
        import app.search as s

        monkeypatch.setattr(s, "search_arxiv", lambda q, m: [
            {"title": "Paper Sama", "year": "2024", "authors": ["X"], "url": "a1"}])
        monkeypatch.setattr(s, "search_crossref", lambda q, m: [
            {"title": "Paper Sama", "year": "2024", "authors": ["X"], "url": "c1",
             "venue": "J", "cited_by": 9}])
        monkeypatch.setattr(s, "search_openalex", lambda q, m: [
            {"title": "Paper Lain", "year": "2023", "authors": ["Y"], "url": "o1",
             "venue": "K", "cited_by": 3}])
        r = search_literature("q")
        assert r["total"] == 3          # sebelum dedup
        assert len(r["merged"]) == 2    # sesudah dedup
        assert r["fallback_llm"] is False

    def test_satu_provider_gagal_lainnya_jalan(self, monkeypatch):
        import app.search as s

        def boom(*a, **kw):
            raise RuntimeError("x")

        monkeypatch.setattr(s, "search_arxiv", boom)
        monkeypatch.setattr(s, "search_crossref", lambda q, m: [])
        monkeypatch.setattr(s, "search_openalex", lambda q, m: [
            {"title": "P", "year": "2024", "authors": [], "url": "u", "cited_by": 7}])
        r = search_literature("q")
        assert r["fallback_llm"] is False
        assert "arxiv" in r["errors"]
        assert r["merged"][0]["title"] == "P"

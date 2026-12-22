"""Uji kesesuaian sistem dengan klaim metodologi Bab III/IV.

Dijalankan dengan backend palsu yang perilakunya dikendalikan, supaya MEKANISME yang
terbukti — bukan sekadar "kode bisa jalan". Tanpa jaringan dan tanpa kuota model.

    python -m pytest tests/test_metodologi.py -q
"""
from __future__ import annotations

import pytest

from app.engine import N_REPEAT, TEMPERATURE, ResearchEngine
from app.uq import ALPHA, STAGES, THRESHOLD_OK, THRESHOLD_WARN, alert_level


class BackendTerkontrol:
    """Backend palsu: mencatat setiap prompt dan mengembalikan jawaban yang dikendalikan."""

    def __init__(self, vc_jawaban: str = "90", bervariasi: bool = False):
        self.model = "terkontrol"
        self.temperature = TEMPERATURE
        self.pemanggilan: list[str] = []
        self.vc_jawaban = vc_jawaban
        self.bervariasi = bervariasi
        self._n = 0

    def chat(self, messages):
        prompt = messages[-1]["content"]
        self.pemanggilan.append(prompt)
        if "tingkat keyakinanmu" in prompt:
            return f"Alasan singkat.\n{self.vc_jawaban}"
        self._n += 1
        return f"keluaran acak {self._n}" if self.bervariasi else f"keluaran[{len(prompt)}]"


def _engine(**kwargs) -> ResearchEngine:
    return ResearchEngine(backend=BackendTerkontrol(**kwargs), use_literature_search=False)


# --------------------------------------------------------------- struktur alur
def test_empat_tahap_berurutan():
    trace = _engine().run_scenario("pertanyaan uji")
    assert [s["stage"] for s in trace["steps"]] == list(STAGES)


def test_lima_pemanggilan_per_langkah_dan_dua_puluh_per_pertanyaan():
    trace = _engine().run_scenario("pertanyaan uji")
    assert [s["n_calls"] for s in trace["steps"]] == [5, 5, 5, 5]
    assert sum(s["n_calls"] for s in trace["steps"]) == 20


# ------------------------------------------ validitas self-consistency (inti)
def test_konteks_pengulangan_identik():
    """Syarat mutlak: beda antarpengulangan hanya berasal dari sampling model."""
    backend = BackendTerkontrol()
    ResearchEngine(backend=backend, use_literature_search=False)._measure_step("sintesis", "KONTEKS-SAMA")
    prompt_tahap = [p for p in backend.pemanggilan if "tingkat keyakinanmu" not in p]
    assert len(prompt_tahap) == 4
    assert len(set(prompt_tahap)) == 1


def test_sc_membandingkan_tepat_tiga_pengulangan_bukan_keluaran_asli():
    step = _engine(bervariasi=True)._measure_step("sintesis", "ctx")
    assert len(step["repetitions"]) == N_REPEAT
    assert step["output"] not in step["repetitions"]


# ------------------------------------------------------ penskalaan keyakinan
def test_keyakinan_0_100_diskalakan_ke_0_1():
    step = _engine(vc_jawaban="85")._measure_step("penyimpulan", "ctx")
    assert step["verbalized_confidence"] == pytest.approx(0.85)


def test_keyakinan_gagal_dibaca_jadi_netral_setengah():
    step = _engine(vc_jawaban="saya tidak tahu")._measure_step("penyimpulan", "ctx")
    assert step["verbalized_confidence"] == 0.5
    assert step["parse_ok"] is False


# ------------------------------------------------------- tiga cara pengukuran
def test_tiga_skor_dihitung_terpisah_dengan_rumus_beku():
    step = _engine(vc_jawaban="80")._measure_step("sintesis", "ctx")
    m = step["measurements"]
    assert set(m) == {"vc_only", "sc_only", "vc_sc"}
    harap = ALPHA * m["vc_only"]["score"] + (1 - ALPHA) * m["sc_only"]["score"]
    assert m["vc_sc"]["score"] == pytest.approx(harap, abs=1e-6)


def test_tiga_skor_tidak_identik():
    """Regresi: dulu tabel menampilkan nilai yang sama untuk ketiga cara."""
    step = _engine(bervariasi=True)._measure_step("sintesis", "ctx")
    m = step["measurements"]
    assert len({m["vc_only"]["score"], m["sc_only"]["score"], m["vc_sc"]["score"]}) > 1


# -------------------------------------------------------------- parameter beku
def test_parameter_beku_sesuai_laporan():
    assert (ALPHA, THRESHOLD_OK, THRESHOLD_WARN, N_REPEAT, TEMPERATURE) == (0.4, 0.75, 0.50, 3, 0.7)


def test_tiga_kategori_peringatan():
    assert [alert_level(x) for x in (0.80, 0.60, 0.30)] == ["OK", "PERLU DICEK", "PRIORITAS DICEK"]


# ------------------------------------------------------------ jejak audit 4.6
def test_medan_wajib_tabel_4_6_lengkap():
    trace = _engine().run_scenario("pertanyaan uji")
    wajib = {"stage", "input_context", "output", "repetitions", "verbalized_raw",
             "verbalized_confidence", "consistency", "score", "alert", "n_calls",
             "temperature", "literature_search"}
    assert wajib <= set(trace["steps"][0])
    assert "question" in trace and "run_id" in trace and "scenario_id" in trace

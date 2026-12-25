"""Tests engine: pipeline 4 tahap + self-consistency (mocked LLM, tanpa API asli)."""
import pytest
from app.engine import ResearchEngine, MockBackend, resolve_backend
from app.uq import THRESHOLD_OK, THRESHOLD_WARN


# ---------- Mock backend ----------
def test_mock_backend_deterministic_at_temperature_zero():
    b = MockBackend(temperature=0)
    r1 = b.chat([{"role": "user", "content": "halo"}])
    r2 = b.chat([{"role": "user", "content": "halo"}])
    assert r1 == r2  # temperature 0 = deterministik, seperti LLM asli

def test_mock_backend_varies_at_high_temperature():
    b = MockBackend(temperature=0.9)
    runs = {b.chat([{"role": "user", "content": "tes"}]) for _ in range(20)}
    assert len(runs) > 1  # temperature > 0 wajib menghasilkan variasi, kalau tidak self-consistency tidak bermakna


# ---------- Pipeline ----------
def test_engine_runs_four_stages():
    eng = ResearchEngine(backend=MockBackend())
    trace = eng.run_scenario("Apakah verbalized confidence bisa diandalkan?")
    stages = [s["stage"] for s in trace["steps"]]
    assert stages == ["pencarian", "ekstraksi", "sintesis", "penyimpulan"]

def test_engine_each_step_has_scores_and_alert():
    eng = ResearchEngine(backend=MockBackend())
    trace = eng.run_scenario("tes skenario")
    for s in trace["steps"]:
        assert 0.0 <= s["verbalized_confidence"] <= 1.0
        assert 0.0 <= s["consistency"] <= 1.0
        assert 0.0 <= s["score"] <= 1.0
        assert s["alert"] in ("OK", "PERLU DICEK", "PRIORITAS DICEK")
        assert s["n_calls"] == 5  # 4 pipeline (1 asli + 3 pengulangan) + 1 tanya keyakinan (satu pemanggilan tambahan)
        assert set(s["measurements"]) == {"vc_only", "sc_only", "vc_sc"}
        assert s["score"] == s["measurements"]["vc_sc"]["score"]
        assert s["alert"] == s["measurements"]["vc_sc"]["alert"]
        assert s["measurements"]["vc_only"]["score"] == s["verbalized_confidence"]
        assert s["measurements"]["sc_only"]["score"] == s["consistency"]

def test_engine_consistency_uses_only_the_three_repetitions(monkeypatch):
    from app import engine as engine_module

    outputs = iter(["original", "repeat-a", "repeat-b", "repeat-c", "85"])

    class SequenceBackend:
        model = "sequence"
        temperature = 0.7

        def chat(self, messages):
            return next(outputs)

    captured = {}
    def capture_runs(stage, runs):
        captured["stage"] = stage
        captured["runs"] = runs
        return 0.6

    monkeypatch.setattr(engine_module, "consistency_for_stage", capture_runs)
    step = ResearchEngine(SequenceBackend())._measure_step("sintesis", "context identik")
    assert captured == {"stage": "sintesis", "runs": ["repeat-a", "repeat-b", "repeat-c"]}
    assert step["n_calls"] == 5
    assert step["output"] == "original"
    assert step["repetitions"] == ["repeat-a", "repeat-b", "repeat-c"]

def test_engine_records_repetition_outputs():
    eng = ResearchEngine(backend=MockBackend())
    trace = eng.run_scenario("tes")
    step = trace["steps"][0]
    assert len(step["repetitions"]) == 3
    assert step["output"]  # keluaran asli tersimpan

def test_engine_trace_metadata():
    eng = ResearchEngine(backend=MockBackend())
    trace = eng.run_scenario("tes")
    assert trace["scenario"] == "tes"
    assert trace["model"] == "mock"
    assert "started_at" in trace and "finished_at" in trace
    assert trace["run_id"]
    assert len(trace["scenario_id"]) == 16
    assert trace["scenario_id"] != trace["run_id"]
    assert all(step["scenario_id"] == trace["scenario_id"] for step in trace["steps"])
    assert [step["step_index"] for step in trace["steps"]] == [1, 2, 3, 4]
    assert all(isinstance(step["parse_ok"], bool) for step in trace["steps"])

def test_trace_keeps_clean_question_separate_from_injected_context(monkeypatch):
    """`scenario` berisi konteks literatur yang ditempel; `question` tetap pertanyaan murni."""
    import app.search as search_module

    question = "Apakah temperature tinggi menurunkan konsistensi?"
    paper = {"title": "Paper X", "authors": ["A"], "year": "2024", "url": "u",
             "venue": "J", "abstract": "abstrak panjang " + "z" * 40}

    class FakeBackend:
        model = "fake"
        temperature = 0.7

        def chat(self, messages):
            return "jawaban"

    monkeypatch.setattr(search_module, "search_literature", lambda q, **kw: {
        "providers": {"arxiv": [paper], "crossref": [], "openalex": []},
        "errors": {}, "total": 1, "merged": [paper], "fallback_llm": False})

    eng = ResearchEngine(backend=FakeBackend())
    eng.use_literature_search = True
    trace = eng.run_scenario(question)

    assert trace["question"] == question
    assert trace["scenario"] != question          # konteks literatur ditempel
    assert "HASIL PENCARIAN" in trace["scenario"]
    assert all(step["input_context"] for step in trace["steps"])


def test_trace_records_filtered_sources_for_bab4(monkeypatch):
    """Subbab 4.2.1 butuh jumlah sumber mentah dan yang ditolak."""
    import app.search as search_module

    paper = {"title": "Paper X", "authors": ["A"], "year": "2024", "url": "u",
             "venue": "J", "abstract": "abstrak panjang " + "z" * 40}

    class FakeBackend:
        model = "fake"
        temperature = 0.7

        def chat(self, messages):
            return "jawaban"

    monkeypatch.setattr(search_module, "search_literature", lambda q, **kw: {
        "providers": {"arxiv": [paper], "crossref": [], "openalex": []},
        "providers_raw": {"arxiv": 4, "crossref": 0, "openalex": 2},
        "filtered_out": {"arxiv": 3, "crossref": 0, "openalex": 2},
        "errors": {}, "total": 6, "merged": [paper], "fallback_llm": False})

    eng = ResearchEngine(backend=FakeBackend())
    eng.use_literature_search = True
    trace = eng.run_scenario("pertanyaan uji")
    lit = trace["steps"][0]["literature_search"]
    assert lit["providers_raw"]["arxiv"] == 4
    assert lit["filtered_out"]["arxiv"] == 3
    assert lit["n_papers_injected"] == 1


def test_engine_meneruskan_expander_ke_pencarian(monkeypatch):
    """Lapis 2: engine membangun expander dari backend dan meneruskannya ke pencarian,
    supaya pertanyaan di luar kamus tetap terarah."""
    import app.search as search_module

    class FakeBackend:
        model = "fake"
        temperature = 0.7

        def chat(self, messages):
            prompt = messages[-1]["content"]
            if "penerjemah istilah" in prompt:
                return '["meditation", "sleep quality"]'
            return "jawaban"

    diterima = {}

    def fake_search(q, **kw):
        diterima["expander"] = kw.get("expander")
        return {"providers": {"arxiv": [], "crossref": [], "openalex": []},
                "errors": {}, "total": 0, "merged": [], "fallback_llm": True,
                "unguided_search": True, "terms": []}

    monkeypatch.setattr(search_module, "search_literature", fake_search)
    eng = ResearchEngine(backend=FakeBackend())
    eng.use_literature_search = True
    eng.run_scenario("Bagaimana pengaruh meditasi terhadap kualitas tidur lansia?")
    assert diterima["expander"] is not None
    assert diterima["expander"]("pertanyaan uji") == ["meditation", "sleep quality"]


def test_engine_mock_backend_tanpa_expander(monkeypatch):
    """MockBackend (unit test/demo offline) tidak boleh memanggil model untuk perluasan."""
    import app.search as search_module
    diterima = {}

    def fake_search(q, **kw):
        diterima["expander"] = kw.get("expander")
        return {"providers": {"arxiv": [], "crossref": [], "openalex": []},
                "errors": {}, "total": 0, "merged": [], "fallback_llm": True,
                "unguided_search": True, "terms": []}

    monkeypatch.setattr(search_module, "search_literature", fake_search)
    eng = ResearchEngine(backend=MockBackend())
    eng.use_literature_search = True
    eng.run_scenario("Bagaimana pengaruh meditasi terhadap kualitas tidur lansia?")
    assert diterima["expander"] is None


def test_trace_records_unguided_search_flag(monkeypatch):
    """Run dengan pencarian tak terarah (di luar kamus) wajib ditandai di trace."""
    import app.search as search_module

    class FakeBackend:
        model = "fake"
        temperature = 0.7

        def chat(self, messages):
            return "jawaban"

    monkeypatch.setattr(search_module, "search_literature", lambda q, **kw: {
        "providers": {"arxiv": [], "crossref": [], "openalex": []},
        "providers_raw": {"arxiv": 4, "crossref": 0, "openalex": 0},
        "filtered_out": {"arxiv": 4, "crossref": 0, "openalex": 0},
        "errors": {}, "total": 4, "merged": [], "fallback_llm": True,
        "unguided_search": True})

    eng = ResearchEngine(backend=FakeBackend())
    eng.use_literature_search = True
    trace = eng.run_scenario("Pengaruh tulangan longitudinal bambu pada kolom")
    lit = trace["steps"][0]["literature_search"]
    assert lit["unguided_search"] is True
    assert lit["used"] is False
    assert lit["n_papers_injected"] == 0
    assert trace["scenario"] == trace["question"]   # tidak ada konteks yang ditempel


def test_scenario_id_is_stable_across_runs():
    eng = ResearchEngine(backend=MockBackend())
    first = eng.run_scenario("Pertanyaan yang sama")
    second = eng.run_scenario("Pertanyaan yang sama")
    assert first["scenario_id"] == second["scenario_id"]
    assert first["run_id"] != second["run_id"]


# ---------- Resolusi backend ----------
def test_resolve_backend_mock_by_default(monkeypatch):
    monkeypatch.delenv("UQ_LLM_API_KEY", raising=False)
    assert isinstance(resolve_backend(), MockBackend)

def test_resolve_backend_http_when_key_present(monkeypatch):
    monkeypatch.setenv("UQ_LLM_API_KEY", "test-key")
    monkeypatch.setenv("UQ_LLM_BASE_URL", "https://example.com/v1")
    monkeypatch.setenv("UQ_LLM_MODEL", "test-model")
    backend = resolve_backend()
    from app.engine import OpenAICompatBackend
    assert isinstance(backend, OpenAICompatBackend)
    assert backend.model == "test-model"


# ---------- Ambang dibekukan ----------
def test_thresholds_match_frozen_design():
    assert THRESHOLD_OK == 0.75
    assert THRESHOLD_WARN == 0.50

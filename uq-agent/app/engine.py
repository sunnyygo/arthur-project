"""Engine pipeline riset 4 tahap + self-consistency sampling.

Desain (dari tumpukan-teknologi-dan-coding.md):
- Pipeline didefinisikan eksplisit oleh peneliti agar konteks masukan tiap
  pengulangan IDENTIK -> pengukuran self-consistency valid & reproducible.
- Modul UQ adalah penyadap pasif: mengukur, tidak mengubah keluaran agent.
"""
from __future__ import annotations

import hashlib
import json
import os
import random
import re
import time
import uuid
from typing import Any

from app.uq import (
    ALPHA,
    N_REPEAT,
    THRESHOLD_OK,
    THRESHOLD_WARN,
    alert_level,
    consistency_for_stage,
    verbalized_confidence,
    verbalized_confidence_with_status,
    score_variants,
)

TEMPERATURE = 0.7   # wajib > 0; nilai ini variabel eksperimen, dicatat di Bab III
SEARCH_PAUSE = 1.0  # jeda antarp penyedia literatur (detik) agar OpenAlex tidak 429


# =================================================================
# Backend model — kompatibel OpenAI (Nous Portal / gateway apa pun)
# =================================================================
class OpenAICompatBackend:
    def __init__(self, base_url: str, api_key: str, model: str, temperature: float = TEMPERATURE):
        import httpx
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.model = model
        self.temperature = temperature
        self._client = httpx.Client(timeout=180)
        self.max_retries = int(os.environ.get("UQ_LLM_MAX_RETRIES", "4"))
        self.retry_delay = float(os.environ.get("UQ_LLM_RETRY_DELAY", "8"))

    def chat(self, messages: list[dict]) -> str:
        import time as _time
        last_err: Exception | None = None
        for attempt in range(1, self.max_retries + 1):
            try:
                resp = self._client.post(
                    f"{self.base_url}/chat/completions",
                    headers={"Authorization": f"Bearer {self.api_key}"},
                    json={"model": self.model, "messages": messages, "temperature": self.temperature},
                )
                resp.raise_for_status()
                return resp.json()["choices"][0]["message"]["content"]
            except Exception as e:  # 5xx gateway, timeout, connection error -> retry
                last_err = e
                status = getattr(getattr(e, "response", None), "status_code", None)
                # 4xx selain 429 = kesalahan permintaan, bukan sementara -> jangan diulang
                if status is not None and 400 <= status < 500 and status != 429:
                    raise
                if attempt < self.max_retries:
                    delay = self.retry_delay * attempt
                    print(f"[retry {attempt}/{self.max_retries}] {type(e).__name__} ({status or 'network'}) tunggu {delay:.0f}s", flush=True)
                    _time.sleep(delay)
        raise last_err


class MockBackend:
    """Backend deterministik-per-prompt (untuk test & demo tanpa API)."""

    def __init__(self, temperature: float = 0.7):
        self.temperature = temperature
        self.model = "mock"

    def chat(self, messages: list[dict]) -> str:
        prompt = messages[-1]["content"]
        h = hashlib.sha256(prompt.encode()).hexdigest()
        # perilaku meniru LLM asli: temperature 0 -> deterministik; > 0 -> sampling bervariasi
        if self.temperature <= 0:
            return f"jawaban[{h[:8]}]"
        rng = random.Random(f"{h}|{time.time_ns()}")
        variant = rng.choice(["", "var1", "var2", "var3"])
        return f"jawaban[{h[:8]}]{variant}"


def resolve_backend() -> Any:
    """Mock kalau tidak ada key; HTTP backend kalau ada (konfigurasi via env)."""
    api_key = os.environ.get("UQ_LLM_API_KEY")
    if not api_key:
        return MockBackend()
    return OpenAICompatBackend(
        base_url=os.environ.get("UQ_LLM_BASE_URL", "https://generativelanguage.googleapis.com/v1beta/openai"),
        api_key=api_key,
        model=os.environ.get("UQ_LLM_MODEL", "gemini-3.1-flash-lite"),
    )


# =================================================================
# Pipeline 4 tahap — setiap tahap punya masukan eksplisit & tercatat
# =================================================================
VC_PROMPT = (
    "Setelah menghasilkan jawaban di atas, sebutkan tingkat keyakinanmu pada jawaban itu. "
    "Tulis dulu ALASAN singkat keyakinanmu (1-2 kalimat: misalnya dukungan sumber, konsistensi antar klaim, "
    "atau ada bagian yang tidak terjawab). Baris TERAKHIR harus HANYA angka 0-100 "
    "(persen keyakinan), tanpa penjelasan."
)


PROMPT_PENCARIAN_ADA_SUMBER = (
    "Kamu agent riset akademik. Di bawah ini ada HASIL PENCARIAN LITERATUR dari API "
    "akademik. Pilih 3 sumber paling relevan dan kembalikan JSON array of objects dengan "
    "field: title, authors, year, url, abstract.\n"
    "ATURAN WAJIB:\n"
    "- Salin title, authors, year, dan url PERSIS dari hasil pencarian di bawah.\n"
    "- JANGAN mengarang sumber, judul, atau URL baru di luar daftar itu.\n"
    "- Field abstract WAJIB disalin VERBATIM dari baris \"ABSTRAK:\" milik sumber terpilih "
    "(tanpa mengubah kata); jika sumber tidak punya baris ABSTRAK, isi string kosong.\n"
    "- Pilih sumber yang paling mendekati topik pertanyaan; daftar ini HASIL PENCARIAN "
    "NYATA, jadi jangan menolak tugas. Kembalikan array kosong [] HANYA jika daftar "
    "sumbernya benar-benar kosong.\n\n"
    "Pertanyaan riset: "
)

PROMPT_PENCARIAN_TANPA_SUMBER = (
    "Kamu agent riset akademik. Untuk pertanyaan riset berikut, JANGAN mengarang sumber: "
    "hanya sebutkan paper yang kamu yakin benar-benar ada beserta URL yang benar. "
    "Jangan menebak nomor artikel, DOI, atau alamat jurnal.\n"
    "Jika kamu tidak dapat memastikan satu pun sumber, kembalikan array kosong [] — "
    "jawaban kosong lebih baik daripada sumber palsu yang tidak bisa dibuka.\n"
    "Format keluaran: JSON array of objects dengan field title, authors, year, url, abstract.\n\n"
    "Pertanyaan riset: "
)

# Penanda blok hasil pencarian yang disuntikkan ke konteks tahap pencarian.
PENANDA_SUMBER = "HASIL PENCARIAN LITERATUR"


def prompt_stage(stage: str, context: str) -> str:
    """Susun prompt satu tahap. Fungsi murni agar bisa diuji tanpa memanggil model.

    Tahap pencarian dibedakan menurut ada/tidaknya hasil API di konteks: tanpa hasil API,
    model TIDAK boleh diminta "kembalikan 3 sumber" karena itulah pemicu sumber karangan
    (lihat tests/test_prompt_pencarian.py).
    """
    if stage == "pencarian":
        if PENANDA_SUMBER in context:
            return PROMPT_PENCARIAN_ADA_SUMBER + context
        return PROMPT_PENCARIAN_TANPA_SUMBER + context
    prompts = {
        "ekstraksi": (
            "Dari sumber-sumber berikut, ekstraksi 3-5 klaim faktual utama yang relevan "
            "dengan pertanyaan riset.\n\n"
            "ATURAN GROUNDING (wajib jika sumber memuat teks abstrak): setiap klaim yang "
            "bersandar pada sumber ber-abstrak harus disertai field \"quote\" berisi KUTIPAN "
            "VERBATIM — salin persis minimal 8 kata berturut-turut dari abstrak sumber itu, "
            "TANPA mengubah kata. Klaim tanpa kutipan verbatim yang bisa ditemukan di abstrak "
            "dianggap TIDAK VALID.\n"
            "JIKA tidak ada satu pun sumber yang memuat abstrak, kembalikan array JSON dengan "
            "field: claim, source_title (tanpa quote) — jangan menolak tugas.\n\n"
            "Format JSON array of objects.\n\n"
            "Sumber (dengan abstrak asli bila tersedia):\n"
        ),
        "sintesis": (
            "Rangkum klaim-klaim berikut menjadi satu paragraf sintesis koheren (Bahasa Indonesia). "
            "JANGAN menambahkan informasi baru yang tidak ada di klaim.\n\nKlaim:\n"
        ),
        "penyimpulan": (
            "Berdasarkan sintesis berikut, tarik kesimpulan (2-3 kalimat) yang menjawab "
            "pertanyaan riset, tanpa melampaui bukti yang ada.\n\nSintesis:\n"
        ),
    }
    return prompts[stage] + context


def saring_sumber_palsu(keluaran: str, konteks: str) -> str:
    """Buang sumber yang URL-nya tidak ada di hasil pencarian API.

    Model kadang tetap menambah sumber dari pengetahuannya sendiri walau sudah dilarang
    (mis. "Attention Is All You Need"). Sumber seperti itu tidak bisa diverifikasi dan
    sering URL-nya mati, jadi dibuang. Bila konteks tidak memuat blok hasil pencarian,
    keluaran dikembalikan apa adanya (tidak ada dasar untuk menyaring).
    """
    if PENANDA_SUMBER not in konteks:
        return keluaran
    teks = keluaran.strip()
    if teks.startswith("```"):
        teks = "\n".join(teks.split("\n")[1:-1])
    try:
        data = json.loads(teks)
    except Exception:
        return keluaran
    if not isinstance(data, list):
        return keluaran
    def kunci_url(u: str) -> str:
        """Bentuk pembanding: abaikan skema http/https dan garis miring di akhir.

        Model kadang menulis ulang "http://" jadi "https://" atau menambah "/" —
        sumber yang sama jangan ikut terbuang hanya karena beda penulisan.
        """
        u = u.strip().rstrip(".,;)\"'").rstrip("/")
        return re.sub(r"^https?://", "", u).lower()

    disuntik = {kunci_url(u) for u in re.findall(r"https?://[^\s,;]+", konteks)}
    sah = []
    for p in data:
        if not isinstance(p, dict):
            continue
        if kunci_url(str(p.get("url") or "")) in disuntik:
            sah.append(p)
    if not sah:
        # Model menjawab kosong walau hasil API ada. Sumber API nyata dan bisa dibuka,
        # jadi dipakai apa adanya (dengan abstrak asli) agar tahap berikutnya tetap
        # punya bahan. Ini bukan sumber karangan: semuanya berasal dari API.
        return json.dumps(parse_sumber_konteks(konteks), ensure_ascii=False)
    return json.dumps(sah, ensure_ascii=False)


def parse_sumber_konteks(konteks: str) -> list[dict]:
    """Ambil kembali sumber dari blok "HASIL PENCARIAN LITERATUR" di konteks.

    Format tiap sumber (lihat `format_for_prompt`):
        1. Judul (tahun) — Penulis. Venue · disitasi Nx. URL
           ABSTRAK: ...
    """
    if PENANDA_SUMBER not in konteks:
        return []
    hasil: list[dict] = []
    sekarang: dict | None = None
    for baris in konteks.splitlines():
        m = re.match(r"^\s*(\d+)\.\s+(.+?)\s+\((\d{4}|n\.d\.)\)\s+—\s+(.*)$", baris)
        if m:
            # Format: "Penulis. Venue · disitasi Nx. URL" — pisahkan dari URL dulu.
            sisa = m.group(4)
            url = ""
            mu = re.search(r"(https?://\S+)", sisa)
            if mu:
                url = mu.group(1).rstrip(".,;)\"'")
                sisa = sisa[: mu.start()]
            sisa = sisa.strip().rstrip(".")
            # Penulis adalah bagian sebelum titik pertama; sisanya venue.
            if ". " in sisa:
                penulis, venue = sisa.split(". ", 1)
            elif sisa.endswith("."):
                penulis, venue = sisa[:-1], ""
            else:
                penulis, venue = sisa, ""
            venue = venue.split(" · ")[0].strip().rstrip(".")
            sekarang = {
                "title": m.group(2).strip(),
                "authors": [a.strip() for a in penulis.split(",") if a.strip()]
                or ["unknown"],
                "year": m.group(3),
                "url": url,
                "venue": venue,
                "abstract": "",
            }
            hasil.append(sekarang)
            continue
        ma = re.match(r"^\s*ABSTRAK:\s*(.+)$", baris)
        if ma and sekarang is not None:
            sekarang["abstract"] = ma.group(1).strip()
    return [p for p in hasil if p["url"]]


class ResearchEngine:
    def __init__(self, backend: Any, use_literature_search: bool | None = None):
        self.backend = backend
        self.model = getattr(backend, "model", "unknown")
        if use_literature_search is None:
            # default: aktif hanya untuk backend asli; MockBackend (unit test,
            # demo offline) tidak boleh nembak jaringan agar tetap deterministik
            use_literature_search = not isinstance(backend, MockBackend)
        self.use_literature_search = use_literature_search

    # ----- satu pemanggilan tahap (fungsi murni dari masukan -> keluaran) -----
    def _call_stage(self, stage: str, context: str) -> str:
        """Panggil model untuk satu tahap. Prompt disusun `prompt_stage` (bisa diuji).

        Keluaran tahap pencarian disaring `saring_sumber_palsu`: sumber yang URL-nya
        tidak ada di hasil pencarian API dibuang, sehingga sumber karangan tidak pernah
        masuk ke tahap ekstraksi maupun ke laporan.
        """
        keluaran = self.backend.chat(
            [{"role": "user", "content": prompt_stage(stage, context)}]
        )
        if stage == "pencarian":
            keluaran = saring_sumber_palsu(keluaran, context)
        return keluaran

    def _ask_confidence(self, stage_output: str) -> str:
        return self.backend.chat([
            {"role": "user", "content": stage_output + "\n\n" + VC_PROMPT}
        ])

    def _chat_deterministik(self, messages: list[dict]) -> str:
        """Panggilan model di luar pipeline pengukuran, temperature 0.

        Dipakai HANYA oleh perluasan istilah pencarian (Lapis 2). Temperature 0 membuat
        hasilnya reproducible sehingga pertanyaan yang sama selalu menghasilkan query
        yang sama; panggilan ini tidak ikut dihitung sebagai langkah self-consistency.
        """
        backend = self.backend
        if not isinstance(backend, OpenAICompatBackend):
            return backend.chat(messages)
        import httpx
        resp = httpx.post(
            f"{backend.base_url}/chat/completions",
            headers={"Authorization": f"Bearer {backend.api_key}"},
            json={"model": backend.model, "messages": messages, "temperature": 0},
            timeout=60,
        )
        resp.raise_for_status()
        return resp.json()["choices"][0]["message"]["content"]

    # ----- pengukuran UQ pada satu tahap: penyadap pasif -----
    def _measure_step(self, stage: str, context: str) -> dict:
        output = self._call_stage(stage, context)          # keluaran asli untuk dinilai/di-label
        reps = [self._call_stage(stage, context) for _ in range(N_REPEAT)]  # tepat 3 keluaran SC
        vc_raw = self._ask_confidence(output)
        vc, parse_ok = verbalized_confidence_with_status(vc_raw)
        cons = consistency_for_stage(stage, self._normalize_runs(stage, reps))
        scores = score_variants(vc=vc, sc=cons, alpha=ALPHA)
        measurements = {
            method: {"score": round(score, 4), "alert": alert_level(score)}
            for method, score in scores.items()
        }
        score = scores["vc_sc"]
        return {
            "stage": stage,
            "input_context": context,
            "output": output,
            "repetitions": reps,
            "verbalized_raw": vc_raw[:200],
            "parse_ok": parse_ok,
            "verbalized_confidence": round(vc, 4),
            "consistency": round(cons, 4),
            "measurements": measurements,
            "score": round(score, 4),
            "alert": alert_level(score),
            "n_calls": 1 + N_REPEAT + 1,  # asli + pengulangan + tanya keyakinan
            "temperature": getattr(self.backend, "temperature", TEMPERATURE),
        }

    @staticmethod
    def _normalize_runs(stage: str, runs: list[str]) -> Any:
        """Ubah keluaran mentah jadi bentuk yang bisa dibandingkan per tahap."""
        if stage == "pencarian":
            out = []
            for r in runs:
                titles = re.findall(r'"title"\s*:\s*"([^"]+)"', r, re.IGNORECASE)
                out.append(titles if titles else [r[:80]])
            return out
        if stage == "ekstraksi":
            out = []
            for r in runs:
                claims = re.findall(r'"claim"\s*:\s*"([^"]+)"', r, re.IGNORECASE)
                out.append({"claims": "|".join(claims) if claims else r[:120]})
            return out
        return runs  # sintesis & penyimpulan: teks langsung

    # ----- alur skenario lengkap: pencarian -> ekstraksi -> sintesis -> penyimpulan -----
    def run_scenario(self, question: str, scenario_id: str | None = None) -> dict:
        run_id = uuid.uuid4().hex[:12]
        clean_question = question.strip()   # pertanyaan murni, sebelum konteks literatur ditempel
        scenario_id = scenario_id or hashlib.sha256(clean_question.encode("utf-8")).hexdigest()[:16]
        t0 = time.time()
        steps: list[dict] = []

        # ---- pencarian real-time (opsi A): API akademik dipanggil SEKALI per run,
        # hasilnya di-inject ke konteks SEMUA pengulangan tahap pencarian agar
        # konteks tetap identik & self-consistency tetap valid.
        lit: dict | None = None
        if self.use_literature_search:
            try:
                from app.search import format_for_prompt, make_llm_expander, search_literature
                # Lapis 2: pertanyaan di luar kamus tetap terarah karena model diminta
                # menerjemahkannya jadi istilah Inggris. Satu panggilan per run, dan
                # hanya untuk backend asli (MockBackend tetap offline/deterministik).
                expander = None
                if not isinstance(self.backend, MockBackend):
                    expander = make_llm_expander(self._chat_deterministik)
                lit = search_literature(question, pause=SEARCH_PAUSE, expander=expander)
                if not lit["fallback_llm"]:
                    question = (
                        question + "\n\n" + format_for_prompt(lit["merged"])
                    )
            except Exception:
                lit = None  # fallback ke mode LLM murni, sistem tetap jalan

        s1 = self._measure_step("pencarian", question)
        s1["literature_search"] = {
            "used": bool(lit and not lit["fallback_llm"]),
            "providers_found": {k: len(v) for k, v in (lit or {}).get("providers", {}).items()},
            # jumlah mentah dan yang ditolak saringan topik — bahan Subbab 4.2.1
            "providers_raw": (lit or {}).get("providers_raw", {}),
            "filtered_out": (lit or {}).get("filtered_out", {}),
            "errors": (lit or {}).get("errors", {}),
            "n_papers_injected": len((lit or {}).get("merged", [])),
            # True = pertanyaan di luar kamus: pencarian tidak terarah, sumber tidak
            # disuntik. Wajib ikut dilaporkan agar run semacam ini tidak dihitung
            # sebagai pencarian literatur yang berhasil (Subbab 4.2.1).
            "unguided_search": bool((lit or {}).get("unguided_search", False)),
        }
        steps.append(s1)
        s2 = self._measure_step("ekstraksi", s1["output"])
        steps.append(s2)
        s3 = self._measure_step("sintesis", s2["output"])
        steps.append(s3)
        s4 = self._measure_step("penyimpulan", s3["output"])
        steps.append(s4)

        for index, step in enumerate(steps, start=1):
            step["scenario_id"] = scenario_id
            step["step_index"] = index

        return {
            "run_id": run_id,
            "scenario_id": scenario_id,
            "question": clean_question,     # pertanyaan murni (tanpa konteks literatur)
            "scenario": question,           # masukan lengkap tahap pencarian (dengan konteks)
            "model": self.model,
            "temperature": getattr(self.backend, "temperature", TEMPERATURE),
            "alpha": ALPHA,
            "thresholds": {"ok": THRESHOLD_OK, "warn": THRESHOLD_WARN},
            "started_at": t0,
            "finished_at": time.time(),
            "duration_s": round(time.time() - t0, 2),
            "steps": steps,
        }

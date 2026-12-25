"""Pencarian literatur real-time untuk tahap PENCARIAN (tambahan opsi A).

Multi-provider, semua API publik & gratis tanpa API key:
- arXiv      : preprint CS/ML/AI (Atom XML)
- Crossref   : DOI registrar — jurnal internasional bereputasi
- OpenAlex   : indeks scholarly terbuka (jaringan Crossref, cakupan terluas,
               termasuk jurnal Indonesia yang terindeks internasional)

Catatan desain (penting untuk validitas eksperimen):
- Modul pencarian = ALAT yang dipanggil tahap pencarian, bukan bagian modul UQ.
  Self-consistency tetap mengukur KELUARAN MODEL; provider pencarian dipanggil
  SEKALI per run (bukan per pengulangan) supaya perbedaan antar pengulangan
  murni berasal dari sampling model, bukan fluktuasi hasil API pencarian.
- Semua provider gagal -> fallback: tahap pencarian kembali ke mode LLM
  (perilaku lama), sistem tetap jalan.
- TANPA key & network sniffing; timeout pendek; tidak pernah melempar exception
  ke pemanggil (selalu return list, kosong bila gagal).
"""
from __future__ import annotations

import re
import time
import xml.etree.ElementTree as ET
from typing import Any

try:
    import httpx
except ImportError:  # pragma: no cover
    httpx = None

TIMEOUT = 12.0
UA = "uq-agent-research/1.0 (thesis prototype; FASTIKOM UNSIQ)"

_ATOM = "{http://www.w3.org/2005/Atom}"


def _client() -> "httpx.Client":
    return httpx.Client(timeout=TIMEOUT, headers={"User-Agent": UA}, follow_redirects=True)


def _clean(s: str) -> str:
    return re.sub(r"\s+", " ", (s or "").strip())


# =====================================================================
# Kamus topik dua bahasa + saringan relevansi (deterministik, tanpa model)
# =====================================================================
# Alasan: arXiv hampir tidak memuat artikel berbahasa Indonesia, dan kata Indonesia
# yang dikirim apa adanya membuat arXiv mengembalikan hasil acak yang tetap dihitung
# "berhasil". Akibatnya langkah pencarian bisa SALAH karena datanya, bukan karena
# model ragu — itu mengotori pengukuran. Karena itu:
#   (A) sumber disaring dulu terhadap istilah topik pertanyaan, dan
#   (B) arXiv diberi istilah Inggris dari kamus ini.
# Kamus ini bagian dari instrumen, jadi dibekukan bersama parameter lain (Subbab 3.7.2).
TOPIC_TERMS: dict[str, dict[str, list[str]]] = {
    "kecerdasan buatan": {"en": ["large language model", "artificial intelligence"], "id": []},
    "model bahasa": {"en": ["language model"], "id": []},
    "model bahasa besar": {"en": ["large language model"], "id": []},
    "model bahasa pralatih": {"en": ["pretrained language model"], "id": []},
    "jaringan saraf": {"en": ["neural network"], "id": []},
    "pembelajaran mesin": {"en": ["machine learning"], "id": []},
    "visi komputer": {"en": ["computer vision"], "id": []},
    "pemrosesan bahasa alami": {"en": ["natural language processing"], "id": []},
    "data latih terbatas": {"en": ["limited training data"], "id": []},
    "deret waktu": {"en": ["time series"], "id": []},
    "penalaran": {"en": ["reasoning"], "id": []},
    "soal penalaran": {"en": ["reasoning problem"], "id": ["soal penalaran"]},
    "soal penalaran matematika": {"en": ["mathematical reasoning"], "id": ["penalaran matematika"]},
    "penalaran matematika": {"en": ["mathematical reasoning"], "id": []},
    "halusinasi": {"en": ["hallucination"], "id": ["halusinasi"]},
    "kalibrasi": {"en": ["calibration"], "id": ["kalibrasi"]},
    "keyakinan": {"en": ["confidence", "verbalized confidence"], "id": ["keyakinan"]},
    "confidence": {"en": ["verbalized confidence", "confidence"], "id": []},
    "verbalized": {"en": ["verbalized confidence"], "id": []},
    "probabilitas token": {"en": ["token probability"], "id": ["probabilitas token"]},
    "estimasi ketidakpastian": {"en": ["uncertainty estimation", "uncertainty quantification"], "id": ["estimasi ketidakpastian"]},
    "ketidakpastian": {"en": ["uncertainty"], "id": ["ketidakpastian"]},
    "deteksi jawaban salah": {"en": ["error detection"], "id": ["jawaban salah"]},
    "jawaban salah": {"en": ["incorrect answer"], "id": ["jawaban salah"]},
    "data tidak seimbang": {"en": ["imbalanced data"], "id": ["data tidak seimbang"]},
    "oversampling": {"en": ["oversampling"], "id": []},
    "beban listrik": {"en": ["electricity load"], "id": ["beban listrik"]},
    "suhu": {"en": ["temperature"], "id": []},
    "temperature": {"en": ["temperature scaling"], "id": []},
    "skalasi suhu": {"en": ["temperature scaling"], "id": ["skalasi suhu"]},
    "augmentasi data": {"en": ["data augmentation"], "id": ["augmentasi data"]},
    "peramalan": {"en": ["forecasting"], "id": ["peramalan"]},
    "klasifikasi": {"en": ["classification"], "id": ["klasifikasi"]},
    "klasifikasi citra": {"en": ["image classification"], "id": ["klasifikasi citra"]},
    "klasifikasi sentimen": {"en": ["sentiment classification"], "id": ["klasifikasi sentimen"]},
    "analisis sentimen": {"en": ["sentiment analysis"], "id": ["analisis sentimen"]},
    "penyetelan halus": {"en": ["fine-tuning"], "id": ["penyetelan halus"]},
    "fine-tuning": {"en": ["fine-tuning"], "id": []},
    "pra-latih": {"en": ["pretrained"], "id": ["pralatih"]},
    "in-context learning": {"en": ["in-context learning"], "id": []},
    "pembelajaran daring": {"en": ["online learning", "distance education"], "id": ["pembelajaran daring", "pembelajaran online"]},
    "pembelajaran tatap muka": {"en": ["face-to-face learning", "traditional classroom"], "id": ["tatap muka"]},
    "prestasi belajar": {"en": ["academic achievement"], "id": ["prestasi belajar", "hasil belajar"]},
    "panel surya": {"en": ["solar panel", "rooftop"], "id": ["panel surya"]},
    "atap": {"en": ["rooftop"], "id": []},
    "rumah tangga": {"en": ["household"], "id": ["rumah tangga"]},
    "emisi karbon": {"en": ["carbon emission", "carbon footprint"], "id": ["emisi karbon"]},
    "siklus hidup": {"en": ["life cycle assessment"], "id": ["siklus hidup"]},
    "berbahan bakar bensin": {"en": ["gasoline vehicle"], "id": ["bahan bakar bensin"]},
    "perubahan iklim": {"en": ["climate change"], "id": ["perubahan iklim"]},
    "hasil panen": {"en": ["crop yield"], "id": ["hasil panen"]},
    "kendaraan listrik": {"en": ["electric vehicle"], "id": ["kendaraan listrik"]},
    "irigasi": {"en": ["irrigation"], "id": ["irigasi"]},
    "internet of things": {"en": ["internet of things"], "id": []},
    "gamifikasi": {"en": ["gamification"], "id": ["gamifikasi"]},
    "motivasi belajar": {"en": ["learning motivation"], "id": ["motivasi belajar", "motivasi"]},
    "sekolah menengah": {"en": ["secondary school", "high school"], "id": ["sekolah menengah", "siswa"]},
    "siswa": {"en": ["students"], "id": ["siswa"]},
    # --- teknik sipil (ditambahkan Lapis 1: dulu kamus hanya AI/ML sehingga
    #     pertanyaan seperti "tulangan longitudinal bambu pada kolom" jatuh ke jalur
    #     tak terarah dan dijawab dengan paper bidang lain) ---
    "bambu": {"en": ["bamboo"], "id": ["bambu"]},
    "tulangan": {"en": ["reinforcement"], "id": ["tulangan"]},
    "tulangan longitudinal": {"en": ["longitudinal reinforcement"], "id": ["tulangan longitudinal"]},
    "kolom": {"en": ["column"], "id": ["kolom"]},
    "balok": {"en": ["beam"], "id": ["balok"]},
    "beton": {"en": ["concrete"], "id": ["beton"]},
    "beton bertulang": {"en": ["reinforced concrete"], "id": ["beton bertulang"]},
    "serat baja": {"en": ["steel fiber"], "id": ["serat baja"]},
    "kuat lentur": {"en": ["flexural strength"], "id": ["kuat lentur"]},
    "kuat tekan": {"en": ["compressive strength"], "id": ["kuat tekan"]},
    "beban aksial": {"en": ["axial load"], "id": ["beban aksial"]},
    "struktur beton": {"en": ["concrete structure"], "id": ["struktur beton"]},
    "struktur bangunan": {"en": ["building structure"], "id": ["struktur bangunan"]},
    "semen": {"en": ["cement"], "id": ["semen"]},
    "mortar": {"en": ["mortar"], "id": []},
    "agregat": {"en": ["aggregate"], "id": ["agregat"]},
    # --- kesehatan ---
    "diabetes": {"en": ["diabetes"], "id": []},
    "hipertensi": {"en": ["hypertension"], "id": ["hipertensi"]},
    "gizi": {"en": ["nutrition"], "id": ["gizi"]},
    "stunting": {"en": ["stunting"], "id": []},
    # --- pertanian ---
    "pupuk": {"en": ["fertilizer"], "id": ["pupuk"]},
    "pupuk organik": {"en": ["organic fertilizer"], "id": ["pupuk organik"]},
    "tanaman": {"en": ["plant", "crop"], "id": ["tanaman"]},
    "padi": {"en": ["rice"], "id": ["padi"]},
    "tanah": {"en": ["soil"], "id": ["tanah"]},
    # --- ekonomi / manajemen ---
    "pemasaran digital": {"en": ["digital marketing"], "id": ["pemasaran digital"]},
    "keputusan pembelian": {"en": ["purchase decision"], "id": ["keputusan pembelian"]},
    "umkm": {"en": ["small medium enterprise"], "id": ["umkm"]},
    # --- teknik sipil lanjutan (uji QN02-QN03): pondasi dalam & jalan rel
    "pondasi": {"en": ["foundation", "pile foundation"], "id": ["pondasi"]},
    "tiang pancang": {"en": ["pile", "driven pile"], "id": ["tiang pancang"]},
    "pancang": {"en": ["pile"], "id": ["pancang"]},
    "tiang": {"en": ["pile"], "id": ["tiang"]},
    "penurunan": {"en": ["settlement"], "id": ["penurunan"]},
    "daya dukung": {"en": ["bearing capacity"], "id": ["daya dukung"]},
    "jalan rel": {"en": ["railway track"], "id": ["jalan rel"]},
    "rel": {"en": ["railway", "rail"], "id": ["rel"]},
    "regresi": {"en": ["regression"], "id": ["regresi"]},
    "tren": {"en": ["trend projection"], "id": ["tren"]},
    # --- pendidikan lanjutan (uji QN04-QN06)
    "lembar kerja": {"en": ["worksheet", "e-worksheet"], "id": ["lembar kerja"]},
    "bahan ajar": {"en": ["teaching material", "learning material"], "id": ["bahan ajar"]},
    "literasi": {"en": ["literacy"], "id": ["literasi"]},
    "matematika": {"en": ["mathematics", "mathematical"], "id": ["matematika"]},
    "representasi": {"en": ["representation"], "id": ["representasi"]},
    "berpikir": {"en": ["thinking"], "id": ["berpikir"]},
    "kemampuan": {"en": ["ability", "skills"], "id": ["kemampuan"]},
    "reflektif": {"en": ["reflective"], "id": ["reflektif"]},
    # --- teknik mesin & manufaktur (uji QN07, QN08, QN10)
    "perlakuan panas": {"en": ["heat treatment"], "id": ["perlakuan panas"]},
    "alumunium": {"en": ["aluminium", "aluminum"], "id": ["alumunium"]},
    "aluminium": {"en": ["aluminium", "aluminum"], "id": ["aluminium"]},
    "milling": {"en": ["milling"], "id": ["milling"]},
    "pemesinan": {"en": ["machining"], "id": ["pemesinan"]},
    "kekasaran": {"en": ["surface roughness"], "id": ["kekasaran"]},
    "kedalaman potong": {"en": ["depth of cut"], "id": ["kedalaman potong"]},
    "vakum": {"en": ["vacuum"], "id": ["vakum"]},
    "ejektor": {"en": ["ejector"], "id": ["ejektor"]},
    "venturi": {"en": ["venturi"], "id": ["venturi"]},
    "validasi": {"en": ["validation"], "id": ["validasi"]},
    # --- teknik material (uji QN09)
    "keramik": {"en": ["ceramic"], "id": ["keramik"]},
    "komposit": {"en": ["composite"], "id": ["komposit"]},
    "keramik komposit": {"en": ["ceramic composite"], "id": ["keramik komposit"]},
    "mikrostruktur": {"en": ["microstructure"], "id": ["mikrostruktur"]},
    "silika": {"en": ["silica"], "id": ["silika"]},
    "pellet": {"en": ["pellet"], "id": ["pellet"]},
    "panel": {"en": ["panel"], "id": ["panel"]},
    # --- pendidikan matematika: istilah BIDANG, bukan kata umum.
    #     Dulu kamus hanya punya "matematika" -> "mathematics" dan "representasi" ->
    #     "representation", sehingga pertanyaan pendidikan matematika mengirim istilah
    #     umum ke arXiv dan yang kembali justru paper sistem evolusi ("open-ended")
    #     atau teori representasi aljabar. Istilah gabungan di bawah ini yang membuat
    #     pencarian terarah ke bidangnya sendiri.
    "pendidikan matematika": {"en": ["mathematics education"], "id": ["pendidikan matematika"]},
    "literasi matematika": {"en": ["mathematical literacy"], "id": ["literasi matematika"]},
    "representasi matematis": {"en": ["mathematical representation"], "id": ["representasi matematis"]},
    "kemampuan representasi": {"en": ["mathematical representation"], "id": []},
    "mathematical habits of mind": {"en": ["habits of mind", "mathematical thinking"], "id": []},
    "open-ended": {"en": ["open-ended problem"], "id": []},
    "lembar kerja elektronik": {"en": ["electronic worksheet", "e-worksheet"], "id": []},
    "model pembelajaran": {"en": ["learning model"], "id": []},
    "pembelajaran reflektif": {"en": ["reflective learning"], "id": []},
    "berpikir kritis": {"en": ["critical thinking"], "id": []},
    # --- peramalan / statistika (uji QN03)
    "trend projection": {"en": ["time series forecasting", "trend analysis"], "id": []},
    "proyeksi tren": {"en": ["time series forecasting", "trend analysis"], "id": []},
}

# Istilah pendek/umum: harus muncul dua kali, karena kata tunggal seperti
# "temperature" atau "model" terlalu mudah cocok dengan bidang lain (fisika, dsb).
GENERIC_TERMS = {
    "temperature", "confidence", "calibration", "reasoning", "classification",
    "forecasting", "pretrained", "fine-tuning", "hallucination", "students",
    # kata bidang yang muncul di hampir semua judul, termasuk bidang lain
    "reinforcement", "column", "beam", "concrete", "structure", "plant",
    "crop", "soil", "aggregate", "mortar", "nutrition",
    "model", "data", "augmentation", "electric vehicle",
    "keyakinan", "kalibrasi", "penalaran", "klasifikasi", "motivasi", "siswa",
}

# Istilah Inggris yang terlalu LUAS untuk dijadikan query arXiv: dipakai hanya bila
# tidak ada istilah yang lebih spesifik. Tanpa ini, semua pertanyaan bidang AI jatuh
# ke query kembar "language model" dan hasilnya tertukar antarp pertanyaan.
BROAD_EN = {
    "language model", "large language model", "pretrained language model",
    "artificial intelligence", "machine learning", "computer vision",
    "natural language processing", "neural network", "time series",
    "reasoning", "classification", "image classification", "sentiment classification",
    "students", "limited training data", "learning motivation",
    # istilah bidang yang terlalu luas untuk query arXiv: dipakai hanya bila tak ada
    # istilah yang lebih spesifik, supaya pertanyaan lain tidak jatuh ke query kembar.
    "reinforcement", "column", "beam", "concrete", "structure", "plant", "crop",
    "soil", "aggregate", "mortar", "cement",
}

_LATIN_TOKEN = re.compile(r"[A-Za-z][A-Za-z0-9\-]{2,}")

# Kata fungsi bahasa Inggris: dibuang bila pertanyaan ditulis dalam bahasa Inggris.
_EN_STOPWORDS = {
    "the", "and", "for", "with", "does", "how", "what", "why", "when", "which",
    "are", "was", "were", "has", "have", "can", "not", "from", "into", "that",
    "this", "than", "its", "their", "between", "about", "work", "works", "using",
    "use", "used", "based", "more", "most", "such", "also", "may", "might",
}

# Kata fungsi / kata umum bahasa Indonesia: tidak boleh dijadikan istilah topik,
# karena hampir setiap judul artikel Indonesia memuatnya ("Pengaruh ... terhadap ...").
_ID_STOPWORDS = {
    "apakah", "bagaimana", "adalah", "bisa", "dapat", "pada", "dalam", "untuk",
    "terhadap", "antara", "dengan", "tidak", "atau", "dan", "yang", "ini", "itu",
    "akan", "sudah", "juga", "serta", "bagi", "oleh", "dari", "ke", "di",
    "pengaruh", "efektivitas", "analisis", "implementasi", "desain", "peran",
    "tingkat", "secara", "lebih", "sangat", "masih", "belum", "banyak",
    "diandalkan", "meningkatkan", "menurunkan", "memperbaiki", "membandingkan",
    "bahasa", "besar", "kecil", "baru", "lama", "sama", "berbeda", "tersebut",
    "sebuah", "suatu", "para", "setiap", "saat", "ketika", "jika", "bila",
    "sesuatu", "sebagian", "seluruh", "beberapa", "lain", "lainnya", "mungkin",
    # kata penghubung khas judul skripsi — bukan istilah topik, jangan dikirim ke penyedia
    "akibat", "sentris", "sebagai", "proses", "uji", "studi", "kajian", "ditinjau",
    "berbasis", "berdasarkan", "terbaru", "tertentu", "umum", "khusus",
}

# Akhiran khas bahasa Indonesia: dipakai untuk mengenali kata Indonesia yang tidak
# ada di daftar stopword, agar tidak ikut dikirim ke arXiv sebagai query.
_ID_SUFFIXES = ("kan", "nya", "lah", "kah", "pun", "an", "ur", "uk", "ik")

# Istilah yang sudah cukup kuat bila muncul sekali: tidak mungkin muncul kebetulan
# di bidang lain ("verbalized" hanya dipakai di literatur kalibrasi LLM).
STRONG_TERMS = {
    "verbalized", "hallucination", "mobilenetv3", "mobilenetv2", "gamifikasi",
    "temperaturescaling", "temperature scaling", "self-consistency",
    "retrieval-augmented", "retrieval augmented",
    # Istilah domain yang tak mungkin muncul kebetulan di bidang lain. Tanpa ini,
    # paper yang BENAR (mis. "Bamboo-reinforced concrete columns") justru dibuang
    # karena hanya satu istilah yang cocok, sementara aturan umum butuh dua.
    "bamboo", "reinforced concrete", "steel fiber", "flexural strength",
    "compressive strength", "axial load", "fertilizer", "organic fertilizer",
    "cement", "stunting", "hypertension", "umkm",
}


def _is_indonesian_word(token: str) -> bool:
    low = token.lower()
    return low.isascii() and any(low.endswith(suffix) for suffix in _ID_SUFFIXES)


def _looks_technical(token: str) -> bool:
    """Istilah teknis latin: ada angka (MobileNetV3), tanda hubung (in-context), atau
    huruf besar di tengah/kata pendek bersandi (SMOTE, LSTM). Kata Indonesia biasa
    seperti 'sesuatu' tidak lolos, jadi tidak dikirim ke arXiv sebagai query."""
    if any(ch.isdigit() for ch in token) or "-" in token:
        return True
    letters = [ch for ch in token if ch.isalpha()]
    if len(letters) >= 3 and token.isupper():
        return True
    return any(ch.isupper() for ch in token[1:])

# Kata yang memang istilah Indonesia di kamus: JANGAN dijadikan query arXiv,
# karena arXiv nyaris tak memuat artikel berbahasa Indonesia.
_ID_TOPIC_WORDS = {
    "siswa", "motivasi", "keyakinan", "kalibrasi", "penalaran", "klasifikasi",
    "pralatih", "gamifikasi", "irigasi", "halusinasi", "peramalan",
    "hasil belajar", "soal penalaran", "tatap muka", "pembelajaran daring",
    "pembelajaran online", "motivasi belajar", "panel surya", "emisi karbon",
    "perubahan iklim", "hasil panen", "kendaraan listrik", "skalasi suhu",
    "augmentasi data", "analisis sentimen", "klasifikasi citra",
    "klasifikasi sentimen", "penyetelan halus", "prestasi belajar",
    "sekolah menengah", "probabilitas token", "jaringan saraf",
    "pembelajaran mesin", "visi komputer", "pemrosesan bahasa alami",
    "kecerdasan buatan", "model bahasa",
}


def _normalize(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").lower()).strip()


def _is_indonesian(text: str) -> bool:
    """Perkiraan kasar: ada kata fungsi atau imbuhan khas bahasa Indonesia.

    Dulu hanya kata tanya ("apa", "bagaimana") yang dicek, sehingga judul skripsi
    berbentuk frasa nominal seperti "Penurunan Pondasi Tiang Pancang Akibat Arsial
    Sentris" dianggap pertanyaan Inggris. Akibatnya kata Indonesia lolos menjadi
    istilah pencarian dan query Crossref/OpenAlex balik 0 hasil.
    """
    low = _normalize(text)
    markers = ("apa", "apakah", "bagaimana", "mengapa", "yang", "dan", "itu", "pada",
               "untuk", "dengan", "tidak", "bisa", "dari", "terhadap", "atau",
               "akibat", "sebagai", "berbasis", "terhadap", "secara", "di", "ke")
    if any(re.search(rf"\b{re.escape(m)}\b", low) for m in markers):
        return True
    # Imbuhan khas Indonesia pada minimal dua kata (mis. "Penurunan", "Pancang",
    # "Perlakuan") menandakan teks Indonesia meski tanpa kata tanya.
    berimbuhan = sum(1 for tok in _LATIN_TOKEN.findall(text or "")
                     if _is_indonesian_word(tok))
    return berimbuhan >= 2


def _normalize_expanded(raw: Any) -> list[str]:
    """Bersihkan keluaran expander model: trim, huruf kecil, buang yang tak masuk akal.

    Model bisa membalas list berisi None, string kosong, atau potongan terlalu pendek.
    Semua dibuang supaya istilah sampah tidak masuk saringan maupun query arXiv.
    """
    if not isinstance(raw, (list, tuple, set)):
        return []
    out: list[str] = []
    for item in raw:
        if not isinstance(item, str):
            continue
        term = _normalize(item)
        if len(term) < 3 or term.isdigit() or term in _ID_STOPWORDS or term in _EN_STOPWORDS:
            continue
        out.append(term)
    return out


def query_terms(query: str, expander: Any = None) -> set[str]:
    """Istilah topik dari pertanyaan — kamus sebagai PENINGKAT, bukan gerbang.

    Sumber istilah:
    1. Padanan Inggris + Indonesia dari kamus (untuk pertanyaan Indonesia yang dikenali).
    2. Istilah teknis latin (ada angka/huruf besar/tanda hubung) di pertanyaan.
    3. Pertanyaan berbahasa Inggris: kata isi latinnya dipakai apa adanya.
    4. CADANGAN (Lapis 2): bila ketiganya tidak menghasilkan apa pun dan `expander`
       diberikan, model diminta menerjemahkan pertanyaan menjadi istilah Inggris.
       Ini yang membuat sistem bisa menjawab bidang di luar kamus.

    Kata Indonesia biasa TIDAK dijadikan istilah: judul sumber berbahasa Inggris tak akan
    cocok, dan tanpa istilah semua sumber justru dibiarkan lewat (lihat is_relevant).
    """
    low = _normalize(query)
    terms: set[str] = set()
    for indo, pair in TOPIC_TERMS.items():
        if indo in low:
            terms.update(pair["en"])
            terms.update(pair["id"])
    english_question = not _is_indonesian(query)
    for token in _LATIN_TOKEN.findall(query or ""):
        token_low = token.lower()
        if token_low in _ID_STOPWORDS:
            continue
        if token_low in TOPIC_TERMS:
            # kata latin yang memang punya entri kamus (mis. "confidence")
            terms.update(TOPIC_TERMS[token_low]["en"])
            terms.update(TOPIC_TERMS[token_low]["id"])
            continue
        if _looks_technical(token):
            terms.add(token_low)
            terms.add(token)          # huruf asli (MobileNetV3) untuk judul sumber
        elif english_question and token_low not in _EN_STOPWORDS and len(token_low) >= 4:
            # pertanyaan berbahasa Inggris: kata isinya dipakai apa adanya
            terms.add(token_low)
        # Kata latin di pertanyaan Indonesia hanya dipakai bila ada di kamus
        # (ditangani di atas) atau berbentuk teknis. Kata latin lain sengaja TIDAK
        # dijadikan istilah: bahasa Indonesia dan Inggris tak dapat dibedakan dengan
        # andal per kata ("jaringan" vs "confidence"), dan bila salah tebak seluruh
        # sumber terbuang. Jaring pengaman di search_literature menangani kasus ini.
    if not terms and expander is not None:
        # Lapis 2: kamus tidak mengenali pertanyaan ini -> minta model menerjemahkan.
        # Dipanggil SEKALI per run (bukan per pengulangan SC) agar konteks tiap
        # pengulangan tetap identik. Kegagalan model = kembali ke perilaku lama.
        try:
            terms.update(_normalize_expanded(expander(query)))
        except Exception:
            pass
    return terms


def is_relevant(paper: dict, terms: set[str]) -> bool:
    """Sumber dianggap relevan bila menyentuh topik pertanyaan.

    Aturan (dibekukan): frasa (mengandung spasi) cukup 1 kemunculan; kata umum butuh
    2 kemunculan; kata spesifik butuh 2 kemunculan berbeda. Tanpa istilah, semua
    sumber dianggap relevan. Pencocokan tidak peka huruf besar/kecil, dan tanda hubung
    dianggap setara dengan spasi ("retrieval-augmented" == "retrieval augmented").
    """
    if not terms:
        return True
    haystack = _normalize(f"{paper.get('title', '')} {paper.get('abstract', '')}").replace("-", " ")
    # Istilah panjang/teknis dianggap bukti kuat sendiri: "verbalized" atau "confidence"
    # yang muncul di judul sudah menandakan sumbernya menyentuh topik.
    hits = 0
    for term in terms:
        needle = term.lower().replace("-", " ")
        if needle in GENERIC_TERMS:
            if haystack.count(needle) >= 2:
                return True
            continue
        if " " in needle:
            if needle in haystack:
                return True
            continue
        if needle in haystack:
            hits += 1
            if hits >= 2 or needle in STRONG_TERMS:
                return True
    return False


def filter_relevant(papers: list[dict], terms: set[str]) -> tuple[list[dict], list[dict]]:
    """Pisahkan sumber relevan dan yang dibuang (yang dibuang tetap dicatat)."""
    kept, dropped = [], []
    for paper in papers:
        (kept if is_relevant(paper, terms) else dropped).append(paper)
    return kept, dropped


def arxiv_query(query: str, expander: Any = None) -> str:
    """Query arXiv: istilah Inggris paling SPESIFIK dari pertanyaan, maksimal dua.

    Urutan prioritas: frasa spesifik -> kata spesifik -> frasa luas. Di dalam tiap
    tingkat, istilah diurutkan menurut URUTAN KAMUS (bukan alfabetis) dan istilah yang
    hanya muncul di pertanyaan ini didahulukan, supaya pertanyaan berbeda tidak
    menghasilkan query yang sama.

    `expander` diteruskan ke query_terms sebagai cadangan untuk pertanyaan di luar kamus.
    """
    low = _normalize(query)
    specific_phrase: list[tuple[int, str]] = []
    specific_word: list[tuple[int, str]] = []
    broad: list[tuple[int, str]] = []
    order = 0
    for indo, pair in TOPIC_TERMS.items():
        order += 1
        if indo not in low:
            continue
        for term in pair["en"]:
            if term in BROAD_EN:
                broad.append((order, term))
            elif " " in term:
                specific_phrase.append((order, term))
            else:
                specific_word.append((order, term))
    for token in _LATIN_TOKEN.findall(query or ""):
        token_low = token.lower()
        if token_low in _ID_STOPWORDS or token_low in _ID_TOPIC_WORDS or token_low in TOPIC_TERMS:
            continue
        if _looks_technical(token):
            # huruf asli dipertahankan: arXiv peka huruf besar/kecil
            # ("MobileNetV3" menemukan paper aslinya, "mobilenetv3" tidak).
            specific_word.append((0, token))

    # Lapis 2: kamus tidak menghasilkan apa pun -> istilah hasil perluasan model dipakai
    # sebagai query. Frasa lebih dulu (paling spesifik), lalu kata. Diurutkan agar
    # query deterministik (set tidak punya urutan).
    if not (specific_phrase or specific_word or broad) and expander is not None:
        diperluas = sorted(query_terms(query, expander=expander))
        for term in [t for t in diperluas if " " in t][:2]:
            specific_phrase.append((0, term))
        for term in [t for t in diperluas if " " not in t][:2]:
            specific_word.append((0, term))

    for group in (specific_phrase, specific_word, broad):
        picked: list[str] = []
        used_orders: set[int] = set()
        for order, term in sorted(group):
            # satu istilah per padanan kamus, agar dua pertanyaan berbeda tidak
            # menghabiskan kedua slot dengan istilah serumpun (mis. carbon emission
            # + carbon footprint untuk dua pertanyaan energi yang berbeda).
            if term in picked or (order and order in used_orders):
                continue
            picked.append(term)
            used_orders.add(order)
            if len(picked) == 2:
                break
        if picked:
            # Dua istilah digabung dengan OR: AND terlalu ketat dan sering menghasilkan
            # nol/beberapa hasil saja (mis. MobileNetV3 vs MobileNetV2, yang hampir tak
            # pernah disebut bersama dalam satu judul). Relevansi tetap disaring terpisah.
            if len(picked) == 1:
                return f'all:"{picked[0]}"'
            return f'all:"{picked[0]}" OR all:"{picked[1]}"'
    # Tanpa padanan kamus, query asli dipakai. Pertanyaan Inggris cocok dengan isi arXiv;
    # pertanyaan Indonesia memang kurang cocok, tapi hasilnya tetap disaring is_relevant
    # dan kegagalannya tercatat di trace, bukan disembunyikan.
    return query


def english_query_text(query: str, expander: Any = None) -> str:
    """Teks query bahasa Inggris untuk Crossref & OpenAlex.

    Crossref dan OpenAlex tidak mengindeks judul berbahasa Indonesia, jadi mengirim
    pertanyaan apa adanya selalu berakhir 0 hasil (dulu inilah sebabnya Crossref selalu
    kosong). Fungsinya mengumpulkan istilah Inggris dari kamus (atau hasil perluasan
    model bila kamus tidak mengenali pertanyaan) lalu menyusunnya menjadi teks biasa.
    Diurutkan supaya query deterministik dan run dapat diulang.
    """
    terms = query_terms(query, expander=expander)
    # Buang istilah berbahasa Indonesia: Crossref/OpenAlex tak mengindeksnya, jadi
    # kata seperti "bambu"/"kolom" hanya menambah derau dan menurunkan presisi.
    indo = set(TOPIC_TERMS)
    inggris_kamus: set[str] = set()
    for pair in TOPIC_TERMS.values():
        indo.update(pair["id"])
        inggris_kamus.update(pair["en"])
    # Istilah yang sama dalam dua bahasa ("milling", "venturi", "keramik"/"ceramic")
    # TIDAK boleh dibuang: ia sah dipakai sebagai kata kunci Inggris.
    indo -= inggris_kamus
    inggris = {t for t in terms if t not in indo and all(ord(c) < 128 for c in t)}
    # Istilah pendek yang sudah tercakup istilah lebih panjang dibuang
    # ("reinforcement" vs "longitudinal reinforcement") supaya tidak diulang.
    ringkas = sorted(
        (t for t in inggris
         if not any(t != lain and re.search(r"\b" + re.escape(t) + r"\b", lain)
                    for lain in inggris)),
        key=lambda t: (-len(t), t),
    )
    if not ringkas:
        return (query or "").strip()
    # Jaring terakhir: jangan pernah mengirim kata Indonesia ke Crossref/OpenAlex.
    aman = [k for k in ringkas if k.lower() not in _ID_STOPWORDS and k.lower() not in indo]
    if not aman:
        return (query or "").strip()
    return " ".join(aman[:6])


EXPANDER_PROMPT = (
    "Kamu penerjemah istilah untuk pencarian literatur akademik. "
    "Ubah pertanyaan riset berikut menjadi 2-3 istilah pencarian BAHASA INGGRIS "
    "yang paling spesifik dan lazim dipakai judul paper ilmiah (domain apa pun: "
    "teknik, kesehatan, pertanian, sosial, ekonomi, komputer). "
    "Balas HANYA JSON array of strings, tanpa penjelasan. Contoh: [\"organic fertilizer\", \"rice yield\"]"
)


def make_llm_expander(chat: Any) -> Any:
    """Bungkus fungsi `chat(messages)->str` menjadi expander istilah (Lapis 2).

    Dipakai HANYA bila kamus tidak mengenali pertanyaan, sehingga pertanyaan di luar
    kamus tetap terarah dan sistem dapat menjawab bidang apa pun. Desain tetap menjaga
    validitas eksperimen: satu panggilan per run (bukan per pengulangan self-consistency),
    keluaran di-cache oleh pemanggil, dan kegagalan apa pun dikembalikan sebagai list
    kosong sehingga pencarian kembali ke perilaku lama (ditandai unguided_search).
    """
    def expander(question: str) -> list[str]:
        try:
            raw = chat([{"role": "user", "content": f"{EXPANDER_PROMPT}\n\nPertanyaan riset: {question}"}])
        except Exception:
            return []
        match = re.search(r"```(?:json)?\s*([\s\S]*?)```", raw or "")
        text = (match.group(1) if match else (raw or "")).strip()
        # ambil array JSON pertama yang muncul, abaikan teks basa-basi model
        arr = re.search(r"\[[\s\S]*?\]", text)
        if not arr:
            return []
        try:
            import json as _json
            data = _json.loads(arr.group(0))
        except (TypeError, ValueError):
            return []
        if not isinstance(data, list):
            return []
        return [str(item) for item in data if isinstance(item, (str, int, float))]
    return expander


# =====================================================================
# arXiv — preprint CS/ML/AI
# =====================================================================
def search_arxiv(query: str, max_results: int = 4) -> list[dict]:
    """API resmi arXiv (Atom XML). Referensi: export.arxiv.org/api/query.

    `query` boleh sudah berbentuk siap pakai (`all:"..."` dari arxiv_query) atau teks
    biasa. Teks biasa diberi `all:` dan kutipnya dibuang; query siap pakai dipakai apa
    adanya agar frasa (spasi) tetap utuh.
    """
    if "all:" in query:
        q = query.strip()
    else:
        q = "all:" + re.sub(r'[&"+]', " ", query).strip()
    url = (
        "https://export.arxiv.org/api/query"
        f"?search_query={q}&start=0&max_results={max_results}"
        "&sortBy=relevance"
    )
    with _client() as c:
        resp = c.get(url)
        resp.raise_for_status()
    root = ET.fromstring(resp.text)
    out = []
    for entry in root.findall(f"{_ATOM}entry"):
        arxiv_id = _clean(entry.findtext(f"{_ATOM}id", ""))
        summary = _clean(entry.findtext(f"{_ATOM}summary", ""))
        # Atom mengembalikan id sebagai URL ("http://arxiv.org/abs/1802.03500v1"); kalau
        # bentuknya id telanjang, lengkapi jadi URL agar tautan selalu bisa dibuka.
        tautan = arxiv_id
        if arxiv_id and not arxiv_id.startswith("http"):
            tautan = f"https://arxiv.org/abs/{arxiv_id}"
        out.append({
            "title": _clean(entry.findtext(f"{_ATOM}title", "")),
            "authors": [
                _clean(a.findtext(f"{_ATOM}name", ""))
                for a in entry.findall(f"{_ATOM}author")
            ][:6],
            "year": (entry.findtext(f"{_ATOM}published", "") or "")[:4],
            "url": tautan,
            "venue": "arXiv",
            "abstract": summary[:600] if summary else "",
        })
    return [p for p in out if p["title"]]


# =====================================================================
# Crossref — jurnal internasional bereputasi (ber-DOI)
# =====================================================================
def search_crossref(query: str, max_results: int = 4) -> list[dict]:
    """API publik Crossref. Filter type=journal-article + minimal 5 sitasi
    agar hanya artikel jurnal yang sudah diakui (is-referenced-by-count)."""
    url = "https://api.crossref.org/works"
    params = {
        "query": query,
        "rows": max_results * 3,          # ambil lebih banyak, sift manual
        "select": "title,author,issued,DOI,container-title,is-referenced-by-count,URL,abstract",
        "filter": "type:journal-article",
        "sort": "relevance",
    }
    with _client() as c:
        resp = c.get(url, params=params)
        resp.raise_for_status()
    items = (resp.json().get("message") or {}).get("items") or []
    out = []
    for it in items:
        cited = int(it.get("is-referenced-by-count") or 0)
        if cited < 5:                      # belum terbukti diakui -> buang
            continue
        year = ((it.get("issued") or {}).get("date-parts") or [[None]])[0][0]
        out.append({
            "title": _clean((it.get("title") or [""])[0]),
            "authors": [
                _clean(f"{a.get('given','')} {a.get('family','')}").strip()
                for a in (it.get("author") or [])[:6]
            ],
            "year": str(year) if year else "",
            "url": it.get("URL") or f"https://doi.org/{it.get('DOI','')}",
            "venue": _clean((it.get("container-title") or [""])[0]) or "Crossref",
            "cited_by": cited,
            "abstract": _clean(re.sub(r"<[^>]+>", " ", it.get("abstract") or ""))[:600],
        })
        if len(out) >= max_results:
            break
    return out


# =====================================================================
# OpenAlex — indeks terbuka terluas (termasuk artikel Indonesia)
# =====================================================================
def _abstract_openalex(inv: dict | None, max_words: int = 100) -> str:
    """Rekonstruksi abstrak dari inverted index OpenAlex
    (format {token: [posisi]}). Return "" bila kosong/gagal."""
    if not inv:
        return ""
    try:
        positions: list[tuple[int, str]] = []
        for token, idxs in inv.items():
            for i in idxs:
                positions.append((i, token))
        positions.sort()
        return _clean(" ".join(t for _, t in positions[:max_words]))
    except Exception:
        return ""


def search_openalex(query: str, max_results: int = 4) -> list[dict]:
    """API publik OpenAlex. Cakupan paling luas; cover jurnal Indonesia yang
    terindeks internasional (pengganti GARUDA/SINTA yang API publiknya tidak
    stabil dan tidak resmi untuk akses programatik)."""
    url = "https://api.openalex.org/works"
    params = {
        "search": query,
        "per-page": max_results * 3,
        "select": "title,publication_year,doi,cited_by_count,primary_location,authorships,abstract_inverted_index",
        "sort": "relevance_score:desc",
    }
    with _client() as c:
        resp = c.get(url, params=params)
        resp.raise_for_status()
    results = (resp.json() or {}).get("results") or []
    out = []
    for it in results:
        if int(it.get("cited_by_count") or 0) < 5:
            continue
        loc = it.get("primary_location") or {}
        src = (loc.get("source") or {}).get("display_name") or "OpenAlex"
        out.append({
            "title": _clean(it.get("title") or ""),
            "authors": [
                _clean(a.get("author", {}).get("display_name", ""))
                for a in (it.get("authorships") or [])[:6]
            ],
            "year": str(it.get("publication_year") or ""),
            "url": it.get("doi") or (loc.get("landing_page_url") or ""),
            "venue": _clean(src),
            "cited_by": int(it.get("cited_by_count") or 0),
            "abstract": _abstract_openalex(it.get("abstract_inverted_index")),
        })
        if len(out) >= max_results:
            break
    return out


# =====================================================================
# Agregator multi-provider
# =====================================================================
def _dedup(papers: list[dict]) -> list[dict]:
    seen, out = set(), []
    for p in papers:
        key = re.sub(r"[^a-z0-9]", "", p["title"].lower())[:80]
        if key and key not in seen:
            seen.add(key)
            out.append(p)
    return out


def search_literature(query: str, max_per_provider: int = 4, pause: float = 0.0,
                      expander: Any = None) -> dict:
    """Gabung hasil semua provider. Return dict per provider + flag fallback.

    Tidak pernah raise — error per provider ditelan dan dilaporkan di 'errors'.
    Sumber disaring dulu terhadap istilah topik pertanyaan (lihat is_relevant);
    hitungan mentah tetap dicatat di 'providers_raw' agar dapat dilaporkan
    pada Subbab 4.2.1 (jumlah sumber yang ditolak).

    `pause` menambahkan jeda (detik) antarp penyedia. OpenAlex membalas HTTP 429 bila
    dipanggil terlalu rapat; jalankan dengan pause=1.0 saat mengeksekusi 20 pertanyaan.

    `expander` (Lapis 2) adalah cadangan bila kamus tidak mengenali pertanyaan. Hasilnya
    dihitung SEKALI di sini dan dipakai untuk saringan maupun query arXiv, sehingga satu
    pertanyaan hanya memanggil model sekali.
    """
    # Lapis 2: satu panggilan model per run (di-cache di dict ini) agar query dan
    # saringan memakai istilah yang SAMA dan model tidak dipanggil berulang.
    cache_perluasan: dict[str, set[str]] = {}

    def _terms(text: str) -> set[str]:
        if text not in cache_perluasan:
            cache_perluasan[text] = query_terms(text, expander=expander)
        return cache_perluasan[text]

    terms_awal = _terms(query)
    result: dict[str, Any] = {"providers": {}, "providers_raw": {}, "filtered_out": {},
                              "_raw": {}, "errors": {}, "total": 0,
                              "terms": sorted(terms_awal), "filter_disabled": False,
                              "unguided_search": False}
    english = arxiv_query(query, expander=expander)
    # Crossref & OpenAlex tidak mengenali teks Indonesia -> pakai istilah Inggris.
    teks_inggris = english_query_text(query, expander=expander)
    for position, (name, fn, query_text) in enumerate((
        ("arxiv", search_arxiv, english),
        ("crossref", search_crossref, teks_inggris),
        ("openalex", search_openalex, teks_inggris),
    )):
        if pause and position:
            time.sleep(pause)
        try:
            papers = fn(query_text, max_per_provider)
            result["providers_raw"][name] = len(papers)
            result["total"] += len(papers)
            result["providers"][name] = papers
            result["_raw"][name] = papers
        except Exception as e:  # jangan biarkan satu provider menggagalkan run
            result["errors"][name] = f"{type(e).__name__}: {e}"[:150]
            result["providers"][name] = []
            result["_raw"][name] = []
            result["providers_raw"][name] = 0
    terms = terms_awal
    for name in ("arxiv", "crossref", "openalex"):
        kept, dropped = filter_relevant(result["providers"][name], terms)
        result["providers"][name] = kept
        result["filtered_out"][name] = len(dropped)
    # FAIL-CLOSED (Lapis 3). Dua kasus dibedakan dengan tegas:
    #
    # (a) terms KOSONG = pertanyaan di luar kamus, jadi pencarian tidak terarah: query yang
    #     dikirim ke penyedia adalah teks pertanyaan mentah, dan tanpa istilah saringan
    #     meloloskan SEMUA sumber apa pun bidangnya. Dulu hasil mentah ini tetap disuntik
    #     ke prompt, sehingga pertanyaan teknik sipil bisa dijawab dengan paper AI (lihat
    #     kasus "tulangan longitudinal bambu pada kolom"). Sekarang sumber mentah TIDAK
    #     disuntik, run ditandai 'unguided_search', dan model kembali ke pengetahuannya.
    #     Hitungan mentah tetap dicatat sebagai bahan Subbab 4.2.1.
    # (b) terms ADA tapi membuang semua sumber = sinyal saringannya terlalu ketat, bukan
    #     sumbernya salah. Jaring pengaman lama tetap dipakai: sumber mentah digunakan.
    if not terms:
        result["unguided_search"] = True
        for name in ("arxiv", "crossref", "openalex"):
            result["filtered_out"][name] = len(result["_raw"].get(name, []))
            result["providers"][name] = []
    elif not any(result["providers"].values()) and result["total"]:
        for name in ("arxiv", "crossref", "openalex"):
            result["providers"][name] = result["_raw"].get(name, [])
            result["filtered_out"][name] = 0
        result["filter_disabled"] = True
    # Gabung bergiliran per penyedia (arXiv, Crossref, OpenAlex, arXiv, ...) supaya
    # OpenAlex tidak selalu tersisih ketika prompt hanya memuat 8 sumber pertama.
    merged = _dedup(
        _interleave([
            _order_for_prompt(result["providers"]["arxiv"]),
            _order_for_prompt(result["providers"]["crossref"]),
            _order_for_prompt(result["providers"]["openalex"]),
        ])
    )
    result["merged"] = merged
    result["providers_found"] = {name: len(papers) for name, papers in result["providers"].items()}
    # semua gagal ATAU semua tersaring -> mode lama (pengetahuan model)
    result["fallback_llm"] = not merged
    return result


def _order_for_prompt(papers: list[dict]) -> list[dict]:
    """Sumber berabstrak lebih dulu, urutan asli dipertahankan (stable)."""
    return sorted(papers, key=lambda p: 0 if (p.get("abstract") or "").strip() else 1)


def _interleave(groups: list[list[dict]]) -> list[dict]:
    """Ambil bergiliran dari tiap penyedia supaya tidak ada penyedia yang tersisih."""
    ordered: list[dict] = []
    for index in range(max((len(g) for g in groups), default=0)):
        for group in groups:
            if index < len(group):
                ordered.append(group[index])
    return ordered


def format_for_prompt(papers: list[dict], limit: int = 8) -> str:
    """Format hasil pencarian jadi teks untuk prompt tahap PENCARIAN.

    v1.1: menyertakan abstrak asli (kalau ada) sebagai bahan grounding
    untuk tahap EKSTRAKSI — klaim wajib dikutip verbatim dari abstrak.
    v1.2: sumber berabstrak dipilih lebih dulu, karena ekstraksi wajib
    mengutip verbatim dari abstrak; sumber tanpa abstrak hanya pelengkap.
    """
    if not papers:
        return ""
    lines = []
    for i, p in enumerate(_order_for_prompt(papers)[:limit], 1):
        authors = ", ".join(a for a in p["authors"] if a) or "unknown"
        cited = f" · disitasi {p['cited_by']}x" if p.get("cited_by") else ""
        lines.append(
            f"{i}. {p['title']} ({p.get('year','n.d.')}) — {authors}. "
            f"{p.get('venue','')}{cited}. {p['url']}"
        )
        abstrak = (p.get("abstract") or "").strip()
        if abstrak:
            lines.append(f"   ABSTRAK: {abstrak}")
    return (
        "HASIL PENCARIAN LITERATUR (API akademik real-time):\n"
        + "\n".join(lines)
        + "\n\nPakai HANYA sumber di atas. JANGAN mengarang sumber, judul, atau URL baru "
        "di luar daftar ini; salin title, authors, year, dan url apa adanya. Sumber "
        "tambahan dari pengetahuanmu sering tidak bisa dibuka, jadi tidak dipakai."
    )

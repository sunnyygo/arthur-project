# UQ Agent — Sistem Kuantifikasi Ketidakpastian Langkah-demi-Langkah

Prototipe penelitian TA: *"Sistem Kuantifikasi Ketidakpastian pada Agent Penelitian Otonom Menggunakan Metode Verbalized Confidence dan Self Consistency Sampling"* (FASTIKOM UNSIQ).

## Apa ini
Agent riset 4 tahap (pencarian → ekstraksi → sintesis → penyimpulan) yang setiap langkahnya diukur ketidakpastiannya:
- **Verbalized confidence** — model diminta menyebut angka keyakinan 0–100, diskalakan ke 0–1; gagal baca → nilai netral 0,5
- **Self-consistency** — langkah yang sama diulang 3× dengan konteks identik
- **Pembanding per tahap** — Jaccard judul (pencarian), kesamaan persis klaim (ekstraksi), Jaccard token (sintesis), kesamaan arah kesimpulan (penyimpulan)
- **Skor gabungan** C = 0,4·VC + 0,6·SC (dibekukan sebelum eksperimen)
- **Kategori**: OK (C ≥ 0,75) · PERLU DICEK (0,50 ≤ C < 0,75) · PRIORITAS DICEK (C < 0,50)

Satu langkah = 5 pemanggilan model (1 keluaran asli + 3 pengulangan + 1 elisitasi keyakinan).

## Dua tampilan
- **Pengguna** `GET /` → hanya yang perlu diketahui pengguna: jawaban, tingkat keyakinan
  (cukup yakin / perlu dicek / kurang yakin), panduan verifikasi, dan sumber. Skor VC, SC,
  VC+SC, pengulangan, dan trace tidak pernah dikirim ke klien.
- **Penelitian** `GET /penelitian` (HTTP Basic auth dari `UQ_RESEARCH_USER` /
  `UQ_RESEARCH_PASSWORD` di `.env`) → confidence trace lengkap: VC saja, SC saja, VC + SC per
  langkah, 3 pengulangan, jawaban mentah keyakinan, unduh Confidence Trace (JSON), label
  ground truth, serta analisis 3 pengukuran (ECE, Brier, Precision, Recall, F1, bootstrap).
  Tanpa kredensial: 401; env belum diisi: 503.

## Struktur
```
app/uq.py        # konstanta beku, pembacaan angka keyakinan, 4 pembanding konsistensi, skor, kategori
app/engine.py    # pipeline 4 tahap, pengulangan konteks identik, prompt, trace, backend model + tiruan
app/search.py    # penelusuran arXiv, Crossref, OpenAlex; dedup; penyusunan konteks
app/analysis.py  # ECE, Brier, Precision/Recall/F1, paired cluster bootstrap
app/main.py      # API FastAPI: publik (/) + penelitian privat (/penelitian)
app/static/index.html     # UI pengguna
app/static/research.html  # dashboard penelitian (basic auth)
tests/           # unit test (pytest + node)
e2e_test.py      # uji ujung ke ujung dengan API model sebenarnya
data/questions.json    # 20 pertanyaan penelitian (Tabel 4.1) — bahan uji tetap
```

## Jalankan di VS Code (Windows / macOS / Linux)
1. Install **Python 3.11+**, **Node.js 18+** (untuk uji UI), dan VS Code.
2. Ekstrak ZIP, lalu buka folder **`uq-agent`** di VS Code (`File → Open Folder`).
3. Buka terminal VS Code (`Terminal → New Terminal`), buat virtual environment:

   **Windows PowerShell:**
   ```powershell
   py -3 -m venv .venv
   .\.venv\Scripts\Activate.ps1
   python -m pip install --upgrade pip
   pip install -r requirements.txt
   ```

   **macOS / Linux:**
   ```bash
   python3 -m venv .venv
   source .venv/bin/activate
   python -m pip install --upgrade pip
   pip install -r requirements.txt
   ```

4. Salin `.env.example` menjadi `.env`, isi `UQ_LLM_API_KEY` (Gemini API key) dan ganti
   `UQ_RESEARCH_USER` / `UQ_RESEARCH_PASSWORD`. Tanpa API key, sistem memakai backend tiruan.
5. Jalankan server:
   ```bash
   python -m uvicorn app.main:app --reload
   ```
   Buka `http://127.0.0.1:8000` (pengguna) atau `http://127.0.0.1:8000/penelitian` (penelitian).

## Tes
```bash
python -m pytest tests/ -q        # unit test Python
node --test tests/uq-ui.test.js   # uji UI
python -u e2e_test.py             # uji ujung ke ujung (butuh API key, memakai kuota)
```

## Eksekusi 20 pertanyaan (Tabel 4.9)
1. Buka `/penelitian`, jalankan Q01–Q20 satu kali (daftar di `data/questions.json`).
2. Setiap eksekusi: klik **Unduh Confidence Trace**, simpan sebagai `run_01.json` … `run_20.json`.
3. Riwayat tersimpan di `localStorage` peramban (maks. 50 eksekusi); server tidak menyimpan hasil.
4. Isi kolom ground truth (BENAR/SALAH) lalu **Ekspor CSV perbandingan 3 pengukuran** untuk
   bahan Tabel 4.12–4.16.

## Catatan desain
- Modul UQ adalah penyadap pasif: mengukur tanpa mengubah keluaran agent.
- Konteks tiap pengulangan identik dan tercatat → pengukuran reproducible.
- Penelusuran literatur dijalankan sekali per pertanyaan; hasilnya disuntikkan ke semua pengulangan.
- Temperature 0,7 (wajib > 0; kalau 0, self-consistency selalu 100%).
- Bila seluruh penyedia literatur gagal, pipeline tetap jalan dengan pengetahuan model dan kegagalan tercatat di trace.

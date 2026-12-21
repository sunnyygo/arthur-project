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

## Struktur
```
app/uq.py        # konstanta beku, pembacaan angka keyakinan, 4 pembanding konsistensi, skor, kategori
app/engine.py    # pipeline 4 tahap, pengulangan konteks identik, prompt, trace, backend model + tiruan
app/search.py    # penelusuran arXiv, Crossref, OpenAlex; dedup; penyusunan konteks
app/main.py      # API FastAPI: /api/health, /api/run, /
app/static/index.html  # antarmuka web: panel trace, riwayat localStorage, unduh Confidence Trace
tests/           # 50 unit test (test_uq 23, test_engine 9, test_api 6, test_search 12)
e2e_test.py      # uji ujung ke ujung dengan API model sebenarnya
data/questions.json    # 20 pertanyaan penelitian (Tabel 4.1) — bahan uji tetap
```

## Jalankan di VS Code (Windows / macOS / Linux)
1. Install **Python 3.11+** dan VS Code.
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

4. Salin `.env.example` menjadi `.env`, lalu isi `UQ_LLM_API_KEY` (Gemini API key).
   Default: `UQ_LLM_BASE_URL=https://generativelanguage.googleapis.com/v1beta/openai`,
   `UQ_LLM_MODEL=gemini-3.1-flash-lite`. Tanpa API key, sistem memakai backend tiruan (mock).
5. Jalankan server:
   ```bash
   python -m uvicorn app.main:app --reload
   ```
   Buka `http://127.0.0.1:8000`.

## Tes
```bash
python -m pytest tests/ -q        # 50 unit test
python -u e2e_test.py             # uji ujung ke ujung (butuh API key, memakai kuota)
```

## Eksekusi 20 pertanyaan (Tabel 4.9)
1. Jalankan Q01–Q20 satu kali lewat antarmuka (daftar di `data/questions.json`).
2. Setiap eksekusi: klik **Unduh Confidence Trace**, simpan sebagai `run_01.json` … `run_20.json`.
3. Riwayat tersimpan di `localStorage` peramban (maks. 50 eksekusi); server tidak menyimpan hasil.

## Catatan desain
- Modul UQ adalah penyadap pasif: mengukur tanpa mengubah keluaran agent.
- Konteks tiap pengulangan identik dan tercatat → pengukuran reproducible.
- Penelusuran literatur dijalankan sekali per pertanyaan; hasilnya disuntikkan ke semua pengulangan.
- Temperature 0,7 (wajib > 0; kalau 0, self-consistency selalu 100%).
- Bila seluruh penyedia literatur gagal, pipeline tetap jalan dengan pengetahuan model dan kegagalan tercatat di trace.

# UQ Agent — Sistem Kuantifikasi Ketidakpastian Langkah-demi-Langkah

Prototipe penelitian TA: *"Rancang Bangun Sistem Kuantifikasi Ketidakpastian Langkah-demi-Langkah pada Agent Riset Otonom"* (FASTIKOM UNSIQ).

## Apa ini
Agent riset 4 tahap (pencarian → ekstraksi → sintesis → penyimpulan) yang setiap langkahnya diukur ketidakpastiannya:
- **Verbalized confidence** — model ditanya seberapa yakin (Tian dkk., 2023)
- **Self-consistency** — langkah sama diulang 3× dengan konteks identik
- **Skor gabungan** = 0.4·VC + 0.6·konsistensi (rumus dibekukan sebelum eksperimen)
- **Alert**: ≥0.75 OK · 0.50–0.74 PERLU CEK MANUAL · <0.50 TIDAK PASTI

## Struktur
```
app/uq.py        # modul UQ
app/engine.py    # pipeline 4 tahap + backend OpenAI-compatible
app/main.py      # API FastAPI: publik (/) + penelitian privat (/penelitian)
app/static/      # UI publik dan dashboard penelitian
tests/           # unit test (pytest + node)
.env.example     # contoh konfigurasi lokal — bukan kredensial aktif
```

## Jalankan di VS Code (Windows / macOS / Linux)
1. Install **Python 3.11 atau lebih baru**, **Node.js 18+** (untuk uji UI), dan VS Code.
2. Ekstrak ZIP, lalu buka folder **`uq-agent`** di VS Code (`File → Open Folder`).
3. Buka terminal VS Code (`Terminal → New Terminal`) dan buat virtual environment:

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

4. Salin `.env.example` menjadi `.env`.
   - **Demo gratis tanpa API key:** biarkan `UQ_LLM_API_KEY` kosong. Sistem memakai mock dan tetap bisa dicoba offline (pencarian literatur live aktif bila koneksi tersedia).
   - **Pakai model sungguhan:** isi `UQ_LLM_API_KEY`, `UQ_LLM_BASE_URL`, dan `UQ_LLM_MODEL` dari provider OpenAI-compatible yang kamu pilih. Jangan bagikan atau commit `.env`.
   - Ganti `UQ_RESEARCH_USER` dan `UQ_RESEARCH_PASSWORD` sebelum memakai dashboard privat.
5. Jalankan server:
   ```bash
   python -m uvicorn app.main:app --reload
   ```
   Buka `http://127.0.0.1:8000` untuk UI publik atau `http://127.0.0.1:8000/penelitian` untuk dashboard privat. Stop server dengan `Ctrl+C`.

> Tanpa API key, demo memakai mock; gunakan provider sungguhan untuk jawaban riset bermakna. Endpoint pencarian literatur publik memerlukan koneksi internet.

## Tes
Dari terminal pada folder proyek dengan `.venv` aktif:
```bash
python -m pytest tests/ -q
node --test tests/uq-ui.test.js
```

## Keamanan & konfigurasi
- `.env` berisi rahasia lokal dan tidak dimasukkan ke ZIP atau Git.
- Dashboard penelitian memakai HTTP Basic Auth; ganti user/password contoh sebelum digunakan.
- Server lokal secara default hanya untuk pengembangan. Jangan expose langsung ke internet tanpa HTTPS dan hardening tambahan.
- Hasil riset disimpan pada browser masing-masing, bukan di server.

## Dua tampilan
- **Publik** `GET /` + `POST /api/run` → jawaban, tingkat keyakinan, panduan verifikasi, sumber.
- **Penelitian (privat)** `GET /penelitian` + `POST /api/research/run` + `POST /api/research/compare` → perlu kredensial Basic Auth di `.env`.
- `POST /api/compare` lama dihapus (404).

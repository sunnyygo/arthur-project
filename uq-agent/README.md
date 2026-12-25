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
  (cukup yakin / perlu dicek / kurang yakin), ringkasan keyakinan per tahap (4 tahap, label saja),
  panduan verifikasi, dan sumber. Pengguna juga bisa mengunduh trace versi **teks (.txt)** atau
  **gambar (.svg)**. Skor VC, SC, VC+SC, pengulangan, angka mentah, dan nama model tidak pernah
  dikirim ke klien.
- **Penelitian** `GET /penelitian` (HTTP Basic auth dari `UQ_RESEARCH_USER` /
  `UQ_RESEARCH_PASSWORD` di `.env`) → confidence trace lengkap: VC saja, SC saja, VC + SC per
  langkah, 3 pengulangan, jawaban mentah keyakinan, unduh Confidence Trace (.txt/.svg), label
  ground truth, serta analisis 3 pengukuran (ECE, Brier, Precision, Recall, F1, bootstrap).
  Tanpa kredensial: 401; env belum diisi: 503.

## Struktur
```
app/uq.py        # konstanta beku, pembacaan angka keyakinan, 4 pembanding konsistensi, skor, kategori
app/engine.py    # pipeline 4 tahap, pengulangan konteks identik, prompt, trace, backend model + tiruan
app/search.py    # penelusuran arXiv, Crossref, OpenAlex; dedup; penyusunan konteks
app/analysis.py  # ECE, Brier, Precision/Recall/F1, paired cluster bootstrap
app/reporting.py # kumpulkan trace, Tabel 4.2/4.10–4.16, reliability diagram SVG
app/main.py      # API FastAPI: publik (/) + penelitian privat (/penelitian)
app/static/index.html     # UI pengguna
app/static/research.html  # dashboard penelitian (basic auth)
tests/           # unit test (pytest + node)
scripts/         # alur pengujian Bab IV (lihat di bawah)
e2e_test.py      # uji ujung ke ujung dengan API model sebenarnya
data/questions.json    # 20 pertanyaan penelitian (Tabel 4.1) — bahan uji tetap
```

## Alur pengujian Bab IV (Tabel 4.9)

Semua perintah dijalankan dari folder proyek dengan `.venv` aktif.

```bash
# 1. Uji kering penelusuran — TANPA kuota model. Ganti pertanyaan yang gagal
#    sebelum instrumen dibekukan (catat penggantian di lampiran).
python scripts/dry_run_search.py

# 2. Eksekusi Q01–Q20 → data/runs/run_01.json … run_20.json
#    + data/runs/catatan_eksekusi.csv (tanggal, penyedia berhasil, gangguan)
python scripts/run_batch.py

# 3. Lembar pelabelan → data/labels.csv (kolom skor sengaja disembunyikan)
python scripts/label_sheet.py
#    isi kolom `label` dengan BENAR atau SALAH menurut rubrik Tabel 3.5

# 4. Hitung Tabel 4.2 dan 4.10–4.16 + Gambar 4.1
python scripts/analisis_final.py
```

Keluaran langkah 4 ada di `data/analisis/`: `tabel.md` (tabel siap salin ke Word),
`ringkasan.json` (semua angka untuk dicek ulang), dan `reliability.svg` (Gambar 4.1,
sisipkan ke Word lalu simpan sebagai PNG bila perlu).

Catatan penting:
- `run_batch.py` menolak berjalan bila `.env` belum berisi API key, karena data backend
  tiruan (mock) tidak sah untuk Bab IV.
- Eksekusi yang gagal dicatat di `catatan_eksekusi.csv`; jalankan ulang pertanyaan itu
  (`--only Q07`) tanpa menimpa yang lain.
- Angka Tabel 4.12–4.16 dihitung ulang dari trace + label, jadi bisa diulang kapan saja
  selama instrumen tidak diubah.
- Bootstrap memakai pengambilan sampel ulang per pertanyaan (bukan per langkah), seed 17.

## Penyaringan sumber (bagian instrumen)

Sebelum masuk prompt, sumber disaring terhadap istilah topik pertanyaan
(`app/search.py`: `TOPIC_TERMS`, `is_relevant`, `filter_relevant`). Alasannya, arXiv
nyaris tidak memuat artikel berbahasa Indonesia; tanpa saringan, kata Indonesia yang
dikirim apa adanya membuat arXiv mengembalikan hasil acak yang tetap dihitung "berhasil",
sehingga langkah pencarian bisa SALAH karena datanya — bukan karena model ragu.

Aturan yang dibekukan (tulis di Subbab 3.6/4.2.1):
- Istilah topik diambil dari kamus dua bahasa + istilah teknis yang tertulis di pertanyaan.
- Frasa cukup 1 kemunculan; kata umum butuh 2; kata spesifik butuh 2 kemunculan berbeda.
- Query arXiv memakai istilah Inggris paling spesifik (maks. 2, digabung OR), dan huruf
  asli dipertahankan karena arXiv peka huruf besar/kecil.
- Jumlah sumber mentah (`providers_raw`) dan yang ditolak (`filtered_out`) dicatat di trace,
  jadi Subbab 4.2.1 bisa melaporkan berapa sumber yang dibuang.
- Kamus ini **wajib ikut dibekukan** bersama parameter lain sebelum eksekusi 20 pertanyaan.

## Larangan sumber karangan (grounding)

Dulu model bisa menambah sumber dari pengetahuannya sendiri: prompt tahap pencarian selalu
meminta "kembalikan 3 sumber" (juga saat hasil API kosong), dan `format_for_prompt` secara
eksplisit mengizinkan "maksimal 2 sumber lain". Akibatnya muncul judul dan URL yang tidak
bisa dibuka, mis. `https://jurnal.teknik.ac.id/index.php/jti/article/view/112` dan
`https://jurnal.unimed.ac.id/2022/index.php/jpm/article/view/12345`.

Sekarang:
- Prompt tahap pencarian berbeda menurut ada/tidaknya hasil API (`app/engine.py`:
  `prompt_stage`). Tanpa hasil API, model dilarang mengarang dan boleh menjawab `[]`.
- Sumber yang URL-nya tidak ada di hasil pencarian API **dibuang otomatis**
  (`saring_sumber_palsu`), jadi tidak pernah sampai ke tahap ekstraksi maupun laporan.
- URL arXiv selalu berbentuk tautan lengkap (`https://arxiv.org/abs/...`), bukan id telanjang.
- Dikunci tes: `tests/test_prompt_pencarian.py`, `tests/test_grounding_sumber.py`.

## Jalankan di VS Code (Windows / macOS / Linux)
1. Install **Python 3.11+** dan VS Code.
2. Ambil kode dari GitHub:
   ```bash
   git clone https://github.com/sunnyygo/arthur-project.git
   ```
   Lalu buka folder **`arthur-project/uq-agent`** di VS Code (`File → Open Folder`).
   Untuk memperbarui kode di kemudian hari, cukup:
   ```bash
   git pull
   ```
   Hasil uji yang sudah tersimpan (`data/runs/`, `data/runs_natural/`, `data/laporan/`)
   ikut ter-commit, jadi ikut terbarui tanpa perlu dijalankan ulang.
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
5. Jalankan server — **wajib pakai `--env-file .env`**:
   ```bash
   python -m uvicorn app.main:app --reload --env-file .env
   ```
   Buka `http://127.0.0.1:8000` (pengguna) atau `http://127.0.0.1:8000/penelitian` (penelitian).

   > **Kenapa `--env-file` wajib?** Aplikasi membaca variabel dari lingkungan sistem
   > (`os.environ`), bukan membaca berkas `.env` sendiri. Tanpa `--env-file .env`,
   > halaman `/penelitian` menjawab **503 "Akses penelitian belum dikonfigurasi"** dan
   > model jatuh ke backend tiruan. Server produksi memakai `EnvironmentFile=` pada unit
   > systemd untuk keperluan yang sama.

   Kalau `.env` belum ada sama sekali, salin dulu:
   ```bash
   cp .env.example .env
   ```

## Tes
```bash
python -m pytest tests/ -q        # unit test Python
node --test tests/uq-ui.test.js   # uji UI
python -u e2e_test.py             # uji ujung ke ujung (butuh API key, memakai kuota)
```

## Uji pertanyaan natural (di luar Tabel 4.1)
Pertanyaan uji lintas bidang dijalankan dengan satu perintah. Pertanyaan otomatis
disimpan ke `data/questions_natural.json` (kode `QN##`) lalu langsung dieksekusi,
sehingga selalu memakai sistem terbaru: kamus lintas domain, saringan fail-closed,
dan perluasan istilah oleh model bila kamus tidak mengenali pertanyaan.
Trace-nya tersimpan terpisah di `data/runs_natural/` — **dataset Bab IV tidak tersentuh**.

```bash
python scripts/natural.py "Pengaruh pajak karbon terhadap harga BBM?"   # tambah + jalankan
python scripts/natural.py --add "Pertanyaan lain?"                      # tambah saja
python scripts/natural.py --run                                         # jalankan yang belum ada
python scripts/natural.py --list                                        # lihat daftar
```
Setiap run mencatat `unguided_search` di trace. Nilai `true` berarti pertanyaan itu
tidak terarah (kamus dan perluasan istilah sama-sama gagal); run seperti ini jangan
dihitung sebagai pencarian literatur berhasil pada Subbab 4.2.1.

Untuk meringkas hasilnya jadi tabel siap salin ke laporan (tanpa memanggil model):

```bash
python scripts/ringkas_natural.py
```

Keluaran `data/runs_natural/tabel.md` (siap salin ke Word) dan `ringkasan.json`
(semua angka, untuk diperiksa ulang).

## Lembar label (BENAR/SALAH) untuk analisis

Analisis `analisis_final.py` butuh kolom `label` berisi BENAR/SALAH. Skrip
`label_kerja.py` membuat lembar itu, **tanpa** menampilkan skor (supaya penilaian
tidak terpengaruh angka sistem).

```bash
# dataset penelitian Q01-Q20 (default)
python scripts/label_kerja.py

# uji natural QN01-QN10
python scripts/label_kerja.py --out data/runs_natural --csv data/label_kerja_natural.csv
```

Buka CSV di Excel, isi kolom `label`, simpan, lalu:

```bash
python scripts/analisis_final.py --labels data/label_kerja_natural.csv
```

Kolom `kode` sudah otomatis memetakan trace ke `Q01`–`Q20` atau `QN01`–`QN10`.

## Eksekusi 20 pertanyaan (Tabel 4.9)
1. Buka `/penelitian`, jalankan Q01–Q20 satu kali (daftar di `data/questions.json`).
2. Setiap eksekusi: klik **Trace (.txt)** untuk keterangan yang bisa dibaca, atau **Trace (.svg)**
   untuk gambar (buka di peramban → simpan sebagai PNG untuk lampiran laporan). Tidak ada lagi
   unduhan JSON; server hanya mengubah trace jadi teks/gambar, tanpa menyimpan apa pun.
3. Riwayat tersimpan di `localStorage` peramban (maks. 50 eksekusi); server tidak menyimpan hasil.
4. Isi kolom ground truth (BENAR/SALAH) lalu **Ekspor CSV perbandingan 3 pengukuran** untuk
   bahan Tabel 4.12–4.16.

## Catatan desain
- Modul UQ adalah penyadap pasif: mengukur tanpa mengubah keluaran agent.
- Konteks tiap pengulangan identik dan tercatat → pengukuran reproducible.
- Penelusuran literatur dijalankan sekali per pertanyaan; hasilnya disuntikkan ke semua pengulangan.
- Temperature 0,7 (wajib > 0; kalau 0, self-consistency selalu 100%).
- Bila seluruh penyedia literatur gagal, pipeline tetap jalan dengan pengetahuan model dan kegagalan tercatat di trace.

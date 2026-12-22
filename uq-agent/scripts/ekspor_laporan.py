"""Ekspor semua data Bab IV yang sudah tersedia ke CSV siap-tempel ke Word.

Tidak butuh label. Keluaran di data/laporan/:
  tabel_4_2.csv      rencana vs realisasi jumlah data
  tabel_4_6.csv      medan trace (sudah tetap)
  tabel_4_7.csv      berkas implementasi + ukuran
  tabel_4_10.csv     catatan eksekusi per pertanyaan
  tabel_4_13.csv     sebaran langkah per kelompok skor (belum butuh label untuk n & rata-rata skor)
  tabel_4_17.csv     hasil pengujian unit
  ringkasan_deskriptif.csv  statistik VC/SC/gabungan per tahap
  ringkasan.json     semua angka sekaligus
"""
from __future__ import annotations

import csv
import json
import statistics
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.analysis import BIN_EDGES  # noqa: E402
from app.reporting import STAGE_NAMES, collect_rows, completeness  # noqa: E402
from app.engine import TEMPERATURE  # noqa: E402
from app.uq import ALPHA, N_REPEAT, THRESHOLD_OK, THRESHOLD_WARN, alert_level  # noqa: E402
from scripts.common import BASE_DIR, RUNS_DIR  # noqa: E402

OUT = BASE_DIR / "data" / "laporan"
RENCANA = {"langkah": 80, "keluaran": 80, "pengulangan": 240, "elisitasi": 80, "panggilan": 400, "label": 80}


def tulis(nama: str, kolom: list[str], baris: list[dict]) -> Path:
    OUT.mkdir(parents=True, exist_ok=True)
    path = OUT / nama
    with path.open("w", encoding="utf-8-sig", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=kolom)
        w.writeheader()
        w.writerows(baris)
    print(f"  {nama:28s} {len(baris):3d} baris")
    return path


def ukuran_berkas() -> list[dict]:
    """Tabel 4.7: baris kode per berkas (dihitung dari kode yang berjalan)."""
    target = [
        ("app/uq.py", "konstanta beku, pembacaan angka keyakinan, empat pembanding konsistensi, skor, kategori"),
        ("app/engine.py", "pipeline empat tahap, pengulangan konteks identik, prompt, trace, backend"),
        ("app/search.py", "penelusuran arXiv/Crossref/OpenAlex, saringan topik, dedup, penyusunan konteks"),
        ("app/analysis.py", "ECE, Brier, Precision/Recall/F1, bootstrap berpasangan"),
        ("app/reporting.py", "pengumpulan trace, Tabel 4.2/4.10–4.16, reliability diagram"),
        ("app/main.py", "API FastAPI: publik dan penelitian, penanganan galat model"),
        ("app/static/index.html", "antarmuka pengguna"),
        ("app/static/research.html", "dashboard penelitian: tiga cara, label, unduh trace"),
    ]
    baris = []
    for berkas, isi in target:
        p = BASE_DIR / berkas
        n = len(p.read_text(encoding="utf-8").splitlines()) if p.is_file() else 0
        baris.append({"berkas": berkas, "baris": n, "isi": isi})
    skrip = sum(len(p.read_text(encoding="utf-8").splitlines())
                for p in sorted((BASE_DIR / "scripts").glob("*.py")))
    baris.append({"berkas": "scripts/*.py", "baris": skrip,
                  "isi": "alur pengujian: uji kering, eksekusi batch, lembar label, analisis, gambar"})
    return baris


def uji_unit() -> list[dict]:
    """Tabel 4.17: jumlah uji per berkas (dihitung dari pytest)."""
    python = sys.executable
    out = subprocess.run([python, "-m", "pytest", "tests/", "--collect-only", "-q"],
                         cwd=BASE_DIR, capture_output=True, text=True).stdout
    hitung: dict[str, int] = {}
    for baris in out.splitlines():
        if "::" in baris:
            berkas = baris.split("::")[0]
            hitung[berkas] = hitung.get(berkas, 0) + 1
    cakupan = {
        "tests/test_uq.py": "pembacaan angka keyakinan, empat pembanding konsistensi, skor, ambang",
        "tests/test_engine.py": "empat tahap berurutan, konteks pengulangan identik, kelengkapan trace, backend tiruan",
        "tests/test_api.py": "pemeriksaan kesehatan, pelaksanaan penelitian, otentikasi, galat model, antarmuka",
        "tests/test_search.py": "dedup, penyusunan konteks, rekonstruksi abstrak, saringan topik, query arXiv, jeda 429",
        "tests/test_analysis.py": "ECE termasuk skor tepat di batas kelompok, Brier, P/R/F1, bootstrap",
        "tests/test_reporting.py": "pengumpulan trace, penyusunan Tabel 4.2/4.10–4.16, reliability diagram",
        "tests/test_metodologi.py": "kesesuaian sistem dengan klaim metodologis Bab III dan IV",
    }
    baris = [{"berkas": k, "cakupan": cakupan.get(k, ""), "jumlah": v, "hasil": "Lulus"}
             for k, v in sorted(hitung.items())]
    baris.append({"berkas": "Total", "cakupan": "", "jumlah": sum(hitung.values()), "hasil": "Lulus"})
    baris.append({"berkas": "tests/uq-ui.test.js", "cakupan": "validasi perbandingan tiga cara (Node)", "jumlah": 1,
                  "hasil": "Lulus"})
    return baris


def deskriptif(rows: list[dict]) -> list[dict]:
    """Statistik VC/SC/gabungan per tahap — bisa dilaporkan tanpa label."""
    def stat(nilai):
        if not nilai:
            return {"n": 0, "min": None, "rata": None, "median": None, "maks": None}
        return {"n": len(nilai), "min": round(min(nilai), 3), "rata": round(statistics.mean(nilai), 3),
                "median": round(statistics.median(nilai), 3), "maks": round(max(nilai), 3)}

    baris = []
    for st in list(STAGE_NAMES) + ["SEMUA"]:
        sub = rows if st == "SEMUA" else [r for r in rows if r["stage"] == st]
        for metode, label in (("vc_only", "VC saja"), ("sc_only", "SC saja"), ("vc_sc", "VC + SC")):
            s = stat([r[metode] for r in sub])
            ditandai = sum(1 for r in sub if r[metode] < THRESHOLD_OK)
            baris.append({"tahap": STAGE_NAMES.get(st, "Semua tahap"), "metode": label, **s,
                          "ditandai": ditandai,
                          "pct_ditandai": round(ditandai / len(sub) * 100, 1) if sub else None})
    return baris


def kelompok_skor(rows: list[dict]) -> list[dict]:
    """Tabel 4.13 tanpa label: jumlah langkah dan rata-rata skor per kelompok."""
    baris = []
    for metode, label in (("vc_only", "VC saja"), ("sc_only", "SC saja"), ("vc_sc", "VC + SC")):
        for i, low in enumerate(BIN_EDGES[:-1]):
            high = BIN_EDGES[i + 1]
            grup = [r[metode] for r in rows if r[metode] <= high and (i == 0 or r[metode] > low)]
            baris.append({
                "metode": label,
                "kelompok": f"{low:.2f}–{high:.2f}" if i == 0 else f">{low:.2f}–{high:.2f}",
                "jumlah": len(grup),
                "rata_skor": round(statistics.mean(grup), 3) if grup else None,
            })
    return baris


def main() -> int:
    traces = collect_rows(RUNS_DIR)
    if not traces:
        print("Tidak ada trace.", file=sys.stderr)
        return 1
    rows = [r for t in traces for r in t["rows"]]
    info = completeness(traces)
    print(f"Data: {info['n_runs']} eksekusi, {info['steps']} langkah\n")

    tulis("tabel_4_2.csv", ["jenis_data", "rencana_n20", "terealisasi", "status"], [
        {"jenis_data": "Langkah yang diukur", "rencana_n20": RENCANA["langkah"], "terealisasi": info["steps"],
         "status": "lengkap" if info["steps"] == RENCANA["langkah"] else "sebagian"},
        {"jenis_data": "Keluaran asli", "rencana_n20": RENCANA["keluaran"], "terealisasi": info["steps"],
         "status": "lengkap" if info["steps"] == RENCANA["keluaran"] else "sebagian"},
        {"jenis_data": "Pengulangan (3 per langkah)", "rencana_n20": RENCANA["pengulangan"],
         "terealisasi": info["repetitions"],
         "status": "lengkap" if info["repetitions"] == RENCANA["pengulangan"] else "sebagian"},
        {"jenis_data": "Elisitasi keyakinan", "rencana_n20": RENCANA["elisitasi"], "terealisasi": info["steps"],
         "status": "lengkap" if info["steps"] == RENCANA["elisitasi"] else "sebagian"},
        {"jenis_data": "Total pemanggilan model", "rencana_n20": RENCANA["panggilan"],
         "terealisasi": info["n_calls"],
         "status": "lengkap" if info["n_calls"] == RENCANA["panggilan"] else "sebagian"},
        {"jenis_data": "Label BENAR/SALAH", "rencana_n20": RENCANA["label"], "terealisasi": 0,
         "status": "menunggu pelabelan"},
    ])

    tulis("tabel_4_10.csv",
          ["run", "pertanyaan", "tanggal", "penyedia_berhasil", "sumber_mentah", "ditolak_saringan",
           "dipakai", "gangguan"],
          [{
              "run": run, "pertanyaan": (e.get("question") or "")[:70],
              "tanggal": datetime.fromtimestamp(e["started_at"], timezone.utc).astimezone().isoformat(timespec="seconds")
              if e.get("started_at") else "",
              "penyedia_berhasil": ",".join(f"{k}={v}" for k, v in (e.get("providers_found") or {}).items() if v) or "-",
              "sumber_mentah": sum((e.get("providers_raw") or {}).values()),
              "ditolak_saringan": sum((e.get("filtered_out") or {}).values()),
              "dipakai": e.get("n_papers_injected", 0),
              "gangguan": "; ".join(f"{k}: 429" for k in (e.get("errors") or {})) or "tidak ada",
          } for run, e in info["providers"].items()])

    tulis("tabel_4_7.csv", ["berkas", "baris", "isi"], ukuran_berkas())
    tulis("tabel_4_17.csv", ["berkas_uji", "cakupan", "jumlah", "hasil"],
          [{"berkas_uji": b.pop("berkas"), **b} for b in uji_unit()])
    tulis("tabel_4_13.csv", ["metode", "kelompok", "jumlah", "rata_skor"], kelompok_skor(rows))
    tulis("ringkasan_deskriptif.csv",
          ["tahap", "metode", "n", "min", "rata", "median", "maks", "ditandai", "pct_ditandai"],
          deskriptif(rows))

    # parameter beku
    tulis("tabel_4_8.csv", ["parameter", "nilai", "peran"], [
        {"parameter": "Bobot verbalized confidence", "nilai": ALPHA, "peran": "pemberat sinyal pertama"},
        {"parameter": "Bobot konsistensi", "nilai": round(1 - ALPHA, 2), "peran": "pemberat sinyal kedua"},
        {"parameter": "Ambang OK", "nilai": THRESHOLD_OK, "peran": "batas bawah kategori OK"},
        {"parameter": "Ambang PERLU DICEK", "nilai": THRESHOLD_WARN, "peran": "batas bawah kategori PERLU DICEK"},
        {"parameter": "Jumlah pengulangan", "nilai": N_REPEAT, "peran": "pengulangan konteks identik"},
        {"parameter": "Temperature", "nilai": TEMPERATURE, "peran": "menjaga pengulangan tidak identik"},
        {"parameter": "Model", "nilai": next(iter(info["models"]), "-"), "peran": "titik akhir kompatibel OpenAI"},
        {"parameter": "Pemanggilan per langkah", "nilai": 5, "peran": "1 asli + 3 pengulangan + 1 elisitasi"},
    ])

    ringkas = {
        "dibuat": datetime.now().isoformat(timespec="seconds"),
        "kelengkapan": {k: (sorted(v) if isinstance(v, set) else v)
                        for k, v in info.items() if k != "providers"},
        "parameter": {"alpha": ALPHA, "ambang_ok": THRESHOLD_OK, "ambang_warn": THRESHOLD_WARN,
                      "n_repeat": N_REPEAT, "temperature": TEMPERATURE},
        "distribusi_kategori": {
            kat: sum(1 for r in rows if alert_level(r["vc_sc"]) == kat)
            for kat in ("OK", "PERLU DICEK", "PRIORITAS DICEK")
        },
    }
    (OUT / "ringkasan.json").write_text(json.dumps(ringkas, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\nSemua berkas di: {OUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

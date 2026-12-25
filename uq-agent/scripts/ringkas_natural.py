"""Ringkas hasil trace pertanyaan uji natural (QN##) jadi tabel siap lapor.

Fokusnya INSTRUMEN, bukan akurasi: berapa paper berhasil diambil per penyedia,
apakah pencarian terarah, dan skor tiap tahap. Tidak memanggil model, semua angka
dihitung ulang dari berkas trace sehingga bisa diperiksa ulang.

Contoh:
    python scripts/ringkas_natural.py
    python scripts/ringkas_natural.py --out data/runs_natural
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR))

from scripts.common import BASE_DIR as _BASE  # noqa: E402,F401

BERKAS = BASE_DIR / "data" / "questions_natural.json"
FOLDER = BASE_DIR / "data" / "runs_natural"


def baca_trace(folder: Path) -> list[dict]:
    """Ambil semua run_NN.json, urut nomor."""
    hasil = []
    for path in folder.glob("run_*.json"):
        nomor = "".join(c for c in path.stem.split("_")[-1] if c.isdigit())
        if not nomor:
            continue
        try:
            hasil.append((int(nomor), json.loads(path.read_text(encoding="utf-8"))))
        except (OSError, ValueError):
            continue
    return [t for _, t in sorted(hasil)]


def baris(trace: dict) -> dict:
    """Ringkas satu trace: pencarian + skor tahap."""
    langkah = trace.get("steps") or []
    lit = (langkah[0].get("literature_search") or {}) if langkah else {}
    skor = {s.get("stage"): round(float(s.get("score") or 0), 4) for s in langkah}
    penyedia = lit.get("providers_found") or {}
    return {
        "pertanyaan": trace.get("question") or trace.get("scenario") or "",
        "terarah": not bool(lit.get("unguided_search")),
        "paper_dipakai": int(lit.get("n_papers_injected") or 0),
        "arxiv": int(penyedia.get("arxiv") or 0),
        "crossref": int(penyedia.get("crossref") or 0),
        "openalex": int(penyedia.get("openalex") or 0),
        "gangguan": "; ".join(f"{k}: {v}" for k, v in (lit.get("errors") or {}).items()),
        **skor,
    }


def tabel_markdown(rows: list[dict]) -> str:
    kolom = ["pertanyaan", "terarah", "paper_dipakai", "arxiv", "crossref", "openalex",
             "pencarian", "ekstraksi", "sintesis", "penyimpulan"]
    garis = "| No | " + " | ".join(kolom) + " |"
    pisah = "|" + "---|" * (len(kolom) + 1)
    isi = []
    for i, r in enumerate(rows, start=1):
        nilai = [
            r["pertanyaan"][:60],
            "ya" if r["terarah"] else "**tidak**",
            str(r["paper_dipakai"]), str(r["arxiv"]), str(r["crossref"]), str(r["openalex"]),
            f"{r.get('pencarian', 0):.2f}", f"{r.get('ekstraksi', 0):.2f}",
            f"{r.get('sintesis', 0):.2f}", f"{r.get('penyimpulan', 0):.2f}",
        ]
        isi.append(f"| {i} | " + " | ".join(nilai) + " |")
    return "\n".join([garis, pisah, *isi])


def ringkasan(rows: list[dict]) -> dict:
    n = len(rows)
    terarah = sum(1 for r in rows if r["terarah"])
    pakai = sum(1 for r in rows if r["paper_dipakai"] > 0)
    per_tahap = {}
    for tahap in ("pencarian", "ekstraksi", "sintesis", "penyimpulan"):
        nilai = [r[tahap] for r in rows if r.get(tahap) is not None]
        per_tahap[tahap] = round(sum(float(v) for v in nilai) / len(nilai), 4) if nilai else None
    return {
        "jumlah_pertanyaan": n,
        "pencarian_terarah": terarah,
        "pencarian_tak_terarah": n - terarah,
        "run_dapat_sumber": pakai,
        "total_paper_dipakai": sum(r["paper_dipakai"] for r in rows),
        "rata_skor_per_tahap": per_tahap,
    }


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--out", help="folder trace (default data/runs_natural)")
    args = p.parse_args(argv)

    folder = Path(args.out) if args.out else FOLDER
    traces = baca_trace(folder)
    if not traces:
        print(f"Belum ada trace di {folder}")
        return 1

    rows = [baris(t) for t in traces]
    angka = ringkasan(rows)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "ringkasan.json").write_text(
        json.dumps({"ringkasan": angka, "per_pertanyaan": rows}, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8")
    markdown = tabel_markdown(rows)
    (folder / "tabel.md").write_text(markdown + "\n", encoding="utf-8")

    print(markdown)
    print()
    print(f"terarah {angka['pencarian_terarah']}/{angka['jumlah_pertanyaan']}"
          f" | dapat sumber {angka['run_dapat_sumber']}"
          f" | total paper {angka['total_paper_dipakai']}")
    print(f"hasil: {folder / 'ringkasan.json'} dan {folder / 'tabel.md'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

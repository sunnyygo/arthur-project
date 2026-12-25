"""Buat lembar pelabelan versi ramah-peneliti: 1 baris = 1 langkah, URL sumber terpisah.

Keluaran: data/label_kerja.csv (dibuka di Excel). Kolom skor SENGAJA tidak ada.
Isi kolom `label` dengan BENAR atau SALAH, simpan, lalu jalankan analisis_final.py
dengan --labels data/label_kerja.csv
"""
from __future__ import annotations

import csv
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.reporting import collect_rows  # noqa: E402
from scripts.common import BASE_DIR, RUNS_DIR  # noqa: E402

OUT = BASE_DIR / "data" / "label_kerja.csv"
KOLOM = ["no", "kode", "run_id", "step_index", "stage", "pertanyaan",
         "keluaran", "judul_sumber", "url_sumber", "catatan", "label"]


def _sumber(teks: str) -> list[dict]:
    """Ambil daftar sumber dari keluaran tahap pencarian (JSON)."""
    if not isinstance(teks, str):
        return []
    blok = re.search(r"```(?:json)?\s*([\s\S]*?)```", teks)
    raw = (blok.group(1) if blok else teks).strip()
    if not raw.startswith(("[", "{")):
        return []
    try:
        data = json.loads(raw)
    except ValueError:
        return []
    return data if isinstance(data, list) else [data]


def main(argv: list[str] | None = None) -> int:
    import argparse
    import hashlib
    import json as _json

    p = argparse.ArgumentParser(
        description="Buat lembar pelabelan versi ramah-peneliti (1 baris = 1 langkah).",
        formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--out", default=str(RUNS_DIR),
                   help="folder trace (default data/runs = dataset penelitian)")
    p.add_argument("--csv", default=str(OUT),
                   help="berkas CSV keluaran (default data/label_kerja.csv)")
    args = p.parse_args(argv)

    folder = Path(args.out)
    keluar = Path(args.csv)

    # peta pertanyaan -> kode (Q01..Q20 penelitian, QN## uji natural), lewat scenario_id
    kode_peta: dict[str, str] = {}
    for nama_berkas in ("questions.json", "questions_natural.json"):
        path = BASE_DIR / "data" / nama_berkas
        if not path.is_file():
            continue
        try:
            daftar = _json.loads(path.read_text(encoding="utf-8"))
        except ValueError:
            continue
        for q in daftar:
            sid = hashlib.sha256(q["question"].strip().encode("utf-8")).hexdigest()[:16]
            kode_peta[sid] = q["id"]

    traces = collect_rows(folder)
    if not traces:
        print(f"Tidak ada trace di {folder}", file=sys.stderr)
        return 1
    nomor = 0
    baris = []
    for trace in traces:
        # sumber berasal dari tahap pencarian trace yang sama; dipakai ulang untuk
        # semua langkah dalam run ini agar tiap baris tetap punya rujukan.
        judul = url = ""
        for row in trace["rows"]:
            if row["stage"] == "pencarian":
                sumber = _sumber(row["output"])
                judul = " | ".join(str(s.get("title", ""))[:70] for s in sumber[:3])
                url = " | ".join(str(s.get("url", "")) for s in sumber[:3] if s.get("url"))
                break
        for row in trace["rows"]:
            nomor += 1
            kode = kode_peta.get(row["scenario_id"], row["scenario_id"][:6])
            keluaran = " ".join(str(row["output"]).split())[:700]
            baris.append({
                "no": nomor, "kode": kode, "run_id": row["run_id"],
                "step_index": row["step_index"], "stage": row["stage"],
                "pertanyaan": row["question"], "keluaran": keluaran,
                "judul_sumber": judul, "url_sumber": url,
                "catatan": "", "label": "",
            })
    keluar.parent.mkdir(parents=True, exist_ok=True)
    with keluar.open("w", encoding="utf-8-sig", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=KOLOM)
        w.writeheader()
        w.writerows(baris)
    print(f"Lembar kerja: {keluar}  ({len(baris)} langkah)")
    print("Buka di Excel, isi kolom `label` (BENAR/SALAH). Kolom skor sengaja tidak ada.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

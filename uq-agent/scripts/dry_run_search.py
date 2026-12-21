"""Uji kering penelusuran literatur untuk Q01–Q20 — TANPA memakai kuota model.

Langkah persiapan Subbab 4.2.1/4.2.2: sebelum instrumen dibekukan, pastikan tiap pertanyaan
punya cukup sumber relevan yang abstraknya terbaca (minimal 3). Pertanyaan yang gagal diganti
sekarang, bukan setelah hasilnya terlihat.

Contoh:
    python scripts/dry_run_search.py
    python scripts/dry_run_search.py --min-abstrak 3 --out data/dry_run.csv
"""
from __future__ import annotations

import argparse
import csv
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.search import format_for_prompt, search_literature  # noqa: E402
from scripts.common import BASE_DIR, questions  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--min-abstrak", type=int, default=3, help="minimal sumber berabstrak di 8 teratas")
    parser.add_argument("--out", default=str(BASE_DIR / "data" / "dry_run_search.csv"))
    parser.add_argument("--pause", type=float, default=1.5,
                        help="jeda antar pertanyaan (detik) agar OpenAlex tidak 429")
    parser.add_argument("--only", help="daftar kode dipisah koma, mis. Q06,Q19")
    args = parser.parse_args(argv)

    wanted = {c.strip().upper() for c in args.only.split(",")} if args.only else None
    items = [q for q in questions() if not wanted or q["id"].upper() in wanted]
    rows = []
    print(f"Uji kering penelusuran {len(items)} pertanyaan (tanpa pemanggilan model)…")
    for position, item in enumerate(items):
        if position:
            time.sleep(args.pause)      # OpenAlex membalas 429 bila dipanggil terlalu rapat
        lit = search_literature(item["question"])
        teks = format_for_prompt(lit["merged"])
        di_prompt = [ln for ln in teks.splitlines() if "ABSTRAK:" in ln]
        providers = {k: len(v) for k, v in lit["providers"].items()}
        row = {
            "kode": item["id"],
            "bidang": item["bidang"],
            "tingkat": item["tingkat"],
            "arxiv": providers.get("arxiv", 0),
            "crossref": providers.get("crossref", 0),
            "openalex": providers.get("openalex", 0),
            "total": lit["total"],
            "setelah_dedup": len(lit["merged"]),
            "berabstrak_di_prompt": len(di_prompt),
            "lolos": "ya" if len(di_prompt) >= args.min_abstrak else "TIDAK",
            "galat": "; ".join(f"{k}: {v[:60]}" for k, v in lit["errors"].items()),
        }
        rows.append(row)
        print(f"{item['id']} {providers} dedup={row['setelah_dedup']} "
              f"abstrak={row['berabstrak_di_prompt']} → {row['lolos']}")

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)

    gagal = [r["kode"] for r in rows if r["lolos"] == "TIDAK"]
    print(f"\nTersimpan: {out}")
    if gagal:
        print(f"PERHATIAN: {len(gagal)} pertanyaan belum cukup sumber berabstrak: {', '.join(gagal)}")
        print("Ganti pertanyaannya sekarang (sebelum pembekuan) dan catat di lampiran.")
        return 1
    print("Semua pertanyaan memenuhi syarat minimal sumber berabstrak.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

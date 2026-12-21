"""Buat lembar pelabelan ground truth dari trace yang sudah dikumpulkan (Tabel 4.9 langkah 7).

Kolom skor SENGAJA tidak disertakan agar penilaian tidak terpengaruh skor. Isi kolom `label`
dengan BENAR atau SALAH menurut rubrik Tabel 3.5, lalu jalankan analisis_final.py.

Contoh:
    python scripts/label_sheet.py                       # data/labels.csv
    python scripts/label_sheet.py --out data/labels.csv
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.reporting import collect_rows, completeness, write_label_sheet  # noqa: E402
from scripts.common import BASE_DIR, RUNS_DIR  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--runs", default=str(RUNS_DIR), help="direktori berkas trace")
    parser.add_argument("--out", default=str(BASE_DIR / "data" / "labels.csv"))
    args = parser.parse_args(argv)

    traces = collect_rows(args.runs)
    if not traces:
        print(f"Belum ada trace di {args.runs}. Jalankan run_batch.py dulu.", file=sys.stderr)
        return 1
    info = completeness(traces)
    if info["steps"] != len(traces) * 4:
        print(f"PERHATIAN: {info['steps']} langkah dari {info['n_runs']} eksekusi "
              f"(seharusnya {info['n_runs'] * 4}); ada trace yang tidak lengkap.", file=sys.stderr)
    path = write_label_sheet(traces, args.out)
    print(f"Lembar pelabelan: {path}\n  {info['n_runs']} eksekusi · {info['steps']} langkah")
    print("Isi kolom `label` dengan BENAR atau SALAH, lalu jalankan: python scripts/analisis_final.py")
    print("Saran: jangan melihat skor saat melabeli (kolom skor memang tidak disertakan).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

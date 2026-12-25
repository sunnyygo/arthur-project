"""Satu perintah untuk pertanyaan natural apa pun: tambah ke berkas uji, lalu jalankan.

Tujuan: setiap pertanyaan baru otomatis memakai sistem terbaru (kamus lintas domain,
fail-closed, dan perluasan istilah oleh model) tanpa perlu menyentuh kode lagi.

Contoh:
    python scripts/natural.py "Bagaimana pengaruh pajak karbon terhadap harga BBM?"  # tambah + jalankan
    python scripts/natural.py --add "Pertanyaan lain?"                                # tambah saja
    python scripts/natural.py --run                                                   # jalankan yang belum ada
    python scripts/natural.py --list                                                  # lihat isi berkas
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR))

from scripts import run_batch  # noqa: E402
from scripts.common import BASE_DIR as _ROOT  # noqa: E402,F401  (dipakai tes)

BERKAS = BASE_DIR / "data" / "questions_natural.json"
FOLDER = BASE_DIR / "data" / "runs_natural"


def muat(path: Path | None = None) -> list[dict]:
    path = path or BERKAS
    if not path.is_file():
        return []
    return json.loads(path.read_text(encoding="utf-8"))


def simpan(data: list[dict], path: Path | None = None) -> None:
    path = path or BERKAS
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def kode_berikut(data: list[dict]) -> str:
    """Kode QN## berikutnya, dihitung dari nomor tertinggi yang sudah ada."""
    nomor = [int(q["id"][2:]) for q in data if q["id"].startswith("QN") and q["id"][2:].isdigit()]
    return f"QN{(max(nomor) if nomor else 0) + 1:02d}"


def cari(data: list[dict], pertanyaan: str) -> dict | None:
    """Bandingkan tanpa peduli huruf besar/kecil dan spasi berlebih."""
    kunci = " ".join(pertanyaan.lower().split())
    for item in data:
        if " ".join(item["question"].lower().split()) == kunci:
            return item
    return None


def tambah(pertanyaan: str, bidang: str = "", path: Path | None = None) -> dict:
    """Tambahkan pertanyaan ke berkas uji. Pertanyaan kembar tidak digandakan."""
    pertanyaan = " ".join((pertanyaan or "").split())
    if not pertanyaan:
        raise ValueError("pertanyaan tidak boleh kosong")
    data = muat(path)
    ada = cari(data, pertanyaan)
    if ada:
        return ada
    item = {"id": kode_berikut(data), "question": pertanyaan,
            "bidang": bidang or "Umum", "tingkat": "Natural"}
    data.append(item)
    simpan(data, path)
    return item


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("pertanyaan", nargs="*", help="pertanyaan yang akan ditambahkan")
    parser.add_argument("--add", metavar="TEKS", help="hanya tambahkan, jangan dijalankan")
    parser.add_argument("--bidang", default="", help="bidang keilmuan (opsional)")
    parser.add_argument("--run", action="store_true", help="jalankan semua yang belum ada")
    parser.add_argument("--list", action="store_true", help="tampilkan isi berkas")
    args = parser.parse_args(argv)

    if args.list:
        for item in muat():
            print(f"{item['id']}  [{item['bidang']}]  {item['question']}")
        return 0

    teks = args.add or " ".join(args.pertanyaan)
    if teks:
        item = tambah(teks, args.bidang)
        print(f"tersimpan: {item['id']}  {item['question']}")
        # --add hanya menyimpan; eksekusi terjadi lewat --run (atau perintah berikutnya).
        # Tanpa ini, memasukkan beberapa pertanyaan berturut-turut akan mengeksekusi
        # batch penuh setiap kali dan menghabiskan kuota model.
        if args.add:
            return 0
        args.run = True

    if not args.run:
        parser.print_help()
        return 1

    FOLDER.mkdir(parents=True, exist_ok=True)
    return run_batch.main(["--file", str(BERKAS), "--out", str(FOLDER), "--yes"])


if __name__ == "__main__":
    raise SystemExit(main())

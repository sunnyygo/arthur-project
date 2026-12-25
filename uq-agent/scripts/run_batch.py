"""Jalankan Q01–Q20 satu kali dan simpan Confidence Trace sebagai data/runs/run_01.json dst.

Langkah 4 pada Tabel 4.9. Tidak memakai dasbor, jadi data tidak bergantung pada localStorage
peramban. Eksekusi yang terhenti diulang dari awal dan gangguannya dicatat di
data/runs/catatan_eksekusi.csv.

Contoh:
    python scripts/run_batch.py                  # semua yang belum ada
    python scripts/run_batch.py --only Q01,Q02   # pertanyaan tertentu
    python scripts/run_batch.py --force          # timpa berkas yang sudah ada
    python scripts/run_batch.py --yes            # tanpa konfirmasi kuota

Uji eksplorasi (di luar Tabel 4.1) memakai `--file` dan `--out` agar trace-nya TIDAK
menimpa dataset penelitian di data/runs/:
    python scripts/run_batch.py --file data/questions_natural.json --out data/runs_natural --yes
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.engine import ResearchEngine, resolve_backend  # noqa: E402
from scripts.common import RUNS_DIR, ask, load_env, questions, warn_mock  # noqa: E402

LOG_PATH = RUNS_DIR / "catatan_eksekusi.csv"
LOG_FIELDS = ("run", "kode", "pertanyaan", "tanggal", "penyedia_berhasil", "papers", "gangguan")


def _log_row(row: dict, log_path: Path | None = None) -> None:
    log_path = log_path or LOG_PATH
    log_path.parent.mkdir(parents=True, exist_ok=True)
    exists = log_path.is_file()
    with log_path.open("a", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=LOG_FIELDS)
        if not exists:
            writer.writeheader()
        writer.writerow(row)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--only", help="daftar kode dipisah koma, mis. Q01,Q05")
    parser.add_argument("--force", action="store_true", help="timpa berkas trace yang sudah ada")
    parser.add_argument("--yes", action="store_true", help="lanjut tanpa konfirmasi")
    parser.add_argument("--file", help="berkas pertanyaan lain (default data/questions.json)")
    parser.add_argument("--out", help="folder trace lain (default data/runs)")
    args = parser.parse_args(argv)

    runs_dir = Path(args.out) if args.out else RUNS_DIR
    log_path = runs_dir / "catatan_eksekusi.csv"

    load_env()
    backend = resolve_backend()
    warn_mock(getattr(backend, "model", "unknown"))
    if getattr(backend, "model", "") == "mock" and not args.yes:
        print("Batal: lengkapi .env (UQ_LLM_API_KEY) agar data Bab IV sahih.")
        return 2

    wanted = {code.strip().upper() for code in args.only.split(",")} if args.only else None
    sumber = Path(args.file) if args.file else None
    items = [q for q in questions(sumber) if not wanted or q["id"].upper() in wanted]
    runs_dir.mkdir(parents=True, exist_ok=True)
    todo = [q for q in items
            if args.force or not (runs_dir / f"run_{q['id'][1:]}.json").exists()]
    if not todo:
        print("Semua trace sudah ada. Pakai --force untuk mengulang.")
        return 0

    print(f"{len(todo)} pertanyaan, 20 pemanggilan model per pertanyaan "
          f"(±{len(todo) * 20} pemanggilan).")
    if not args.yes and not ask("Mulai? [y/N] "):
        return 1

    engine = ResearchEngine(backend=backend)
    gagal = 0
    for index, item in enumerate(todo, start=1):
        path = runs_dir / f"run_{item['id'][1:]}.json"
        print(f"[{index}/{len(todo)}] {item['id']} {item['question'][:70]}…", flush=True)
        t0 = time.time()
        try:
            trace = engine.run_scenario(item["question"])
        except Exception as exc:  # jangan hentikan seluruh batch karena satu kegagalan
            gagal += 1
            sebab = f"{type(exc).__name__}: {str(exc)[:100]}"
            print(f"   GAGAL: {sebab}", file=sys.stderr)
            print("   (tidak ada hasil tersimpan; jalankan ulang pertanyaan ini nanti)", file=sys.stderr)
            _log_row({"run": path.stem, "kode": item["id"], "pertanyaan": item["question"],
                      "tanggal": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                      "penyedia_berhasil": "", "papers": 0, "gangguan": sebab}, log_path)
            continue
        path.write_text(json.dumps(trace, ensure_ascii=False, indent=2), encoding="utf-8")
        lit = trace["steps"][0].get("literature_search", {})
        ok_providers = [name for name, count in (lit.get("providers_found") or {}).items() if count]
        gangguan = "; ".join(f"{k}: {v}" for k, v in (lit.get("errors") or {}).items()) or "tidak ada"
        _log_row({
            "run": path.stem, "kode": item["id"], "pertanyaan": item["question"],
            "tanggal": datetime.fromtimestamp(trace["started_at"], timezone.utc)
                              .astimezone().isoformat(timespec="seconds"),
            "penyedia_berhasil": ",".join(ok_providers), "papers": lit.get("n_papers_injected", 0),
            "gangguan": gangguan,
        }, log_path)
        skor = " ".join(f"{s['stage']}={s['score']:.2f}" for s in trace["steps"])
        print(f"   selesai {time.time() - t0:.0f}s → {path.name} | {skor}")

    print(f"\nSelesai. Trace: {runs_dir} | log: {log_path} | gagal: {gagal}")
    return 0 if not gagal else 1


if __name__ == "__main__":
    raise SystemExit(main())

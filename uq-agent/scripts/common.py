"""Bantuan bersama untuk skrip eksekusi: muat .env, daftar pertanyaan, cek backend.

Dipakai oleh run_batch.py, dry_run_search.py, dan analisis_final.py.
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent   # root proyek (uq-agent/)
QUESTIONS_PATH = BASE_DIR / "data" / "questions.json"
RUNS_DIR = BASE_DIR / "data" / "runs"


def load_env(path: Path | None = None) -> None:
    """Muat `.env` (format KEY=value) tanpa menimpa variabel yang sudah ada."""
    env_path = path or BASE_DIR / ".env"
    if not env_path.is_file():
        return
    for raw in env_path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key, value = key.strip(), value.strip()
        if key and key not in os.environ:
            os.environ[key] = value


def questions(path: Path | None = None) -> list[dict]:
    """20 pertanyaan Tabel 4.1 (Q01–Q20)."""
    data = json.loads((path or QUESTIONS_PATH).read_text(encoding="utf-8"))
    return data


def warn_mock(model: str) -> None:
    if model == "mock":
        print("PERINGATAN: UQ_LLM_API_KEY kosong, sistem memakai backend tiruan (mock).\n"
              "Hasil mock TIDAK BOLEH dipakai sebagai data Bab IV.", file=sys.stderr)


def ask(prompt: str) -> bool:
    return input(prompt).strip().lower() in ("y", "ya", "yes")

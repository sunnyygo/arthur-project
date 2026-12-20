"""API FastAPI — Confidence Trace untuk Agent Riset Otonom.

v1.2 (UI redesign):
- Hasil riset TIDAK disimpan di server. Frontend menyimpan riwayat di
  localStorage browser, sehingga memori VPS tidak termakan riset pengguna.
- Riwayat "Riset Terbaru" ditampilkan sebagai sidebar terpisah (scrollable),
  tidak bercampur dengan area riset pengguna.
- Light mode.
"""
from __future__ import annotations

import time

from fastapi import FastAPI
from fastapi.responses import FileResponse
from pydantic import BaseModel, field_validator

from app.analysis import compare_measurements
from app.engine import ResearchEngine, resolve_backend

app = FastAPI(title="UQ Agent — Confidence Trace", version="1.2.0")

BASE_DIR = __import__("pathlib").Path(__file__).resolve().parent.parent


class ScenarioIn(BaseModel):
    scenario: str
    scenario_id: str | None = None

    @field_validator("scenario_id")
    @classmethod
    def valid_scenario_id(cls, value: str | None) -> str | None:
        if value is not None and not value.strip():
            raise ValueError("scenario_id tidak boleh kosong")
        return value.strip() if value else None

    @field_validator("scenario")
    @classmethod
    def not_blank(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("skenario tidak boleh kosong")
        return v.strip()


class CompareIn(BaseModel):
    rows: list[dict]
    bootstrap_samples: int = 1000

    @field_validator("bootstrap_samples")
    @classmethod
    def valid_bootstrap_count(cls, value: int) -> int:
        if not 0 <= value <= 10000:
            raise ValueError("bootstrap_samples harus antara 0 dan 10000")
        return value


@app.get("/api/health")
def health():
    return {"status": "ok", "time": time.time()}


@app.post("/api/run")
def run_scenario(payload: ScenarioIn):
    """Jalankan skenario & kembalikan trace. Tidak ada penyimpanan di server."""
    engine = ResearchEngine(backend=resolve_backend())
    return engine.run_scenario(payload.scenario, scenario_id=payload.scenario_id)


@app.post("/api/compare")
def compare_runs(payload: CompareIn):
    """Bandingkan tiga skor dari label manual; data tidak disimpan server."""
    try:
        return compare_measurements(payload.rows, bootstrap_samples=payload.bootstrap_samples)
    except (TypeError, ValueError) as exc:
        from fastapi import HTTPException
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@app.get("/")
def index():
    return FileResponse(BASE_DIR / "app" / "static" / "index.html")

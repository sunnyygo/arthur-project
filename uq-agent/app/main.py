"""API FastAPI for the public UQ assistant and private thesis dashboard."""
from __future__ import annotations

import hmac
import json
import os
import re
import time
from typing import Any

from fastapi import Depends, FastAPI, HTTPException, Request, status
from fastapi.responses import FileResponse
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from pydantic import BaseModel, field_validator

from app.analysis import compare_measurements
from app.engine import ResearchEngine, resolve_backend

app = FastAPI(title="UQ Agent — Confidence Trace", version="1.3.0")
BASE_DIR = __import__("pathlib").Path(__file__).resolve().parent.parent
security = HTTPBasic(auto_error=False)
PUBLIC_HTML = BASE_DIR / "app" / "static" / "index.html"
RESEARCH_HTML = BASE_DIR / "app" / "static" / "research.html"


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
    def not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("skenario tidak boleh kosong")
        return value.strip()


class CompareIn(BaseModel):
    rows: list[dict]
    bootstrap_samples: int = 1000

    @field_validator("bootstrap_samples")
    @classmethod
    def valid_bootstrap_count(cls, value: int) -> int:
        if not 0 <= value <= 10000:
            raise ValueError("bootstrap_samples harus antara 0 dan 10000")
        return value


def require_research_auth(credentials: HTTPBasicCredentials | None = Depends(security)) -> str:
    expected_user = os.environ.get("UQ_RESEARCH_USER")
    expected_password = os.environ.get("UQ_RESEARCH_PASSWORD")
    if not expected_user or not expected_password:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Akses penelitian belum dikonfigurasi.")
    if credentials is None or not (
        hmac.compare_digest(credentials.username.encode(), expected_user.encode())
        and hmac.compare_digest(credentials.password.encode(), expected_password.encode())
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Kredensial penelitian tidak valid.",
            headers={"WWW-Authenticate": "Basic"},
        )
    return credentials.username


def public_result(trace: dict[str, Any]) -> dict[str, Any]:
    """Whitelist user-relevant content; never return research traces/measurements."""
    steps = trace.get("steps") or []
    final = next((step for step in reversed(steps) if step.get("stage") == "penyimpulan"), None)
    if final is None and steps:
        final = steps[-1]
    final = final or {}
    score = final.get("score")
    if score is None:
        confidence = "tidak diketahui"
    elif score >= 0.75:
        confidence = "cukup yakin"
    elif score >= 0.50:
        confidence = "perlu dicek"
    else:
        confidence = "kurang yakin"
    return {
        "answer": final.get("output", ""),
        "confidence": confidence,
        "guidance": "Gunakan sumber sebagai bahan awal dan verifikasi klaim penting sebelum dijadikan rujukan.",
        "sources": _public_sources(steps),
    }


def _public_sources(steps: list[dict[str, Any]]) -> list[dict[str, str]]:
    """Ambil judul/penulis/tahun/url dari keluaran tahap pencarian (bila JSON)."""
    for step in steps:
        if step.get("stage") != "pencarian":
            continue
        text = step.get("output") or ""
        match = re.search(r"```(?:json)?\s*([\s\S]*?)```", text)
        raw = (match.group(1) if match else text).strip()
        if not (raw.startswith("[") or raw.startswith("{")):
            return []
        try:
            data = json.loads(raw)
        except (TypeError, ValueError):
            return []
        if isinstance(data, dict):
            data = [data]
        if not isinstance(data, list):
            return []
        sources = []
        for item in data:
            if not isinstance(item, dict):
                continue
            title = item.get("title") or item.get("Title")
            if not title:
                continue
            authors = item.get("authors") or item.get("Authors") or ""
            if isinstance(authors, list):
                authors = ", ".join(str(a) for a in authors)
            sources.append({
                "title": str(title),
                "url": str(item.get("url") or item.get("URL") or ""),
                "authors": str(authors),
                "year": str(item.get("year") or item.get("Year") or ""),
            })
        return sources
    return []


@app.get("/api/health")
def health():
    return {"status": "ok", "time": time.time()}


def _run_engine(scenario: str, scenario_id: str | None = None) -> dict[str, Any]:
    """Jalankan pipeline; kegagalan layanan model jadi galat 502 yang bisa dibaca pengguna."""
    try:
        engine = ResearchEngine(backend=resolve_backend())
        return engine.run_scenario(scenario, scenario_id=scenario_id)
    except Exception as exc:  # 503/timeout gateway: beri pesan jelas, bukan traceback
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=(
                "Layanan model sedang tidak dapat dihubungi atau menolak permintaan. "
                f"Tidak ada hasil yang disimpan. Ulangi eksekusi dari awal. ({type(exc).__name__})"
            ),
        ) from exc


@app.post("/api/run")
def run_scenario(payload: ScenarioIn):
    """Public run: return only the conclusion and user guidance."""
    trace = _run_engine(payload.scenario, scenario_id=payload.scenario_id)
    return public_result(trace)


@app.post("/api/research/run")
def research_run(payload: ScenarioIn, _: str = Depends(require_research_auth)):
    """Private run endpoint for the researcher; retains the full trace."""
    return _run_engine(payload.scenario, scenario_id=payload.scenario_id)


@app.post("/api/research/compare")
def compare_runs(payload: CompareIn, _: str = Depends(require_research_auth)):
    """Private analysis endpoint; research data is not persisted server-side."""
    try:
        return compare_measurements(payload.rows, bootstrap_samples=payload.bootstrap_samples)
    except (TypeError, ValueError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@app.get("/")
def index():
    return FileResponse(PUBLIC_HTML, headers={"Cache-Control": "no-store"})


@app.get("/penelitian")
def research_page(_: str = Depends(require_research_auth)):
    return FileResponse(RESEARCH_HTML, headers={"Cache-Control": "no-store"})

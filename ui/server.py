"""Serveur Web local (FastAPI) générique pour piloter le pipeline multi-agents sur n'importe quelle URL."""

from __future__ import annotations

import json
import os
import socket
import sys
import threading
import uuid
from pathlib import Path
from typing import Any

import requests
import uvicorn
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import HTMLResponse
from pydantic import BaseModel

ROOT_DIR = Path(__file__).resolve().parent.parent
GENERATOR_DIR = ROOT_DIR / "generator"
if str(GENERATOR_DIR) not in sys.path:
    sys.path.insert(0, str(GENERATOR_DIR))

from agents.llm_client import get_llm_config, list_ollama_models
from orchestrator import (
    PARCOURS_FILE,
    RUNS_LOG,
    find_parcours,
    load_parcours,
    run_custom_url,
    run_parcours_pipeline,
)

load_dotenv(ROOT_DIR / ".env")
load_dotenv(ROOT_DIR / ".env.local")

app = FastAPI(title="AI E2E Test Studio — Pipeline Multi-Agents")

JOBS_LOCK = threading.Lock()
JOBS: dict[str, dict[str, Any]] = {}


class ExecuteRequest(BaseModel):
    url: str
    objective: str = ""
    parcours_id: str | None = None
    app: str | None = None
    auth: str = "none"
    mode: str = "v2_robuste"
    max_heal: int = 3
    provider: str | None = None
    model: str | None = None


def _check_http(url: str) -> dict[str, Any]:
    try:
        r = requests.get(url, timeout=2.5, allow_redirects=True)
        return {"up": r.status_code < 500, "status_code": r.status_code}
    except requests.RequestException as exc:
        return {"up": False, "status_code": None, "error": str(exc)}


def _initial_agents_state() -> dict[str, dict[str, Any]]:
    return {
        "analyzer": {"status": "idle", "message": "En attente"},
        "test_generator": {"status": "idle", "message": "En attente"},
        "test_reviewer": {"status": "idle", "message": "En attente"},
        "executor": {"status": "idle", "message": "En attente"},
        "debugger": {"status": "idle", "message": "En attente"},
        "self_healing": {"status": "idle", "message": "En attente"},
    }


def _run_job(job_id: str, req: ExecuteRequest) -> None:
    def on_event(ev: dict[str, Any]) -> None:
        with JOBS_LOCK:
            job = JOBS[job_id]
            job["events"].append(ev)
            ev_type = ev.get("type")
            agent = ev.get("agent")
            if ev_type == "agent_start" and agent in job["agents"]:
                job["agents"][agent] = {"status": "running", "message": ev.get("message", "")}
            elif ev_type == "agent_done" and agent in job["agents"]:
                job["agents"][agent] = {
                    "status": ev.get("status", "passed"),
                    "message": ev.get("message", ""),
                }
                if "code" in ev:
                    job["code"] = ev["code"]
                if "review" in ev:
                    job["review"] = ev["review"]
                if "diagnosis" in ev:
                    job["diagnosis"] = ev["diagnosis"]
            elif ev_type == "pipeline_complete":
                summary = ev.get("summary", {})
                job["summary"] = summary
                if "final_code" in summary:
                    job["code"] = summary["final_code"]

    prev_provider = os.environ.get("LLM_PROVIDER")
    if req.provider:
        os.environ["LLM_PROVIDER"] = req.provider
    try:
        if req.parcours_id:
            parcours = dict(find_parcours(req.parcours_id))
            if req.url.strip():
                parcours["custom_url"] = req.url.strip()
            if req.objective.strip():
                parcours["description"] = req.objective.strip()
            if req.auth:
                parcours["auth"] = req.auth
            summary = run_parcours_pipeline(
                parcours,
                mode=req.mode,
                max_heal=req.max_heal,
                model=req.model or None,
                refresh_context=True,
                event_callback=on_event,
            )
        else:
            summary = run_custom_url(
                req.url,
                objective=req.objective,
                app=req.app,
                auth=req.auth,
                mode=req.mode,
                max_heal=req.max_heal,
                model=req.model or None,
                event_callback=on_event,
            )

        with JOBS_LOCK:
            JOBS[job_id]["status"] = "completed"
            JOBS[job_id]["summary"] = {k: v for k, v in summary.items() if k != "final_code"}
            if "final_code" in summary:
                JOBS[job_id]["code"] = summary["final_code"]
    except Exception as exc:
        with JOBS_LOCK:
            JOBS[job_id]["status"] = "error"
            JOBS[job_id]["error"] = str(exc)
            JOBS[job_id]["events"].append({"type": "error", "message": str(exc)})
    finally:
        if req.provider:
            if prev_provider is None:
                os.environ.pop("LLM_PROVIDER", None)
            else:
                os.environ["LLM_PROVIDER"] = prev_provider


@app.get("/", response_class=HTMLResponse)
def index() -> str:
    html_path = Path(__file__).resolve().parent / "index.html"
    return html_path.read_text(encoding="utf-8")


@app.get("/api/status")
def api_status(provider: str | None = Query(default=None)) -> dict[str, Any]:
    load_dotenv(ROOT_DIR / ".env", override=True)
    active_provider = (provider or os.getenv("LLM_PROVIDER", "ollama")).strip().lower() or "ollama"
    parcours = load_parcours() if PARCOURS_FILE.exists() else []
    ollama_info = list_ollama_models()
    groq_key = os.getenv("GROQ_API_KEY", "").strip()
    groq_ok = bool(groq_key and groq_key != "gsk_CHANGE_ME")

    if active_provider == "groq":
        return {
            "provider": "groq",
            "llm_configured": groq_ok,
            "llm_url": "https://api.groq.com",
            "llm_model": os.getenv("GROQ_MODEL", "openai/gpt-oss-120b"),
            "available_models": ["openai/gpt-oss-120b", "openai/gpt-oss-20b", "qwen/qwen3.8-27b"],
            "ollama_ok": ollama_info["ok"],
            "groq_ok": groq_ok,
            "parcours": parcours,
        }

    default_model = os.getenv("OLLAMA_MODEL", "llama3.2:latest")
    models = ollama_info["models"] or [default_model]
    if default_model not in models and ollama_info["models"]:
        default_model = models[0]
    return {
        "provider": "ollama",
        "llm_configured": ollama_info["ok"],
        "llm_url": ollama_info["url"],
        "llm_model": default_model,
        "available_models": models,
        "llm_error": ollama_info.get("error"),
        "ollama_ok": ollama_info["ok"],
        "groq_ok": groq_ok,
        "parcours": parcours,
    }


@app.get("/api/check-url")
def api_check_url(url: str = Query(..., min_length=4)) -> dict[str, Any]:
    if not url.strip().startswith(("http://", "https://")):
        raise HTTPException(status_code=400, detail="L'URL doit commencer par http:// ou https://")
    return {"url": url.strip(), **_check_http(url.strip())}


@app.get("/api/runs")
def api_runs(limit: int = 15) -> list[dict[str, Any]]:
    if not RUNS_LOG.exists():
        return []
    lines = [ln.strip() for ln in RUNS_LOG.read_text(encoding="utf-8").splitlines() if ln.strip()]
    items = [json.loads(ln) for ln in lines[-limit:]]
    items.reverse()
    return items


@app.post("/api/execute")
def api_execute(req: ExecuteRequest) -> dict[str, str]:
    if not req.url.strip().startswith(("http://", "https://")):
        raise HTTPException(status_code=400, detail="L'URL doit commencer par http:// ou https://")

    job_id = uuid.uuid4().hex[:10]
    with JOBS_LOCK:
        JOBS[job_id] = {
            "job_id": job_id,
            "status": "running",
            "agents": _initial_agents_state(),
            "events": [],
            "code": "",
            "review": None,
            "diagnosis": None,
            "summary": None,
            "error": None,
        }

    thread = threading.Thread(target=_run_job, args=(job_id, req), daemon=True)
    thread.start()
    return {"job_id": job_id}


@app.get("/api/jobs/{job_id}")
def api_job(job_id: str) -> dict[str, Any]:
    with JOBS_LOCK:
        job = JOBS.get(job_id)
        if not job:
            raise HTTPException(status_code=404, detail="Exécution introuvable")
        return job


def _pick_free_port(preferred: int, max_tries: int = 10) -> int:
    for offset in range(max_tries):
        candidate = preferred + offset
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            try:
                sock.bind(("127.0.0.1", candidate))
                return candidate
            except OSError:
                continue
    return preferred


if __name__ == "__main__":
    preferred_port = int(os.getenv("UI_PORT", "8585"))
    port = _pick_free_port(preferred_port)
    print(f"Interface multi-agents prête sur http://127.0.0.1:{port}")
    uvicorn.run(app, host="127.0.0.1", port=port, log_level="info")

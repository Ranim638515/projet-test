"""Agent 1 — Analyzer : extrait et structure le contexte réel d'une page RZMedical."""

from __future__ import annotations

import json
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any

ROOT_DIR = Path(__file__).resolve().parents[2]
CONTEXT_DIR = ROOT_DIR / "context"
EXTRACTOR_SCRIPT = ROOT_DIR / "generator" / "context_extractor.mjs"


@dataclass
class PageAnalysis:
    """Représentation structurée d'une page analysée par Agent Analyzer."""

    parcours_id: str
    app: str
    final_url: str
    title: str
    http_status: int | None
    aria_snapshot: str
    interactive_elements: list[dict[str, Any]]

    def to_prompt_json(self, max_elements: int = 20, max_aria_chars: int = 2500) -> str:
        """Formate l'analyse en JSON compact pour les agents LLM."""
        payload = {
            "parcours_id": self.parcours_id,
            "app": self.app,
            "url": self.final_url,
            "title": self.title,
            "http_status": self.http_status,
            "aria_snapshot": self.aria_snapshot[:max_aria_chars],
            "interactive_elements": self.interactive_elements[:max_elements],
        }
        return json.dumps(payload, ensure_ascii=False, indent=2)


def _node_cmd() -> str:
    return shutil.which("node") or "node"


def analyze_page(parcours: dict[str, Any], *, refresh: bool = False) -> PageAnalysis:
    """Charge ou rafraîchit le snapshot ARIA + éléments interactifs d'un parcours ou d'une URL libre."""
    parcours_id = parcours["id"]
    app = parcours["app"]
    custom_url = parcours.get("custom_url")
    auth = parcours.get("auth", "none")

    if custom_url:
        context_file = CONTEXT_DIR / "custom" / f"{parcours_id}.json"
        cmd = [
            _node_cmd(),
            str(EXTRACTOR_SCRIPT),
            "--url",
            str(custom_url),
            "--app",
            app,
            "--auth",
            auth,
            "--out",
            str(context_file),
        ]
    else:
        context_file = CONTEXT_DIR / app / f"{parcours_id}.json"
        cmd = [_node_cmd(), str(EXTRACTOR_SCRIPT), "--ids", parcours_id]

    if refresh or not context_file.exists():
        proc = subprocess.run(
            cmd,
            cwd=ROOT_DIR,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=90,
        )
        if proc.returncode != 0 and not context_file.exists():
            raise RuntimeError(
                f"Agent Analyzer a échoué pour {parcours_id}: {proc.stderr or proc.stdout}"
            )

    if not context_file.exists():
        raise FileNotFoundError(
            f"Contexte introuvable ({context_file}). Démarrez RZMedical puis lancez npm run extract:context."
        )

    raw = json.loads(context_file.read_text(encoding="utf-8"))
    return PageAnalysis(
        parcours_id=parcours_id,
        app=app,
        final_url=raw.get("finalUrl", ""),
        title=raw.get("title", ""),
        http_status=raw.get("httpStatus"),
        aria_snapshot=raw.get("ariaSnapshot", ""),
        interactive_elements=raw.get("interactiveElements", []),
    )

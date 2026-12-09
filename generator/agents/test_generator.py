"""Agent 2 — Test Generator : génère le script Playwright TypeScript via Groq."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .analyzer import PageAnalysis
from .llm_client import LLMResponse, call_groq, extract_ts_code

ROOT_DIR = Path(__file__).resolve().parents[2]
PROMPTS_DIR = ROOT_DIR / "prompts"

MODE_TO_PROMPT = {
    "v1_naif": PROMPTS_DIR / "v1_naif.md",
    "v2_robuste": PROMPTS_DIR / "v2_robuste.md",
}


@dataclass
class GenerationResult:
    """Code généré et métriques associées pour un parcours."""

    code: str
    mode: str
    llm: LLMResponse


def _render_template(template: str, values: dict[str, str]) -> str:
    rendered = template
    for key, val in values.items():
        rendered = rendered.replace(f"{{{{{key}}}}}", val)
    return rendered


def _credentials_summary(app: str) -> str:
    if app == "admin":
        email = os.getenv("E2E_ADMIN_EMAIL", "admin@randzmedical.com")
        pwd = os.getenv("E2E_ADMIN_PASSWORD", "Admin@RZ2024!")
        return (
            f"- Admin email : `process.env.E2E_ADMIN_EMAIL || '{email}'`\n"
            f"- Admin password : `process.env.E2E_ADMIN_PASSWORD || '{pwd}'`\n"
            "- Stockage session admin dans localStorage : clés `rzm_token` et `rzm_user`"
        )
    email = os.getenv("E2E_CLIENT_EMAIL", "client.e2e@rzmedical.test")
    pwd = os.getenv("E2E_CLIENT_PASSWORD", "Client@RZ2024!")
    return (
        f"- Client email : `process.env.E2E_CLIENT_EMAIL || '{email}'`\n"
        f"- Client password : `process.env.E2E_CLIENT_PASSWORD || '{pwd}'`\n"
        "- Stockage session client dans localStorage : clés `rz_token` et `rz_user`"
    )


def generate_test(
    parcours: dict[str, Any],
    analysis: PageAnalysis | None,
    *,
    mode: str = "v2_robuste",
    model: str | None = None,
) -> GenerationResult:
    """Appelle Groq avec le prompt choisi pour produire le code .spec.ts."""
    if mode not in MODE_TO_PROMPT:
        raise ValueError(f"Mode inconnu '{mode}'. Attendu : {list(MODE_TO_PROMPT)}")

    template = MODE_TO_PROMPT[mode].read_text(encoding="utf-8")
    base_url = (
        os.getenv("ADMIN_URL", "http://localhost:3001")
        if parcours["app"] == "admin"
        else os.getenv("WEB_URL", "http://localhost:3000")
    )

    analysis_json = analysis.to_prompt_json() if analysis is not None else "{}"
    user_prompt = _render_template(
        template,
        {
            "parcours_id": parcours["id"],
            "app": parcours["app"],
            "base_url": base_url,
            "role": parcours.get("role", "Visiteur"),
            "type": parcours.get("type", "Nominal"),
            "titre": parcours["titre"],
            "route": parcours["route"],
            "description": parcours["description"],
            "credentials_info": _credentials_summary(parcours["app"]),
            "analysis_json": analysis_json,
        },
    )

    system_prompt = (
        "Tu es un ingénieur QA expert Playwright TypeScript. "
        "Réponds uniquement par un bloc de code TypeScript propre et compilable."
    )
    llm_resp = call_groq(system_prompt, user_prompt, model=model, temperature=0.15)
    code = extract_ts_code(llm_resp.content)
    return GenerationResult(code=code, mode=mode, llm=llm_resp)

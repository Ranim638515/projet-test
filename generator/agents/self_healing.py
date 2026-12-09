"""Agent 5 — Self-Healing : répare un test cassé si et seulement si Agent Debugger l'autorise."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .analyzer import PageAnalysis
from .debugger import DebugDiagnosis
from .executor import ExecutionResult
from .llm_client import LLMResponse, call_groq, extract_ts_code

ROOT_DIR = Path(__file__).resolve().parents[2]
HEAL_PROMPT_PATH = ROOT_DIR / "prompts" / "self_healing.md"


@dataclass
class HealResult:
    """Résultat produit par Agent Self-Healing."""

    healed: bool
    blocked_reason: str = ""
    code: str = ""
    llm: LLMResponse | None = None


def _render(template: str, values: dict[str, str]) -> str:
    out = template
    for key, val in values.items():
        out = out.replace(f"{{{{{key}}}}}", val)
    return out


def heal_test(
    parcours: dict[str, Any],
    test_code: str,
    diagnosis: DebugDiagnosis,
    exec_result: ExecutionResult,
    fresh_analysis: PageAnalysis | None,
    *,
    model: str | None = None,
) -> HealResult:
    """Adapte le code du test uniquement lorsque `diagnosis.can_heal` est vrai."""
    if not diagnosis.can_heal:
        return HealResult(
            healed=False,
            blocked_reason=(
                f"Réparation bloquée par Agent Debugger ({diagnosis.category}) : "
                f"{diagnosis.root_cause}"
            ),
            code=test_code,
        )

    errors_parts = list(exec_result.static_errors)
    if exec_result.ts_errors:
        errors_parts.append(exec_result.ts_errors)
    if exec_result.exec_error and exec_result.exec_status != "static_failed":
        errors_parts.append(exec_result.exec_error)

    fresh_context = (
        fresh_analysis.to_prompt_json(max_elements=35, max_aria_chars=6000)
        if fresh_analysis is not None
        else "Contexte non disponible"
    )

    numbered_code = "\n".join(
        f"{idx:3d} | {line}" for idx, line in enumerate(test_code.splitlines(), start=1)
    )

    template = HEAL_PROMPT_PATH.read_text(encoding="utf-8")
    user_prompt = _render(
        template,
        {
            "parcours_id": parcours["id"],
            "titre": parcours["titre"],
            "route": parcours.get("route", "/"),
            "description": parcours["description"],
            "diagnosis_json": json.dumps(diagnosis.to_dict(), ensure_ascii=False, indent=2),
            "test_code": numbered_code,
            "errors_summary": "\n---\n".join(errors_parts)[:3000],
            "fresh_context": fresh_context,
        },
    )

    system_prompt = (
        "Tu es un expert Playwright chargé de réparer des tests E2E sans jamais masquer un vrai bug. "
        "Retourne uniquement le code TypeScript corrigé dans un bloc ```typescript```."
    )
    llm_resp = call_groq(system_prompt, user_prompt, model=model, temperature=0.1)
    new_code = extract_ts_code(llm_resp.content)
    return HealResult(healed=True, code=new_code, llm=llm_resp)

"""Agent 4 — Debugger : analyse la cause d'un échec et empêche les fausses réparations."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .analyzer import PageAnalysis
from .executor import ExecutionResult
from .llm_client import LLMResponse, call_groq, extract_json_object

ROOT_DIR = Path(__file__).resolve().parents[2]
DEBUGGER_PROMPT_PATH = ROOT_DIR / "prompts" / "debugger.md"


@dataclass
class DebugDiagnosis:
    """Diagnostic structuré renvoyé par Agent Debugger."""

    category: str
    can_heal: bool
    confidence: str
    root_cause: str
    fix_instructions: str
    llm: LLMResponse | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "category": self.category,
            "can_heal": self.can_heal,
            "confidence": self.confidence,
            "root_cause": self.root_cause,
            "fix_instructions": self.fix_instructions,
        }


def _render(template: str, values: dict[str, str]) -> str:
    out = template
    for key, val in values.items():
        out = out.replace(f"{{{{{key}}}}}", val)
    return out


def diagnose_failure(
    parcours: dict[str, Any],
    test_code: str,
    exec_result: ExecutionResult,
    fresh_analysis: PageAnalysis | None,
    *,
    mode: str = "v2_robuste",
    model: str | None = None,
) -> DebugDiagnosis:
    """Diagnostique un échec et décide si Agent Self-Healing est autorisé à intervenir."""
    err_lower = exec_result.exec_error.lower()

    # Garde-fou déterministe si l'environnement n'est pas démarré ou rate-limité
    if "econnrefused" in err_lower or "err_connection_refused" in err_lower:
        return DebugDiagnosis(
            category="ENV_ERROR",
            can_heal=False,
            confidence="high",
            root_cause="Le serveur RZMedical cible est inaccessible (connexion refusée).",
            fix_instructions="Démarrer les services via .\\scripts\\start-rzmedical.ps1 avant de relancer.",
        )

    if "429" in err_lower and "trop de tentatives" in err_lower:
        return DebugDiagnosis(
            category="ENV_ERROR",
            can_heal=False,
            confidence="high",
            root_cause="Rate-limit authLimiter atteint (10 requêtes / 15 min sur l'API backend).",
            fix_instructions="Attendre la fenêtre de rate-limit ou réutiliser un storageState.",
        )

    if exec_result.exec_status == "static_failed":
        issues_summary = "\n".join(exec_result.static_errors)
        if exec_result.ts_errors:
            issues_summary = (issues_summary + "\n" + exec_result.ts_errors).strip()
        category = "SYNTAX_ERROR" if exec_result.ts_errors else "STATIC_VIOLATION"
        extra_hint = ""
        if "TS1507" in issues_summary:
            extra_hint += (
                "Erreur regex TS1507 : un caractère `+`, `*` ou `?` n'est pas échappé dans `/.../`. "
                "Remplace toute regex contenant `+` (ex: `/+216.../i`) par une chaîne entre apostrophes (ex: '+216 28 113 131') ou supprime cette ligne. "
            )
        if "toHaveURL" in issues_summary:
            extra_hint += (
                "Erreur TS2551 : toHaveURL() s'applique uniquement à `page` (`await expect(page).toHaveURL(...)`), JAMAIS à un `locator` (`getByRole(...)`). "
            )
        if "Import '@playwright/test' manquant" in issues_summary or "Cannot find name 'test'" in issues_summary:
            extra_hint += (
                "Ajoute OBLIGATOIREMENT en toute première ligne du fichier : `import { test, expect } from '@playwright/test';`. "
            )
        return DebugDiagnosis(
            category=category,
            can_heal=True,
            confidence="high",
            root_cause=f"Erreur de compilation TypeScript ou règle Playwright : {issues_summary[:260]}",
            fix_instructions=(
                extra_hint
                + "Corriger exactement les lignes signalées ci-dessous. "
                "Remplacer tout locator.expect(...) par await expect(locator).toBeVisible(), "
                "supprimer toute méthode inexistante (ex: waitForChanges, waitForTimeout) :\n"
                + issues_summary[:1200]
            ),
        )

    static_list = list(exec_result.static_errors)
    if exec_result.ts_errors:
        static_list.append(f"TypeScript:\n{exec_result.ts_errors}")
    static_text = "\n- ".join(static_list) if static_list else "Aucune"
    fresh_context = (
        fresh_analysis.to_prompt_json(max_elements=30, max_aria_chars=5000)
        if fresh_analysis is not None
        else "Contexte non disponible"
    )

    template = DEBUGGER_PROMPT_PATH.read_text(encoding="utf-8")
    user_prompt = _render(
        template,
        {
            "parcours_id": parcours["id"],
            "titre": parcours["titre"],
            "description": parcours["description"],
            "mode": mode,
            "test_code": test_code,
            "static_errors": static_text,
            "exec_status": exec_result.exec_status,
            "exec_error": exec_result.exec_error or "Aucune",
            "fresh_context": fresh_context,
        },
    )

    system_prompt = (
        "Tu es un expert en débogage E2E Playwright. "
        "Réponds strictement en JSON valide sans texte extérieur."
    )
    llm_resp = call_groq(
        system_prompt,
        user_prompt,
        model=model,
        temperature=0.1,
        json_mode=True,
    )
    parsed = extract_json_object(llm_resp.content)

    category = str(parsed.get("category", "UI_CHANGE")).upper()
    can_heal = bool(parsed.get("can_heal", category not in ("APP_BUG", "ENV_ERROR")))
    if category in ("APP_BUG", "ENV_ERROR"):
        can_heal = False

    return DebugDiagnosis(
        category=category,
        can_heal=can_heal,
        confidence=str(parsed.get("confidence", "medium")),
        root_cause=str(parsed.get("root_cause", "")),
        fix_instructions=str(parsed.get("fix_instructions", "")),
        llm=llm_resp,
    )

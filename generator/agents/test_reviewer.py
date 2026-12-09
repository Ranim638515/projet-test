"""Agent 3 — Test Reviewer : audite et 'teste' le script généré par Agent Test Generator."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .analyzer import PageAnalysis
from .executor import check_static_rules, check_typescript
from .llm_client import LLMResponse, call_groq, extract_json_object

ROOT_DIR = Path(__file__).resolve().parents[2]
REVIEWER_PROMPT_PATH = ROOT_DIR / "prompts" / "test_reviewer.md"


@dataclass
class ReviewResult:
    """Verdict structuré produit par Agent Test Reviewer sur un script .spec.ts."""

    approved: bool
    score: int
    issues: list[str] = field(default_factory=list)
    checks: dict[str, bool] = field(default_factory=dict)
    fix_instructions: str = ""
    llm: LLMResponse | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "approved": self.approved,
            "score": self.score,
            "issues": self.issues,
            "checks": self.checks,
            "fix_instructions": self.fix_instructions,
        }


def _render(template: str, values: dict[str, str]) -> str:
    out = template
    for key, val in values.items():
        out = out.replace(f"{{{{{key}}}}}", val)
    return out


def deterministic_test_checks(
    code: str,
    *,
    enforce_static: bool = True,
    test_file: Path | None = None,
) -> list[str]:
    """Vérifications déterministes sur la structure, les règles statiques et TypeScript."""
    issues = check_static_rules(code) if enforce_static else []

    if "test(" not in code and "test.describe(" not in code:
        issues.append("Aucun bloc test(...) Playwright trouvé.")

    expect_calls = re.findall(r"\bexpect\s*\(", code)
    if not expect_calls:
        issues.append("Aucune assertion expect(...) trouvée : test sans vérification.")

    if re.search(r"expect\s*\(\s*(true|1)\s*\)\s*\.toBe\s*\(\s*(true|1)\s*\)", code):
        issues.append("Assertion triviale détectée : expect(true).toBe(true).")

    if test_file is not None and test_file.exists():
        ts_err = check_typescript(test_file)
        if ts_err:
            issues.append(f"Erreur TypeScript (tsc) : {ts_err}")

    return issues


def review_test(
    parcours: dict[str, Any],
    test_code: str,
    analysis: PageAnalysis | None,
    *,
    mode: str = "v2_robuste",
    model: str | None = None,
    test_file: Path | None = None,
) -> ReviewResult:
    """Évalue la qualité, la pertinence et la fidélité au DOM d'un test généré."""
    enforce_static = mode != "v1_naif"
    det_issues = deterministic_test_checks(
        test_code,
        enforce_static=enforce_static,
        test_file=test_file,
    )

    # En mode v1_naif, on garde la mesure brute mais on enregistre l'audit
    analysis_json = (
        analysis.to_prompt_json(max_elements=30, max_aria_chars=5000)
        if analysis is not None
        else "{}"
    )
    target_url = parcours.get("custom_url") or parcours.get("route", "/")

    template = REVIEWER_PROMPT_PATH.read_text(encoding="utf-8")
    user_prompt = _render(
        template,
        {
            "parcours_id": parcours["id"],
            "titre": parcours["titre"],
            "target_url": target_url,
            "description": parcours["description"],
            "analysis_json": analysis_json,
            "test_code": test_code,
            "static_issues": "\n- ".join(det_issues) if det_issues else "Aucune",
        },
    )

    system_prompt = (
        "Tu es un auditeur QA senior qui vérifie la qualité des tests Playwright générés par IA. "
        "Réponds strictement en JSON valide."
    )
    llm_resp = call_groq(
        system_prompt,
        user_prompt,
        model=model,
        temperature=0.1,
        json_mode=True,
    )
    parsed = extract_json_object(llm_resp.content)

    llm_issues = [str(i) for i in parsed.get("issues", []) if str(i).strip()]
    all_issues = list(dict.fromkeys(det_issues + llm_issues))
    score = int(parsed.get("score", 0))
    checks = {
        str(k): bool(v)
        for k, v in (parsed.get("checks") or {}).items()
    }
    approved = bool(parsed.get("approved", False)) and not det_issues and score >= 70
    fix_instructions = str(parsed.get("fix_instructions", "")).strip()
    if det_issues and not fix_instructions:
        fix_instructions = "Corriger impérativement : " + "; ".join(det_issues)

    return ReviewResult(
        approved=approved,
        score=score,
        issues=all_issues,
        checks=checks,
        fix_instructions=fix_instructions,
        llm=llm_resp,
    )

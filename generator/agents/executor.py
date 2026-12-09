"""Agent 3 — Executor (déterministe) : vérifications statiques + exécution Playwright réelle."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import time
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlparse

ROOT_DIR = Path(__file__).resolve().parents[2]


@dataclass
class ExecutionResult:
    """Résultat complet produit par Agent Executor."""

    passed: bool
    static_errors: list[str] = field(default_factory=list)
    ts_errors: str = ""
    exec_status: str = "not_run"
    exec_error: str = ""
    duration_s: float = 0.0

    @property
    def has_static_issues(self) -> bool:
        return bool(self.static_errors or self.ts_errors)


FORBIDDEN_PATTERNS: list[tuple[str, str]] = [
    (r"\bwaitForTimeout\s*\(", "Usage interdit de waitForTimeout()"),
    (r"\bsetTimeout\s*\(", "Usage interdit de setTimeout() dans un test"),
    (r"['\"]xpath=", "Sélecteur XPath explicite interdit"),
    (r"\.locator\(\s*['\"]//", "Sélecteur XPath '//' interdit"),
    (r"\.\s*expect\s*\(", "Méthode invalide locator.expect(...) : utilisez await expect(locator).toBeVisible()"),
    (r"\bexpect\s*\([^)]+\)\s*\.\s*(?:click|fill|press|type|check|selectOption)\s*\(", "Erreur de syntaxe : utilisez locator.click(), jamais expect(locator).click()"),
    (r"\bwaitForChanges\s*\(", "Méthode inexistante page.waitForChanges() : utilisez expect(...)"),
]


def _npx_cmd() -> str:
    return shutil.which("npx.cmd") or shutil.which("npx") or "npx"


def check_static_rules(code: str) -> list[str]:
    """Détecte les anti-patterns Playwright interdits par les règles de robustesse."""
    issues: list[str] = []
    for pattern, message in FORBIDDEN_PATTERNS:
        if re.search(pattern, code):
            issues.append(message)
    if "@playwright/test" not in code:
        issues.append("Import '@playwright/test' manquant")
    return issues


def check_typescript(target_file: Path | None = None) -> str:
    """Lance `tsc --noEmit` et filtre sur `target_file` si précisé."""
    proc = subprocess.run(
        [_npx_cmd(), "tsc", "--noEmit"],
        cwd=ROOT_DIR,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=60,
    )
    if proc.returncode == 0:
        return ""
    output = (proc.stdout + "\n" + proc.stderr).strip()
    if target_file is not None:
        rel = target_file.resolve().relative_to(ROOT_DIR.resolve()).as_posix()
        matching = [ln for ln in output.splitlines() if rel in ln.replace("\\", "/")]
        return "\n".join(matching)[:3000]
    return output[:3000]


def _extract_playwright_error(stdout: str, stderr: str) -> str:
    """Extrait le message d'échec le plus lisible depuis le reporter JSON Playwright."""
    try:
        report = json.loads(stdout)
        errors: list[str] = []

        def walk_suites(suites: list[dict]) -> None:
            for suite in suites:
                for spec in suite.get("specs", []):
                    for test_entry in spec.get("tests", []):
                        for res in test_entry.get("results", []):
                            if res.get("status") not in ("passed", "skipped"):
                                for err in res.get("errors", []):
                                    msg = err.get("message") or err.get("value") or ""
                                    if msg:
                                        errors.append(msg)
                walk_suites(suite.get("suites", []))

        walk_suites(report.get("suites", []))
        if errors:
            joined = "\n---\n".join(errors)
            return re.sub(r"\x1b\[[0-9;]*m", "", joined)[:3000]
    except json.JSONDecodeError:
        pass

    combined = (stderr + "\n" + stdout).strip()
    return re.sub(r"\x1b\[[0-9;]*m", "", combined)[:3000]


def execute_test(
    test_file: Path,
    app: str,
    *,
    enforce_static: bool = True,
    base_url_override: str | None = None,
) -> ExecutionResult:
    """Exécute les validations statiques puis lance Playwright sur `test_file`."""
    code = test_file.read_text(encoding="utf-8")
    static_errors = check_static_rules(code) if enforce_static else []
    ts_errors = check_typescript(test_file)

    if static_errors or ts_errors:
        return ExecutionResult(
            passed=False,
            static_errors=static_errors,
            ts_errors=ts_errors,
            exec_status="static_failed",
            exec_error=ts_errors or "; ".join(static_errors),
        )

    project = "generated-admin" if app == "admin" else "generated-web"
    rel_path = test_file.resolve().relative_to(ROOT_DIR.resolve()).as_posix()

    env = os.environ.copy()
    if base_url_override:
        parsed = urlparse(base_url_override)
        origin = f"{parsed.scheme}://{parsed.netloc}" if parsed.netloc else base_url_override
        if app == "admin":
            env["ADMIN_URL"] = origin
        else:
            env["WEB_URL"] = origin

    t0 = time.perf_counter()
    proc = subprocess.run(
        [
            _npx_cmd(),
            "playwright",
            "test",
            rel_path,
            f"--project={project}",
            "--retries=0",
            "--reporter=json",
        ],
        cwd=ROOT_DIR,
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=120,
    )
    duration_s = round(time.perf_counter() - t0, 3)

    if proc.returncode == 0:
        return ExecutionResult(
            passed=True,
            exec_status="passed",
            duration_s=duration_s,
        )

    error_text = _extract_playwright_error(proc.stdout, proc.stderr)
    return ExecutionResult(
        passed=False,
        exec_status="failed",
        exec_error=error_text,
        duration_s=duration_s,
    )

"""Orchestrateur multi-agents (Analyzer -> Test Generator -> Test Reviewer -> Executor -> Debugger -> Self-Healing)."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable
from urllib.parse import urlparse

# Permet l'import direct depuis ui/server.py ou python generator/orchestrator.py
GENERATOR_DIR = Path(__file__).resolve().parent
if str(GENERATOR_DIR) not in sys.path:
    sys.path.insert(0, str(GENERATOR_DIR))

from agents.analyzer import PageAnalysis, analyze_page
from agents.debugger import diagnose_failure
from agents.executor import ExecutionResult, execute_test
from agents.self_healing import heal_test
from agents.test_generator import generate_test
from agents.test_reviewer import ReviewResult, review_test

ROOT_DIR = GENERATOR_DIR.parent
PARCOURS_FILE = GENERATOR_DIR / "parcours.json"
GENERATED_DIR = ROOT_DIR / "tests" / "generated"
RUNS_LOG = ROOT_DIR / "eval" / "results" / "pipeline-runs.jsonl"

EventCallback = Callable[[dict[str, Any]], None]


def _emit(cb: EventCallback | None, event_type: str, **data: Any) -> None:
    if cb is not None:
        cb({"type": event_type, "timestamp": datetime.now(timezone.utc).isoformat(), **data})


def load_parcours() -> list[dict[str, Any]]:
    return json.loads(PARCOURS_FILE.read_text(encoding="utf-8"))


def find_parcours(parcours_id: str) -> dict[str, Any]:
    for item in load_parcours():
        if item["id"].upper() == parcours_id.upper():
            return item
    raise SystemExit(f"Parcours inconnu : {parcours_id}")


def append_run_log(entry: dict[str, Any]) -> None:
    RUNS_LOG.parent.mkdir(parents=True, exist_ok=True)
    with RUNS_LOG.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(entry, ensure_ascii=False) + "\n")


def run_validation_and_healing(
    parcours: dict[str, Any],
    test_file: Path,
    *,
    mode: str,
    max_heal: int,
    model: str | None,
    enforce_static: bool,
    initial_tokens: int = 0,
    review_result: ReviewResult | None = None,
    event_callback: EventCallback | None = None,
) -> dict[str, Any]:
    """Exécute la boucle Executor -> Analyzer -> Debugger -> Self-Healing."""
    total_tokens = initial_tokens
    iterations = 0
    last_exec: ExecutionResult | None = None
    last_category = None
    blocked_reason = ""
    base_url_override = parcours.get("custom_url")
    t0 = time.perf_counter()

    for attempt in range(0, max_heal + 1):
        _emit(
            event_callback,
            "agent_start",
            agent="executor",
            message=f"Exécution tsc + Playwright ({test_file.name}, essai {attempt})",
        )
        print(f"  [Agent Executor] Vérification + exécution ({test_file.name}, essai {attempt})...")
        exec_res = execute_test(
            test_file,
            parcours["app"],
            enforce_static=enforce_static,
            base_url_override=base_url_override,
        )
        last_exec = exec_res

        if exec_res.passed:
            print(f"  ✅ PASS ({exec_res.duration_s}s)")
            _emit(
                event_callback,
                "agent_done",
                agent="executor",
                status="passed",
                duration_s=exec_res.duration_s,
                message=f"Test réussi en {exec_res.duration_s}s",
            )
            break

        short_err = (exec_res.exec_error[:240].splitlines()[0] if exec_res.exec_error else "erreur")
        print(f"  ❌ ÉCHEC ({exec_res.exec_status}) : {short_err}")
        _emit(
            event_callback,
            "agent_done",
            agent="executor",
            status="failed",
            duration_s=exec_res.duration_s,
            error=exec_res.exec_error[:1500],
            message=f"Échec ({exec_res.exec_status}) : {short_err}",
        )

        if attempt >= max_heal:
            break

        iterations += 1
        fresh_analysis: PageAnalysis | None = None
        if not exec_res.has_static_issues:
            try:
                _emit(
                    event_callback,
                    "agent_start",
                    agent="analyzer",
                    message="Rafraîchissement du snapshot ARIA après échec",
                )
                print("  [Agent Analyzer] Rafraîchissement du snapshot ARIA de la page...")
                fresh_analysis = analyze_page(parcours, refresh=True)
                _emit(
                    event_callback,
                    "agent_done",
                    agent="analyzer",
                    status="passed",
                    message=f"Snapshot actualisé ({fresh_analysis.final_url})",
                )
            except Exception as exc:
                print(f"  ⚠️ Analyzer indisponible pendant le debug : {exc}")
                _emit(
                    event_callback,
                    "agent_done",
                    agent="analyzer",
                    status="warning",
                    message=f"Rafraîchissement impossible : {exc}",
                )

        code = test_file.read_text(encoding="utf-8")
        _emit(
            event_callback,
            "agent_start",
            agent="debugger",
            message="Analyse de la cause de l'échec...",
        )
        print("  [Agent Debugger] Diagnostic de la cause de l'échec...")
        diagnosis = diagnose_failure(
            parcours,
            code,
            exec_res,
            fresh_analysis,
            mode=mode,
            model=model,
        )
        if diagnosis.llm:
            total_tokens += diagnosis.llm.total_tokens
        last_category = diagnosis.category
        print(
            f"  [Agent Debugger] Catégorie={diagnosis.category} | "
            f"can_heal={diagnosis.can_heal} | {diagnosis.root_cause}"
        )
        _emit(
            event_callback,
            "agent_done",
            agent="debugger",
            status="blocked" if not diagnosis.can_heal else "passed",
            diagnosis=diagnosis.to_dict(),
            message=f"[{diagnosis.category}] can_heal={diagnosis.can_heal} — {diagnosis.root_cause}",
        )

        _emit(
            event_callback,
            "agent_start",
            agent="self_healing",
            message="Tentative de réparation du test...",
        )
        print("  [Agent Self-Healing] Tentative d'adaptation du test...")
        heal_res = heal_test(
            parcours,
            code,
            diagnosis,
            exec_res,
            fresh_analysis,
            model=model,
        )
        if heal_res.llm:
            total_tokens += heal_res.llm.total_tokens

        if not heal_res.healed:
            blocked_reason = heal_res.blocked_reason
            print(f"  🛑 {blocked_reason}")
            _emit(
                event_callback,
                "agent_done",
                agent="self_healing",
                status="blocked",
                message=blocked_reason,
            )
            break

        test_file.write_text(heal_res.code, encoding="utf-8")
        print(f"  🔧 Correctif écrit dans {test_file.relative_to(ROOT_DIR)}")
        _emit(
            event_callback,
            "agent_done",
            agent="self_healing",
            status="passed",
            code=heal_res.code,
            message=f"Correctif appliqué (itération {iterations})",
        )

    return {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "parcours_id": parcours["id"],
        "app": parcours["app"],
        "url": parcours.get("custom_url") or parcours.get("route"),
        "mode": mode,
        "file": test_file.relative_to(ROOT_DIR).as_posix(),
        "passed": bool(last_exec and last_exec.passed),
        "exec_status": last_exec.exec_status if last_exec else "not_run",
        "review_score": review_result.score if review_result else None,
        "review_approved": review_result.approved if review_result else None,
        "review_issues": review_result.issues if review_result else [],
        "heal_iterations": iterations,
        "debugger_category": last_category,
        "blocked_by_debugger": bool(blocked_reason),
        "blocked_reason": blocked_reason,
        "total_tokens": total_tokens,
        "duration_s": round(time.perf_counter() - t0, 3),
    }


def run_parcours_pipeline(
    parcours: dict[str, Any],
    *,
    mode: str = "v2_robuste",
    max_heal: int | None = None,
    model: str | None = None,
    refresh_context: bool = False,
    no_context: bool = False,
    skip_exec: bool = False,
    out_subdir: str | None = None,
    event_callback: EventCallback | None = None,
) -> dict[str, Any]:
    """Exécute la chaîne complète des 6 agents sur un parcours ou une URL libre."""
    pid = parcours["id"]
    app = parcours["app"]
    resolved_max_heal = max_heal if max_heal is not None else (0 if mode == "v1_naif" else 3)
    enforce_static = mode != "v1_naif"
    total_tokens = 0

    print(f"\n=== [{mode}] Parcours {pid} : {parcours['titre']} ===")

    # 1. Agent Analyzer
    analysis: PageAnalysis | None = None
    if mode != "v1_naif" and not no_context:
        _emit(
            event_callback,
            "agent_start",
            agent="analyzer",
            message=f"Extraction du snapshot ARIA ({parcours.get('custom_url') or parcours['route']})",
        )
        print("  [Agent Analyzer] Extraction / lecture du contexte ARIA...")
        analysis = analyze_page(parcours, refresh=refresh_context)
        _emit(
            event_callback,
            "agent_done",
            agent="analyzer",
            status="passed",
            url=analysis.final_url,
            elements_count=len(analysis.interactive_elements),
            message=f"Page analysée : {analysis.title or analysis.final_url} ({len(analysis.interactive_elements)} éléments)",
        )
    else:
        _emit(event_callback, "agent_done", agent="analyzer", status="skipped", message="Désactivé en mode naïf")

    # 2. Agent Test Generator
    _emit(
        event_callback,
        "agent_start",
        agent="test_generator",
        message=f"Génération du script Playwright via LLM ({mode})",
    )
    print("  [Agent Test Generator] Génération du script Playwright via LLM...")
    gen_res = generate_test(parcours, analysis, mode=mode, model=model)
    total_tokens += gen_res.llm.total_tokens

    folder_name = out_subdir or mode
    out_dir = GENERATED_DIR / folder_name / app
    out_dir.mkdir(parents=True, exist_ok=True)
    out_file = out_dir / f"{pid}.{app}.spec.ts"
    out_file.write_text(gen_res.code, encoding="utf-8")
    print(
        f"  📄 Généré : {out_file.relative_to(ROOT_DIR)} "
        f"({gen_res.llm.total_tokens} tokens, {gen_res.llm.latency_s}s)"
    )
    _emit(
        event_callback,
        "agent_done",
        agent="test_generator",
        status="passed",
        code=gen_res.code,
        file=out_file.relative_to(ROOT_DIR).as_posix(),
        tokens=gen_res.llm.total_tokens,
        message=f"Script généré ({gen_res.llm.total_tokens} tokens, {gen_res.llm.latency_s}s)",
    )

    # 3. Agent Test Reviewer (teste le test généré par Test Generator)
    _emit(
        event_callback,
        "agent_start",
        agent="test_reviewer",
        message="Audit et validation du script généré...",
    )
    print("  [Agent Test Reviewer] Évaluation de la qualité du test généré...")
    review_res = review_test(parcours, gen_res.code, analysis, mode=mode, model=model, test_file=out_file)
    if review_res.llm:
        total_tokens += review_res.llm.total_tokens

    print(
        f"  [Agent Test Reviewer] Score={review_res.score}/100 | "
        f"approved={review_res.approved} | défauts={len(review_res.issues)}"
    )
    _emit(
        event_callback,
        "agent_done",
        agent="test_reviewer",
        status="passed" if review_res.approved else "warning",
        review=review_res.to_dict(),
        message=f"Score qualité : {review_res.score}/100 ({'Approuvé' if review_res.approved else 'À corriger'})",
    )

    # En mode robuste, si le Test Reviewer rejette le script, on demande 1 révision au Test Generator avant exécution
    if not review_res.approved and mode != "v1_naif" and review_res.fix_instructions:
        _emit(
            event_callback,
            "agent_start",
            agent="test_generator",
            message="Révision du script suite au retour de Agent Test Reviewer...",
        )
        print("  [Agent Test Generator] Révision suite aux remarques de Agent Test Reviewer...")
        revised = generate_test(
            parcours,
            analysis,
            mode=mode,
            model=model,
            reviewer_feedback=review_res.fix_instructions,
        )
        total_tokens += revised.llm.total_tokens
        out_file.write_text(revised.code, encoding="utf-8")
        _emit(
            event_callback,
            "agent_done",
            agent="test_generator",
            status="passed",
            code=revised.code,
            tokens=revised.llm.total_tokens,
            message="Script révisé selon le feedback du Test Reviewer",
        )

        _emit(
            event_callback,
            "agent_start",
            agent="test_reviewer",
            message="Re-vérification du script révisé...",
        )
        review_res = review_test(parcours, revised.code, analysis, mode=mode, model=model, test_file=out_file)
        if review_res.llm:
            total_tokens += review_res.llm.total_tokens
        _emit(
            event_callback,
            "agent_done",
            agent="test_reviewer",
            status="passed" if review_res.approved else "warning",
            review=review_res.to_dict(),
            message=f"Nouveau score qualité : {review_res.score}/100",
        )

    if skip_exec:
        entry = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "parcours_id": pid,
            "app": app,
            "url": parcours.get("custom_url") or parcours.get("route"),
            "mode": mode,
            "file": out_file.relative_to(ROOT_DIR).as_posix(),
            "passed": None,
            "exec_status": "skipped",
            "review_score": review_res.score,
            "review_approved": review_res.approved,
            "review_issues": review_res.issues,
            "heal_iterations": 0,
            "debugger_category": None,
            "blocked_by_debugger": False,
            "total_tokens": total_tokens,
            "duration_s": gen_res.llm.latency_s,
        }
        append_run_log(entry)
        _emit(event_callback, "pipeline_complete", summary=entry)
        return entry

    # 4-6. Executor -> Debugger -> Self-Healing
    summary = run_validation_and_healing(
        parcours,
        out_file,
        mode=mode,
        max_heal=resolved_max_heal,
        model=model,
        enforce_static=enforce_static,
        initial_tokens=total_tokens,
        review_result=review_res,
        event_callback=event_callback,
    )
    summary["final_code"] = out_file.read_text(encoding="utf-8")
    append_run_log({k: v for k, v in summary.items() if k != "final_code"})
    _emit(event_callback, "pipeline_complete", summary=summary)
    return summary


def run_custom_url(
    url: str,
    *,
    objective: str = "",
    app: str | None = None,
    auth: str = "none",
    mode: str = "v2_robuste",
    max_heal: int = 3,
    model: str | None = None,
    event_callback: EventCallback | None = None,
) -> dict[str, Any]:
    """Construit un parcours ad-hoc à partir d'une URL saisie et lance les 6 agents."""
    parsed = urlparse(url.strip())
    if not parsed.scheme or not parsed.netloc:
        raise ValueError(f"URL invalide : {url}. Exemple attendu : http://localhost:3000")

    inferred_app = app or ("admin" if ":3001" in parsed.netloc else "web")
    route = parsed.path or "/"
    if parsed.query:
        route = f"{route}?{parsed.query}"

    slug = hashlib.sha1(url.encode("utf-8")).hexdigest()[:8].upper()
    parcours = {
        "id": f"URL_{slug}",
        "app": inferred_app,
        "route": route,
        "custom_url": url.strip(),
        "auth": auth,
        "role": "Admin" if auth == "admin" else ("Client" if auth == "client" else "Visiteur"),
        "type": "Personnalisé",
        "titre": f"Test E2E sur {url.strip()}",
        "description": objective.strip()
        or f"Ouvrir {route}, vérifier que la page se charge correctement sans erreur et valider les éléments principaux visibles.",
    }
    return run_parcours_pipeline(
        parcours,
        mode=mode,
        max_heal=max_heal,
        model=model,
        refresh_context=True,
        out_subdir="custom",
        event_callback=event_callback,
    )


def cmd_list(_args: argparse.Namespace) -> int:
    for p in load_parcours():
        print(f"{p['id']:<4} | {p['app']:<5} | {p['route']:<14} | {p['titre']}")
    return 0


def cmd_generate(args: argparse.Namespace) -> int:
    all_items = load_parcours()
    if args.all:
        targets = all_items
    elif args.ids:
        wanted = {i.upper() for i in args.ids}
        targets = [p for p in all_items if p["id"].upper() in wanted]
    else:
        raise SystemExit("Précisez --ids W01 A01 ou --all.")

    if not targets:
        raise SystemExit("Aucun parcours correspondant trouvé.")

    for parcours in targets:
        run_parcours_pipeline(
            parcours,
            mode=args.mode,
            max_heal=args.max_heal,
            model=args.model,
            refresh_context=args.refresh_context,
            no_context=args.no_context,
            skip_exec=args.skip_exec,
        )
    return 0


def cmd_run_url(args: argparse.Namespace) -> int:
    summary = run_custom_url(
        args.url,
        objective=args.objective,
        app=args.app,
        auth=args.auth,
        mode=args.mode,
        max_heal=args.max_heal,
        model=args.model,
    )
    return 0 if summary.get("passed") else 1


def cmd_heal(args: argparse.Namespace) -> int:
    parcours = find_parcours(args.parcours)
    src_file = (ROOT_DIR / args.file).resolve() if not Path(args.file).is_absolute() else Path(args.file)
    if not src_file.exists():
        raise SystemExit(f"Fichier introuvable : {src_file}")

    target_file = src_file
    if args.out:
        target_file = (ROOT_DIR / args.out).resolve() if not Path(args.out).is_absolute() else Path(args.out)
        target_file.parent.mkdir(parents=True, exist_ok=True)
        target_file.write_text(src_file.read_text(encoding="utf-8"), encoding="utf-8")

    print(f"\n=== [Self-Healing] {parcours['id']} -> {target_file.relative_to(ROOT_DIR)} ===")
    summary = run_validation_and_healing(
        parcours,
        target_file,
        mode="repaired",
        max_heal=args.max_heal,
        model=args.model,
        enforce_static=True,
    )
    append_run_log(summary)
    return 0 if summary["passed"] else 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Orchestrateur multi-agents RZMedical E2E IA (6 agents, Groq)"
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_list = sub.add_parser("list", help="Lister les 22 parcours de la matrice")
    p_list.set_defaults(func=cmd_list)

    p_gen = sub.add_parser("generate", help="Générer, auditer et valider des tests E2E")
    p_gen.add_argument("--mode", choices=["v1_naif", "v2_robuste"], default="v2_robuste")
    p_gen.add_argument("--ids", nargs="+", help="IDs des parcours (ex: W01 A01)")
    p_gen.add_argument("--all", action="store_true", help="Traiter les 22 parcours")
    p_gen.add_argument("--model", default=None, help="Modèle Groq (surcharge GROQ_MODEL)")
    p_gen.add_argument("--max-heal", type=int, default=None, help="Max itérations Self-Healing (0..3)")
    p_gen.add_argument("--refresh-context", action="store_true", help="Ré-extraire le snapshot ARIA")
    p_gen.add_argument("--no-context", action="store_true", help="Désactiver le contexte Analyzer")
    p_gen.add_argument("--skip-exec", action="store_true", help="Générer sans lancer Playwright")
    p_gen.set_defaults(func=cmd_generate)

    p_url = sub.add_parser("run-url", help="Lancer les 6 agents sur une URL web libre")
    p_url.add_argument("--url", required=True, help="URL cible (ex: http://localhost:3000/catalogue)")
    p_url.add_argument("--objective", default="", help="Description du scénario à tester")
    p_url.add_argument("--app", choices=["web", "admin"], default=None)
    p_url.add_argument("--auth", choices=["none", "client", "admin"], default="none")
    p_url.add_argument("--mode", choices=["v1_naif", "v2_robuste"], default="v2_robuste")
    p_url.add_argument("--max-heal", type=int, default=3)
    p_url.add_argument("--model", default=None)
    p_url.set_defaults(func=cmd_run_url)

    p_heal = sub.add_parser("heal", help="Diagnostiquer et réparer un test cassé")
    p_heal.add_argument("--file", required=True, help="Chemin du fichier .spec.ts à réparer")
    p_heal.add_argument("--parcours", required=True, help="ID du parcours (ex: A01, W04)")
    p_heal.add_argument("--out", default=None, help="Chemin de sortie optionnel")
    p_heal.add_argument("--max-heal", type=int, default=3, help="Max itérations Self-Healing")
    p_heal.add_argument("--model", default=None, help="Modèle Groq")
    p_heal.set_defaults(func=cmd_heal)

    return parser


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    parser = build_parser()
    args = parser.parse_args()
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())

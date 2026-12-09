"""Orchestrateur multi-agents (Analyzer -> Test Generator -> Executor -> Debugger -> Self-Healing)."""

from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from agents.analyzer import PageAnalysis, analyze_page
from agents.debugger import diagnose_failure
from agents.executor import ExecutionResult, execute_test
from agents.self_healing import heal_test
from agents.test_generator import generate_test

ROOT_DIR = Path(__file__).resolve().parents[1]
PARCOURS_FILE = ROOT_DIR / "generator" / "parcours.json"
GENERATED_DIR = ROOT_DIR / "tests" / "generated"
RUNS_LOG = ROOT_DIR / "eval" / "results" / "pipeline-runs.jsonl"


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
) -> dict[str, Any]:
    """Exécute la boucle Executor -> Analyzer -> Debugger -> Self-Healing."""
    total_tokens = initial_tokens
    iterations = 0
    last_exec: ExecutionResult | None = None
    last_category = None
    blocked_reason = ""
    t0 = time.perf_counter()

    for attempt in range(0, max_heal + 1):
        print(f"  [Agent Executor] Vérification + exécution ({test_file.name}, essai {attempt})...")
        exec_res = execute_test(test_file, parcours["app"], enforce_static=enforce_static)
        last_exec = exec_res

        if exec_res.passed:
            print(f"  ✅ PASS ({exec_res.duration_s}s)")
            break

        print(f"  ❌ ÉCHEC ({exec_res.exec_status}) : {exec_res.exec_error[:180].splitlines()[0] if exec_res.exec_error else 'erreur'}")

        if attempt >= max_heal:
            break

        iterations += 1
        fresh_analysis: PageAnalysis | None = None
        if not exec_res.has_static_issues:
            try:
                print("  [Agent Analyzer] Rafraîchissement du snapshot ARIA de la page...")
                fresh_analysis = analyze_page(parcours, refresh=True)
            except Exception as exc:
                print(f"  ⚠️ Analyzer indisponible pendant le debug : {exc}")

        code = test_file.read_text(encoding="utf-8")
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
            break

        test_file.write_text(heal_res.code, encoding="utf-8")
        print(f"  🔧 Correctif écrit dans {test_file.relative_to(ROOT_DIR)}")

    return {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "parcours_id": parcours["id"],
        "app": parcours["app"],
        "mode": mode,
        "file": test_file.relative_to(ROOT_DIR).as_posix(),
        "passed": bool(last_exec and last_exec.passed),
        "exec_status": last_exec.exec_status if last_exec else "not_run",
        "heal_iterations": iterations,
        "debugger_category": last_category,
        "blocked_by_debugger": bool(blocked_reason),
        "blocked_reason": blocked_reason,
        "total_tokens": total_tokens,
        "duration_s": round(time.perf_counter() - t0, 3),
    }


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

    mode = args.mode
    default_max_heal = 0 if mode == "v1_naif" else 3
    max_heal = args.max_heal if args.max_heal is not None else default_max_heal
    enforce_static = mode != "v1_naif"

    for parcours in targets:
        pid = parcours["id"]
        app = parcours["app"]
        print(f"\n=== [{mode}] Parcours {pid} : {parcours['titre']} ===")

        analysis: PageAnalysis | None = None
        if mode != "v1_naif" and not args.no_context:
            print("  [Agent Analyzer] Extraction / lecture du contexte ARIA...")
            analysis = analyze_page(parcours, refresh=args.refresh_context)

        print("  [Agent Test Generator] Génération du script Playwright via Groq...")
        gen_res = generate_test(parcours, analysis, mode=mode, model=args.model)

        out_dir = GENERATED_DIR / mode / app
        out_dir.mkdir(parents=True, exist_ok=True)
        out_file = out_dir / f"{pid}.{app}.spec.ts"
        out_file.write_text(gen_res.code, encoding="utf-8")
        print(
            f"  📄 Généré : {out_file.relative_to(ROOT_DIR)} "
            f"({gen_res.llm.total_tokens} tokens, {gen_res.llm.latency_s}s)"
        )

        if args.skip_exec:
            append_run_log(
                {
                    "timestamp": datetime.now(timezone.utc).isoformat(),
                    "parcours_id": pid,
                    "app": app,
                    "mode": mode,
                    "file": out_file.relative_to(ROOT_DIR).as_posix(),
                    "passed": None,
                    "exec_status": "skipped",
                    "heal_iterations": 0,
                    "debugger_category": None,
                    "blocked_by_debugger": False,
                    "total_tokens": gen_res.llm.total_tokens,
                    "duration_s": gen_res.llm.latency_s,
                }
            )
            continue

        summary = run_validation_and_healing(
            parcours,
            out_file,
            mode=mode,
            max_heal=max_heal,
            model=args.model,
            enforce_static=enforce_static,
            initial_tokens=gen_res.llm.total_tokens,
        )
        append_run_log(summary)

    return 0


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
        description="Orchestrateur multi-agents RZMedical E2E IA (Groq)"
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_list = sub.add_parser("list", help="Lister les 22 parcours de la matrice")
    p_list.set_defaults(func=cmd_list)

    p_gen = sub.add_parser("generate", help="Générer et valider des tests E2E")
    p_gen.add_argument("--mode", choices=["v1_naif", "v2_robuste"], default="v2_robuste")
    p_gen.add_argument("--ids", nargs="+", help="IDs des parcours (ex: W01 A01)")
    p_gen.add_argument("--all", action="store_true", help="Traiter les 22 parcours")
    p_gen.add_argument("--model", default=None, help="Modèle Groq (surcharge GROQ_MODEL)")
    p_gen.add_argument("--max-heal", type=int, default=None, help="Max itérations Self-Healing (0..3)")
    p_gen.add_argument("--refresh-context", action="store_true", help="Ré-extraire le snapshot ARIA")
    p_gen.add_argument("--no-context", action="store_true", help="Désactiver le contexte Analyzer")
    p_gen.add_argument("--skip-exec", action="store_true", help="Générer sans lancer Playwright")
    p_gen.set_defaults(func=cmd_generate)

    p_heal = sub.add_parser("heal", help="Diagnostiquer et réparer un test cassé")
    p_heal.add_argument("--file", required=True, help="Chemin du fichier .spec.ts à réparer")
    p_heal.add_argument("--parcours", required=True, help="ID du parcours (ex: A01, W04)")
    p_heal.add_argument("--out", default=None, help="Chemin de sortie optionnel (ex: tests/generated/repaired/...)")
    p_heal.add_argument("--max-heal", type=int, default=3, help="Max itérations Self-Healing")
    p_heal.add_argument("--model", default=None, help="Modèle Groq")
    p_heal.set_defaults(func=cmd_heal)

    return parser


def main() -> int:
    # Assurer l'encodage UTF-8 sous console Windows PowerShell
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    parser = build_parser()
    args = parser.parse_args()
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())

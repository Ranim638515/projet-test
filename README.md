# AI E2E Test Studio — Pipeline Multi-Agents de Tests Playwright par IA

Outillage de génération, d'audit, d'exécution et d'auto-réparation (*self-healing*) de tests End-to-End (**Playwright + TypeScript**) assisté par IA, utilisable sur **n'importe quelle application web ou URL** via une interface web locale ou en ligne de commande.

---

## Architecture du pipeline multi-agents

L'orchestrateur (`generator/orchestrator.py`) coordonne jusqu'à **6 agents spécialisés** (`generator/agents/`) :

1. **Analyzer** (`analyzer.py` + `context_extractor.mjs`) — Ouvre la page cible avec Playwright, extrait son arbre d'accessibilité (snapshot ARIA) et recense les éléments interactifs réels (stockés dans `context/`). Désactivé en mode `v1_naif` ou avec `--no-context`.
2. **Test Generator** (`test_generator.py`) — Génère le script Playwright TypeScript (`.spec.ts`) via LLM selon la stratégie choisie (`prompts/v1_naif.md` ou `prompts/v2_robuste.md`).
3. **Test Reviewer** (`test_reviewer.py`) — Audite le script généré (règles statiques, compilation TypeScript, sélecteurs accessibles et assertions explicites) et calcule un score `/100`. En mode `v2_robuste`, un rejet déclenche automatiquement une révision par le Test Generator avant l'exécution.
4. **Executor** (`executor.py`) — Vérifie l'absence d'anti-patterns (`waitForTimeout`, XPath, etc.), lance `tsc --noEmit` puis exécute réellement le test avec Playwright.
5. **Debugger** (`debugger.py`) — Analyse la cause d'un échec (`category`, `can_heal`, `root_cause`) et bloque la réparation lorsque l'erreur provient d'un vrai bug applicatif plutôt que d'un problème de sélecteur ou de synchronisation.
6. **Self-Healing** (`self_healing.py`) — Applique un correctif ciblé au script (jusqu'à `max_heal` itérations, `3` par défaut en `v2_robuste`) uniquement si le Debugger l'autorise.

---

## Prérequis

- **Node.js** 20+
- **Python** 3.10+
- Un fournisseur LLM configuré :
  - **Ollama** (local ou distant, par défaut)
  - **Groq** (API cloud, optionnel)

---

## Installation et configuration

### 1. Dépendances Node.js & Playwright

```powershell
npm install
npx playwright install chromium
```

### 2. Dépendances Python

```powershell
pip install requests python-dotenv fastapi uvicorn pydantic
```

### 3. Variables d'environnement

Copiez `.env.example` vers `.env` à la racine du projet et adaptez la configuration :

```powershell
Copy-Item .env.example .env
```

Principales variables disponibles :

| Variable | Description |
| :--- | :--- |
| `LLM_PROVIDER` | Fournisseur actif (`ollama` par défaut, ou `groq`) |
| `OLLAMA_BASE_URL` | URL du serveur Ollama (ex. `http://localhost:11434`) |
| `OLLAMA_MODEL` | Nom du modèle Ollama (ex. `llama3.2:latest`) |
| `GROQ_API_KEY` | Clé API Groq (requise si `LLM_PROVIDER=groq`) |
| `GROQ_MODEL` | Modèle Groq utilisé (ex. `openai/gpt-oss-120b`) |
| `WEB_URL` | URL par défaut de l'application front-end cible |
| `ADMIN_URL` | URL par défaut d'un éventuel back-office cible |
| `API_URL` | URL de l'API backend associée |
| `UI_PORT` | Port de l'interface web locale (`8585` par défaut) |
| `E2E_ADMIN_EMAIL` / `E2E_ADMIN_PASSWORD` | Identifiants de test pour les pages nécessitant une session admin |
| `E2E_CLIENT_EMAIL` / `E2E_CLIENT_PASSWORD` | Identifiants de test pour les pages nécessitant une session client |

---

## Utilisation

### Interface Web Studio (recommandé)

Démarrez le serveur FastAPI local (`ui/server.py`) :

```powershell
npm run ui
```

Ouvrez ensuite `http://127.0.0.1:8585` dans votre navigateur pour :
- Tester **n'importe quelle URL web libre** en précisant un objectif de test et un mode d'authentification (`none`, `client`, `admin`) ;
- Lancer l'un des scénarios configurés dans `generator/parcours.json` ;
- Choisir dynamiquement le fournisseur LLM (`ollama` / `groq`), le modèle, le mode (`v1_naif` / `v2_robuste`) et le nombre maximum d'itérations de self-healing ;
- Suivre l'avancement des **6 agents en temps réel**, consulter le score du Test Reviewer, le code TypeScript généré et l'historique des exécutions (`eval/results/pipeline-runs.jsonl`).

### Ligne de commande (CLI)

#### Tester une URL libre
```powershell
npm run run:url -- --url http://localhost:3000/login --objective "Vérifier le chargement de la page de connexion et la présence du formulaire"
```

Options utiles : `--app web|admin`, `--auth none|client|admin`, `--mode v1_naif|v2_robuste`, `--max-heal 3`, `--model <nom_modele>`.

#### Lister et exécuter les scénarios définis dans `generator/parcours.json`
```powershell
# Lister les scénarios
python generator/orchestrator.py list

# Générer, auditer et valider des scénarios spécifiques
npm run generate -- --ids W01 A01

# Traiter tous les scénarios
npm run generate -- --all

# Mode naïf (sans contexte ARIA ni boucle de réparation)
npm run generate -- --mode v1_naif --ids W01

# Générer et auditer sans lancer Playwright
npm run generate -- --ids W01 --skip-exec
```

#### Réparer un script de test cassé
```powershell
npm run heal -- --file tests/generated/v2_robuste/web/W01.web.spec.ts --parcours W01
```

#### Extraire manuellement les snapshots ARIA
```powershell
npm run extract:context -- --url http://localhost:3000 --out context/custom/page.json
```

---

## Exécution des tests Playwright & vérifications

Les projets Playwright sont définis dans `playwright.config.ts` (`manual`, `generated-web`, `generated-admin`, `generated`) :

```powershell
# Exécuter tous les tests générés par l'IA
npm run test:generated

# Exécuter les tests manuels de référence
npm run test:manual

# Exécuter l'ensemble des suites Playwright
npm run test:all

# Ouvrir l'interface Playwright / le rapport HTML
npm run test:ui
npm run test:report

# Vérification statique TypeScript
npm run typecheck
```

Mesure de stabilité (*flakiness*) par exécutions répétées :
```powershell
npx playwright test tests/generated --repeat-each=20
```

---

## Structure du projet

```text
.
├── README.md                  # Documentation générale du pipeline
├── .env.example               # Modèle de configuration (Ollama, Groq, URLs, comptes test)
├── package.json               # Scripts npm et dépendances Playwright / TypeScript
├── playwright.config.ts       # Configuration des projets Playwright
├── tsconfig.json              # Configuration TypeScript (strict, noEmit)
├── context/                   # Snapshots ARIA et éléments interactifs extraits des pages
├── docs/                      # Matrice de scénarios et protocole d'évaluation
├── eval/
│   └── results/               # Historique JSONL des runs (pipeline-runs.jsonl) et rapports
├── generator/
│   ├── orchestrator.py        # Orchestrateur CLI et API des 6 agents
│   ├── generate.py            # Point d'entrée compatible `npm run generate`
│   ├── context_extractor.mjs  # Extracteur Playwright ARIA / DOM
│   ├── parcours.json          # Catalogue de scénarios prédéfinis
│   └── agents/                # analyzer, test_generator, test_reviewer, executor, debugger, self_healing, llm_client
├── prompts/                   # Prompts versionnés (v1_naif, v2_robuste, test_reviewer, debugger, self_healing)
├── scripts/                   # Scripts utilitaires d'environnement et de base de test
├── tests/
│   ├── manual/                # Suite de référence écrite manuellement
│   └── generated/             # Scripts .spec.ts générés et réparés par l'IA
└── ui/
    ├── server.py              # Serveur FastAPI de l'interface studio
    └── index.html             # Interface web de pilotage en temps réel
```

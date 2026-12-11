# RZMedical — Pipeline Multi-Agents de Tests E2E Playwright par IA

Outillage de génération, d'audit, d'exécution et d'auto-réparation (*self-healing*) de tests End-to-End (Playwright + TypeScript) assisté par IA, conçu pour la plateforme e-commerce **RZMedical** et utilisable sur n'importe quelle URL web via CLI ou interface web locale.

Le dépôt de l'application cible (`../rzmedical`) reste totalement séparé et intact par rapport à ce dépôt d'outillage et d'évaluation (`rzmedical-e2e-ia`).

---

## Architecture du pipeline multi-agents

L'orchestrateur (`generator/orchestrator.py`) enchaîne jusqu'à **6 agents spécialisés** (`generator/agents/`) :

1. **Analyzer** (`analyzer.py` + `context_extractor.mjs`) — Extrait le snapshot ARIA et la liste des éléments interactifs réels de la page cible via Playwright (stockés dans `context/`). Désactivé en mode `v1_naif` ou avec `--no-context`.
2. **Test Generator** (`test_generator.py`) — Génère le script Playwright TypeScript (`.spec.ts`) à partir des prompts versionnés (`prompts/v1_naif.md` ou `prompts/v2_robuste.md`).
3. **Test Reviewer** (`test_reviewer.py`) — Audite le script généré (règles statiques, compilation TypeScript, robustesse des sélecteurs et assertions) et attribue un score `/100`. En mode `v2_robuste`, un rejet déclenche une révision auprès du Test Generator avant exécution.
4. **Executor** (`executor.py`) — Exécute les vérifications statiques (interdiction de `waitForTimeout`, XPath, etc.), `tsc --noEmit` et Playwright sur l'application cible.
5. **Debugger** (`debugger.py`) — Diagnostique la cause d'un échec (`category`, `can_heal`, `root_cause`) et bloque la réparation si l'échec révèle un vrai bug applicatif plutôt qu'un défaut du test.
6. **Self-Healing** (`self_healing.py`) — Applique un correctif au script (jusqu'à `max_heal` itérations, `3` par défaut en `v2_robuste`) uniquement lorsque le Debugger l'autorise.

---

## Système sous test (RZMedical)

- **Dépôt d'origine :** https://github.com/emnaghorbel16/rzmedical (cloné dans `../rzmedical`)
- **Commit de référence :** `e9dd9ef`
- **Services :**
  - Boutique client (`web`, Next.js) : `http://localhost:3000`
  - Panneau d'administration (`admin-panel`, Next.js) : `http://localhost:3001`
  - API Backend (`backend`, Express + Prisma) : `http://localhost:4000/api`
  - Base de données : PostgreSQL 16 via Docker (`rzmedical_db`), avec une base de test isolée **`rzmedical_test`** (la base principale n'est jamais modifiée).

---

## Prérequis

- **Node.js** 20+
- **Python** 3.10+
- **Docker Desktop**
- **Git**
- Un fournisseur LLM configuré : **Ollama** (local ou réseau) ou **Groq** (clé API)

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

Copiez `.env.example` vers `.env` à la racine du projet puis adaptez les valeurs selon votre fournisseur LLM :

```powershell
Copy-Item .env.example .env
```

Principales variables (`.env.example`) :

| Variable | Description | Défaut |
| :--- | :--- | :--- |
| `LLM_PROVIDER` | Fournisseur actif (`ollama` ou `groq`) | `ollama` |
| `OLLAMA_BASE_URL` | URL du serveur Ollama | `http://10.25.13.97:11435` |
| `OLLAMA_MODEL` | Modèle Ollama utilisé | `llama3.2:latest` |
| `GROQ_API_KEY` | Clé API Groq (requise si `LLM_PROVIDER=groq`) | `gsk_CHANGE_ME` |
| `GROQ_MODEL` | Modèle Groq utilisé | `openai/gpt-oss-120b` |
| `WEB_URL` | URL de la boutique client | `http://localhost:3000` |
| `ADMIN_URL` | URL du panneau admin | `http://localhost:3001` |
| `API_URL` | URL de l'API backend | `http://127.0.0.1:4000/api` |
| `E2E_ADMIN_EMAIL` / `E2E_ADMIN_PASSWORD` | Identifiants de test admin | Voir `.env.example` |
| `E2E_CLIENT_EMAIL` / `E2E_CLIENT_PASSWORD` | Identifiants de test client | Voir `.env.example` |

### 4. Préparer et démarrer RZMedical

```powershell
# Cloner ../rzmedical, démarrer PostgreSQL Docker, créer rzmedical_test et installer les dépendances
npm run setup:app

# Lancer backend (:4000), admin-panel (:3001) et web (:3000)
npm run start:app
```

> Pour réinitialiser la base de test `rzmedical_test` entre deux campagnes :
> ```powershell
> npm run reset:db
> ```

---

## Utilisation

### Interface Web Studio (recommandé pour la démonstration)

Lance le serveur FastAPI local (`ui/server.py`, port par défaut `8585` configurable via `UI_PORT`) :

```powershell
npm run ui
```

Ouvrez ensuite `http://127.0.0.1:8585` dans votre navigateur pour :
- Sélectionner un des **22 parcours prédéfinis** ou saisir une **URL web libre** avec un objectif de test ;
- Choisir le fournisseur (`ollama` / `groq`), le modèle, le mode (`v1_naif` / `v2_robuste`) et le nombre max d'itérations de self-healing ;
- Suivre l'exécution des 6 agents en temps réel, inspecter le code généré, le score du Test Reviewer et l'historique des runs (`eval/results/pipeline-runs.jsonl`).

### Ligne de commande (CLI)

#### Lister les 22 parcours de la matrice (`W01`–`W12` et `A01`–`A10`)
```powershell
python generator/orchestrator.py list
```

#### Générer et valider des tests sur des parcours prédéfinis
```powershell
# Un ou plusieurs parcours en mode v2_robuste
npm run generate -- --ids W01 A01

# Tous les 22 parcours
npm run generate -- --all

# En mode naïf (baseline IA sans contexte ARIA ni self-healing)
npm run generate -- --mode v1_naif --ids W01

# Générer sans exécuter Playwright
npm run generate -- --ids W01 --skip-exec
```

#### Tester une URL libre
```powershell
npm run run:url -- --url http://localhost:3000/catalogue --objective "Vérifier l'affichage des produits"
```

#### Réparer un script existant
```powershell
npm run heal -- --file tests/generated/v2_robuste/admin/A01.admin.spec.ts --parcours A01
```

#### Extraire manuellement les snapshots ARIA
```powershell
npm run extract:context -- --ids W01 A01
```

---

## Exécution des suites Playwright & vérifications

Les projets Playwright sont configurés dans `playwright.config.ts` (`manual`, `generated-web`, `generated-admin`, `generated`) :

```powershell
# Baseline manuelle (tests/manual/e2e)
npm run test:manual

# Tests générés par l'IA (tests/generated)
npm run test:generated

# Tous les tests Playwright
npm run test:all

# Mode interactif / rapport HTML
npm run test:ui
npm run test:report

# Vérification statique TypeScript
npm run typecheck
```

Pour mesurer la stabilité (*flakiness*) selon le protocole (`docs/protocole-evaluation.md`) :
```powershell
npx playwright test tests/generated --repeat-each=20
```

---

## Structure du dépôt

```text
rzmedical-e2e-ia/
├── README.md                  # Documentation principale
├── .env.example               # Modèle de configuration (Ollama, Groq, URLs, comptes test)
├── package.json               # Scripts npm et dépendances Playwright / TypeScript
├── playwright.config.ts       # Projets Playwright (manual, generated-web, generated-admin, generated)
├── tsconfig.json              # Configuration TypeScript (strict, noEmit)
├── context/                   # Snapshots ARIA et éléments interactifs extraits
├── docs/
│   ├── matrice-parcours.md    # Référentiel des 22 parcours critiques (12 boutique + 10 admin)
│   ├── protocole-evaluation.md# Métriques (exécutabilité, stabilité, couverture, réparation)
│   └── ...                    # Guides du projet
├── eval/
│   └── results/               # Historique JSONL des pipelines (pipeline-runs.jsonl) et rapports
├── generator/
│   ├── orchestrator.py        # Orchestrateur CLI et API des 6 agents
│   ├── generate.py            # Point d'entrée compatible `npm run generate`
│   ├── context_extractor.mjs  # Extracteur Playwright ARIA / DOM
│   ├── parcours.json          # Définition structurée des 22 parcours
│   └── agents/                # analyzer, test_generator, test_reviewer, executor, debugger, self_healing, llm_client
├── prompts/                   # Prompts versionnés (v1_naif, v2_robuste, test_reviewer, debugger, self_healing) et journal
├── scripts/
│   ├── setup-rzmedical.ps1    # Clonage ../rzmedical, PostgreSQL Docker, base rzmedical_test
│   ├── start-rzmedical.ps1    # Lancement des 3 services (ports 3000, 3001, 4000)
│   ├── reset-db.ps1           # Réinitialisation de rzmedical_test
│   └── seed-test-client.ts    # Seed client E2E et données de test
├── tests/
│   ├── manual/                # Suite de référence écrite manuellement (admin-panel)
│   └── generated/             # Tests générés par l'IA (v1_naif, v2_robuste, custom, repaired)
└── ui/
    ├── server.py              # Serveur FastAPI de l'interface studio
    └── index.html             # Interface web de pilotage en temps réel
```

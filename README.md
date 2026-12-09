# RZMedical — Génération et évaluation de tests E2E par IA

Projet de test logiciel assisté par IA (Playwright) appliqué à la plateforme e-commerce **RZMedical**.

Le dépôt de l'application (`../rzmedical`) reste intact et séparé de ce dépôt d'outillage et d'évaluation (`rzmedical-e2e-ia`).

## Système sous test

- **Application :** RZMedical (`web` Next.js sur `:3000`, `admin-panel` Next.js sur `:3001`, `backend` Express + Prisma sur `:4000`, PostgreSQL 16 via Docker)
- **Dépôt d'origine :** https://github.com/emnaghorbel16/rzmedical
- **Commit testé :** `e9dd9ef`
- **Base de test isolée :** `rzmedical_test` (la base `rzmedical_db` n'est jamais modifiée)

## Reproduire la démonstration (5 étapes)

1. **Prérequis :** Node.js 20+, Docker Desktop, Git, Python 3.10+
2. **Préparer RZMedical et la base de test :**
   ```powershell
   .\scripts\setup-rzmedical.ps1
   ```
3. **Lancer les trois services (Backend, Admin, Boutique) :**
   ```powershell
   .\scripts\start-rzmedical.ps1
   ```
4. **Installer les dépendances Playwright :**
   ```powershell
   npm install
   npx playwright install chromium
   ```
5. **Exécuter les tests, générer et évaluer :**
   ```powershell
   npm run test:manual
   npm run generate
   npm run eval
   ```

> Pour remettre la base de test à zéro entre deux campagnes : `.\scripts\reset-db.ps1`

## Structure du dépôt

```text
rzmedical-e2e-ia/
├── README.md                  # Instructions de reproduction
├── package.json               # Dépendances Playwright / TypeScript et scripts
├── playwright.config.ts       # Projets Playwright (manual, generated-web, generated-admin)
├── tsconfig.json              # Vérification statique TypeScript
├── docs/
│   ├── matrice-parcours.md    # 22 parcours critiques (boutique + admin)
│   └── protocole-evaluation.md# Métriques et protocole de mesure
├── prompts/
│   ├── journal.md             # Journal chronologique des prompts et essais
│   └── ...                    # Prompts versionnés (v1_naif, v2_robuste, repair)
├── context/                   # Snapshots ARIA/DOM extraits de RZMedical
├── generator/                 # Extracteur, générateur et boucle de réparation
├── tests/
│   ├── manual/                # Baseline manuelle (admin-panel)
│   └── generated/             # Tests générés par l'IA
├── eval/
│   └── results/               # Rapports JSON, CSV et tableaux comparatifs
└── scripts/
    ├── setup-rzmedical.ps1    # Préparation de ../rzmedical et de rzmedical_test
    ├── start-rzmedical.ps1    # Lancement des 3 services (ports 3000, 3001, 4000)
    ├── reset-db.ps1           # Réinitialisation propre de rzmedical_test
    └── seed-test-client.ts    # Client E2E + exercice fiscal actif + produit fallback
```


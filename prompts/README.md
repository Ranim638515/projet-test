# Génération de tests E2E par IA 

Projet de test logiciel assisté par l'IA : une IA génère des tests
Playwright pour l'application RZMedical, puis nous mesurons leur qualité.

## Système sous test
RZMedical, plateforme e-commerce de dispositifs médicaux
(développée par Emna Ghorbel).
Dépôt d'origine : https://github.com/emnaghorbel16/rzmedical
Version testée : commit dcc58a4

## Reproduire la démonstration
À compléter : prérequis, préparation de RZMedical, lancement,
génération des tests, évaluation.

## Structure
prompts/    journal de prompts et prompts versionnés
generator/  scripts de génération et de correction
context/    pages données à l'IA
eval/       mesures et résultats
tests/      tests de référence (manual) et tests générés (generated)
scripts/    préparation et lancement de RZMedical
docs/       matrice des parcours et rapport
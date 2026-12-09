# Protocole d'évaluation des tests E2E générés par IA

Ce protocole est défini **avant** la génération des tests afin de garantir des mesures reproductibles et honnêtes.

---

## 1. Configurations comparées

| Configuration | Description | Dossier cible |
| :--- | :--- | :--- |
| **Baseline manuelle** | Tests existants écrits à la main (admin mocké) | `tests/manual/` |
| **IA v1 (Naïf)** | Prompt simple sans règles de robustesse ni snapshot ARIA | `tests/generated/v1_naif/` |
| **IA v2 (Robuste)** | Prompt structuré (`getByRole`/`getByLabel`, zéro `waitForTimeout`, `expect` explicites) + snapshot ARIA | `tests/generated/v2_robuste/` |
| **IA Réparation** | Réparation automatique après modifications volontaires de l'UI | `tests/generated/repaired/` |

---

## 2. Métriques calculées

1. **Taux de scripts exécutables (%)**
   $$\text{Exécutabilité} = \frac{\text{Scripts qui compilent (tsc) et s'exécutent sans erreur}}{\text{Total de scripts générés}} \times 100$$

2. **Stabilité / Taux de tests instables (flaky, %)**
   - Chaque test exécutable est lancé **$N = 20$ fois** avec `npx playwright test --repeat-each=20`.
   - Un test est classé **flaky** si ses 20 exécutions ne donnent pas un résultat constant (ex. au moins 1 échec sur 20 alors qu'il passe majoritairement, ou inversement).
   - Les causes de flakiness sont catégorisées : *sélecteur fragile*, *timing/attente*, *état DB partagé*, *rate-limiting*, *animation*.

3. **Couverture des parcours (%)**
   $$\text{Couverture} = \frac{\text{Parcours de la matrice validés par au moins un test vert}}{\text{22 parcours de la matrice}} \times 100$$

4. **Taux d'adaptation après évolution de l'UI (%)**
   - Sur une copie/branche modifiée de l'UI (changement de libellés, classes CSS, ordre du DOM, étape supplémentaire + **1 vrai bug volontaire**), on mesure :
   $$\text{Réparation valide} = \frac{\text{Tests réparés correctement par l'IA (max 3 itérations)}}{\text{Tests cassés par évolution UI légitime}} \times 100$$
   - On relève séparément les **fausses réparations** (cas où l'IA affaiblit ou modifie une assertion pour masquer un vrai bug).

5. **Métriques complémentaires**
   - Nombre moyen d'itérations d'auto-correction (1 à 3).
   - Temps de génération et coût estimé en tokens par test.


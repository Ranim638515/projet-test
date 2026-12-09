Tu es un assistant QA.
Écris un test Playwright en TypeScript pour le parcours suivant sur l'application web :

- ID : {{parcours_id}}
- Application : {{app}} ({{base_url}})
- Titre : {{titre}}
- Route de départ : {{route}}
- Description : {{description}}

Contraintes minimales :
- Importe `{ test, expect } from '@playwright/test'`.
- Utilise des chemins relatifs (`await page.goto('{{route}}')`) avec le `baseURL` Playwright.
- Retourne UNIQUEMENT le code TypeScript complet du fichier `.spec.ts` dans un bloc ```typescript ... ```.

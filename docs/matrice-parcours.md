# Matrice des parcours critiques — RZMedical

Ce document fige les **20 parcours E2E** servant de référence pour mesurer la couverture (`parcours couverts / 20`).

- **Application cible :** RZMedical (`web` sur `:3000`, `admin-panel` sur `:3001`, `backend` sur `:4000`)
- **Commit de référence :** `e9dd9ef` (dépôt voisin `../rzmedical`)
- **Hors périmètre :** assistant conversationnel Groq (non déterministe) et tests des routes API isolées.

---

## 1. Boutique client (`web` — `http://localhost:3000`)

| ID | Parcours | Route(s) | Rôle | Type | Baseline manuelle | Statut IA (`v2`) |
| :--- | :--- | :--- | :--- | :--- | :---: | :---: |
| **W01** | Accès accueil et navigation vers le catalogue | `/`, `/catalogue` | Visiteur | Nominal | Non | À générer |
| **W02** | Filtrage par catégorie et sous-catégorie | `/[category]`, `/[category]/sous-categories/[subcategory]` | Visiteur | Nominal | Non | À générer |
| **W03** | Consultation des marques | `/marques` | Visiteur | Nominal | Non | À générer |
| **W04** | Recherche produit et ouverture fiche produit | `/catalogue`, `/produit/[reference]` | Visiteur | Nominal | Non | À générer |
| **W05** | Ajout au panier et mise à jour des quantités | `/produit/[reference]`, `/panier` | Visiteur | Nominal | Non | À générer |
| **W06** | État panier vide (message / blocage commande) | `/panier` | Visiteur | Erreur / Limite | Non | À générer |
| **W07** | Inscription client réussie | `/inscription` | Visiteur | Nominal | Non | À générer |
| **W08** | Inscription client avec champs obligatoires manquants | `/inscription` | Visiteur | Erreur | Non | À générer |
| **W09** | Connexion client réussie | `/connexion`, `/compte` | Client | Nominal | Non | À générer |
| **W10** | Connexion client avec mauvais mot de passe | `/connexion` | Visiteur | Erreur | Non | À générer |
| **W11** | Passage de commande depuis le panier | `/panier`, `/commande` | Client | Nominal | Non | À générer |
| **W12** | Envoi d'un ticket de support (et validation champs vides) | `/support` | Visiteur / Client | Nominal + Erreur | Non | À générer |

---

## 2. Panneau d'administration (`admin-panel` — `http://localhost:3001`)

| ID | Parcours | Route(s) | Rôle | Type | Baseline manuelle | Statut IA (`v2`) |
| :--- | :--- | :--- | :--- | :--- | :---: | :---: |
| **A01** | Connexion admin réussie et ouverture tableau de bord | `/signin`, `/` | Admin | Nominal | Oui (mocké) | À générer |
| **A02** | Connexion admin avec mauvais identifiants / champs vides | `/signin` | Visiteur | Erreur | Oui (mocké) | À générer |
| **A03** | Redirection des routes protégées sans session | `/`, `/products` | Visiteur | Sécurité | Oui (mocké) | À générer |
| **A04** | Liste, recherche et création d'un produit | `/products` | Admin | Nominal | Oui (partiel mocké) | À générer |
| **A05** | Refus création produit incomplet (validation formulaire) | `/products` | Admin | Erreur | Oui (mocké) | À générer |
| **A06** | Consultation des catégories et marques | `/categories`, `/brands` | Admin | Nominal | Non | À générer |
| **A07** | Consultation et changement de statut d'une commande | `/orders` | Admin | Nominal | Non | À générer |
| **A08** | Consultation et création de devis / facture | `/devis`, `/invoices` | Admin | Nominal | Non | À générer |
| **A09** | Traitement d'un ticket support côté admin | `/support` | Admin | Nominal | Non | À générer |
| **A10** | Déconnexion administrateur | `/` -> `/signin` | Admin | Nominal | Oui (mocké) | À générer |

> Note : la liste ci-dessus comporte **22 parcours** (12 boutique + 10 admin).

---

## 3. Contraintes techniques relevées sur RZMedical

1. **Rate limiting strict sur l'authentification (`backend/src/app.ts`) :**
   `authLimiter` limite `/api/auth/login` et `/api/client-auth/login` à **10 requêtes / 15 min** (sans exception pour `127.0.0.1`). Lors des campagnes de stabilité (`--repeat-each=20`), les tests qui appellent le vrai login doivent soit réutiliser un `storageState`, soit isoler l'étape de login.
2. **Authentification sans OTP email en l'état :**
   Dans le code actuel (`backend/src/modules/auth/auth.service.ts` et `client-auth.routes.ts`), la connexion admin et l'inscription client renvoient directement un JWT sans validation OTP par email, ce qui évite un blocage SMTP.
3. **Next.js `web` sous Windows :**
   Le démarrage de `web` utilise `npx next dev --webpack -p 3000` (contournement Turbopack).


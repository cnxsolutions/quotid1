# Cadrage — Quotid1 v2 : le plan d'investissement mensuel

> Statut : **livré** (29/11/2026) — lots L0 à L7 faits. Décisions D1, D2, D4, D6 tranchées par l'utilisateur ; D3, D5, D7–D12 : recommandation appliquée par défaut. Reste après la V1 : F2 (retour sur investissement pro), fiscalité estimée (D10), assurance-vie, page web.
> Méthode : `dev-cadrage` + `dev-fondamentaux` (dépôt `cnxsolutions/claude-setup`).
> Référence figée : `main` @ `171d7bb` (« Recentre le bot : comptes, charges, revenus fixes, point mensuel et épargne »).

## 0. Ce que j'ai compris (à corriger si faux)

Ton message est issu d'une dictée : j'ai interprété « paiement / coût titre / énergie » comme **PEA / compte-titres / épargne**.

> Chaque fin de mois, tu saisis ton salaire et tes soldes. Quotid1 te dit **combien mettre où** — épargne de sécurité,
> PEA, compte-titres, investissement pro (Google Ads…) — pour que tu investisses **400 à 500 €/mois** sans jamais
> passer sous ton **seuil de sécurité**, avec un objectif à **20 ans**. Les charges (perso / pro / autres) sont
> catégorisées et ce qui reste à dépenser est calculé.

**Diagnostic de l'existant** : le bot sait déjà relever les soldes et en déduire les dépenses, mais l'épargne est un **seul
chiffre fixe** (`budget_settings.savings_target`) : il ne dépend ni des charges du mois, ni d'un seuil de sécurité, ni
d'une fourchette, et il ne distingue ni PEA, ni compte-titres, ni investissement pro. Les charges n'ont pas de catégorie.

## 1. Le projet en une page

| | |
|---|---|
| Objectif | Après chaque point du mois, **un plan d'allocation chiffré** : charges → seuil de sécurité → investissement (PEA / CTO) → investissement pro → reste libre |
| Source qui prévaut | Ton message du 29/11/2026, puis le code existant (`app/core/*`) pour tout ce qui n'est pas dit |
| Utilisateur | Toi seul (`TELEGRAM_ALLOWED_USER_ID`) — pas de multi-utilisateur |
| Interface | Bot Telegram existant (à garder, voir décision D6) |
| Données | Supabase (tables existantes + migrations idempotentes, comme aujourd'hui) |
| Échéance | À fixer (D9) |

**Hors périmètre V1** (YAGNI) : connexion bancaire / courtier automatique, cours de bourse en direct, choix des titres ou
ETF, conseil fiscal personnalisé, suivi des dépenses au ticket (le principe « je ne saisis jamais mes dépenses, elles
se déduisent des soldes » est conservé), multi-utilisateur.

**Conséquences** : tout est saisi à la main une fois par mois ; la projection à 20 ans est une **simulation à
hypothèses modifiables**, jamais une promesse ni un conseil en investissement.

## 2. Inventaire des fonctionnalités

État : ✅ existe · 🟡 à étendre · ❌ à créer.

### Existant

| ID | Fonctionnalité | Source | État |
|---|---|---|---|
| A1 | Comptes avec solde et écart depuis la dernière mise à jour | `accounts.py` | ✅ |
| A2 | Type de compte courant / épargne | `AccountKind` | 🟡 → B2 |
| A3 | Charges mensuelles / annuelles avec mois d'échéance, provisions lissées | `recurring.py`, `models.py` | 🟡 → B1 |
| A4 | Revenus fixes mensuels / annuels | `fixed_incomes` | 🟡 → B1 |
| A5 | Point du mois : soldes + revenus reçus → dépenses déduites | `monthly_point.py` | 🟡 → D1 |
| A6 | Épargne cible mensuelle (un seul chiffre) | `budget_settings` | 🟡 → C1 (remplacée) |
| A7 | Objectifs d'épargne avec échéance, rythme réel mesuré | `savings.py` | ✅ (réutilisé) |
| A8 | Vue globale, rappel du 1er du mois | `overview.py`, `remind_point` | 🟡 |

### Nouveau

| ID | Fonctionnalité | Lot |
|---|---|---|
| B1 | **Catégories** de charges et de revenus : Personnelle · Professionnelle · Autre, modifiables | L1 |
| B2 | **Types de comptes** étendus : Courant · Épargne de sécurité (Livret A/LDDS…) · **PEA** · **Compte-titres** · (Assurance-vie ?) | L1 |
| B3 | Total des charges **par catégorie**, y compris les charges annuelles lissées | L1 |
| C1 | **Réglages d'investissement** : seuil de sécurité, fourchette min–max (400–500 €), répartition PEA/CTO, budget pro | L2 |
| C2 | Seuil de sécurité exprimé en **mois de dépenses** (ou montant fixe) et niveau actuel de l'épargne de sécurité | L2 |
| D1 | **Moteur du plan mensuel** : cascade charges → sécurité → invest. min → pro → invest. jusqu'au max → reste libre | L3 |
| D2 | Écran « Plan du mois » avec alertes (seuil menacé, fourchette impossible, charge annuelle à venir) | L4 |
| D3 | **Confirmation** de ce qui a vraiment été viré (✅ tel quel / ✏️ modifier) et historique plan vs réel | L4 |
| E1 | **Projection à 20 ans** (capital, versements cumulés, gains) selon 3 scénarios de rendement | L5 |
| E2 | Écart à l'objectif à 20 ans et **versement mensuel nécessaire** pour l'atteindre | L5 |
| F1 | **Investissements pro** (Google Ads, outils, formation…) : budget mensuel par ligne, dépensé réel | L6 |
| F2 | Retour sur investissement pro (recette attribuée / dépensé) — *après la V1 si D8 = non* | L6 |
| G1 | UX : accueil guidé (premiers pas), vue globale enrichie, guide d'usage — le clavier à boutons est conservé (décision 29/11/2026), pas de boutons en ligne : assistant de première configuration, textes courts, états vides utiles | L7 |

## 3. Règles métier (à trancher ou à tester à la lettre)

| # | Règle | Garantie |
|---|---|---|
| R1 | **Cascade du plan**, dans cet ordre (modifiable, D1) : ① charges du mois ② provision des charges annuelles ③ vie courante estimée ④ remontée vers le seuil de sécurité ⑤ investissement jusqu'au **minimum** ⑥ budget pro ⑦ investissement jusqu'au **maximum** ⑧ reste libre | Fonction pure, tests table par table |
| R2 | Le plan ne propose **jamais** un montant négatif ; si le revenu ne couvre pas ①–③, le bot le dit avec le manque exact, sans rien investir | Test + alerte |
| R3 | **Seuil de sécurité** = N mois × dépenses mensuelles (charges + vie courante), ou montant fixe. Tant que l'épargne de sécurité est en dessous, la remontée est plafonnée (D3) pour ne pas bloquer l'investissement des mois | Domaine pur |
| R4 | **Vie courante estimée** = moyenne des derniers relevés (déjà mesurée par `MonthReview.living`), à défaut le budget saisi | Réutilise `MonthReview` |
| R5 | Charge annuelle datée : provisionnée 1/12 par mois, **débitée en entier** le mois d'échéance (comportement actuel de `provisions`) — le plan du mois d'échéance en tient compte | Tests existants étendus |
| R6 | **PEA** : plafond de versements 150 000 € ; au-delà, tout va au CTO. Le cumul des versements est suivi | Contrainte + test |
| R7 | Répartition PEA/CTO : règle choisie en D4 ; somme des deux = l'investissement du mois, **arrondi au centime** (`to_cents`) | Test d'arrondi |
| R8 | Les **investissements pro** sont une dépense, pas du patrimoine : ils ne comptent pas dans la projection à 20 ans | Séparation des lignes |
| R9 | La projection ne présente **jamais** un chiffre unique : fourchette de 3 scénarios + rappel « simulation, pas une promesse » | Texte imposé |
| R10 | Un point refait pour un mois **remplace** le précédent (comportement actuel conservé), plan compris | Idempotence en base |

## 4. Architecture

**On garde** : couches `app/core` (domaine pur + dépôts Supabase) / `app/bot` (Telegram), `Decimal` partout,
migrations SQL idempotentes, point mensuel en une transaction (`record_checkpoint`).

**On ajoute** (une règle métier = un seul endroit, `dev-fondamentaux`) :

```
app/core/
  categories.py       B1  catégories (table categories, 3 par défaut)
  invest_settings.py  C1  remplace budget_settings (une ligne de réglages)
  plan.py             D1  fonction pure : build_plan(inputs) -> MonthlyPlan   ← cœur, 100 % testé
  projection.py       E1  fonction pure : project(capital, versement, taux, années)
  pro_invest.py       F1  lignes d'investissement pro
app/bot/
  plan_view.py        D2  rendu de l'écran du plan (<pre> carte, comme views.py)
```

**Modèle de données** (colonnes nullables ou avec défaut, rien de cassant) :

| Table | Changement |
|---|---|
| `categories` | nouvelle : `id, scope ('charge','revenu','compte'), name` ; 3 lignes semées |
| `charges`, `fixed_incomes` | `+ category_id` (défaut : « Personnelle ») |
| `accounts` | `kind` étendu : `courant, epargne, pea, cto` ; `+ cumulative_deposits` (PEA/CTO) |
| `invest_settings` | `safety_months`, `safety_fixed`, `safety_refill_cap`, `invest_min`, `invest_max`, `pea_share`, `horizon_years`, `target_capital` |
| `monthly_plans` | `month, income, lines jsonb, created_at` — le plan proposé |
| `plan_confirmations` | `month, line, planned, actual` — ce qui a été réellement viré |
| `pro_investments` | `id, name, monthly_budget, category_id` |

Contrôles : requêtes agrégées en base, pas de boucle de requêtes (zéro N+1 : `prepare_point` charge déjà en parallèle),
`GRANT … TO anon` comme les migrations actuelles, aucun secret hors `.env`.

**Qualité** : `tests/` ne contient aujourd'hui que `test_config.py`. Le lot L0 ajoute des tests du domaine existant
(`models.py`, `savings.py`) **avant** d'y toucher ; `plan.py` et `projection.py` sont testés cas par cas (revenu
insuffisant, seuil atteint, mois d'échéance annuelle, plafond PEA, arrondis).

## 5. Ce qu'il faut obtenir (de toi)

| Élément | Pour quoi |
|---|---|
| Liste de tes charges avec catégorie (perso / pro / autre) et mois des charges annuelles | B1, R5 |
| Soldes actuels et **types** de tes comptes (Livret A ? PEA ouvert depuis quand ? CTO chez quel courtier ?) | B2, R6 |
| Cumul déjà versé sur le PEA (pour le plafond et l'ancienneté fiscale) | R6 |
| Ton **objectif à 20 ans** : un capital cible, ou un revenu mensuel visé (D5) | E2 |
| Tes lignes pro actuelles (Google Ads : budget mensuel ?) | F1 |
| Rien à payer : pas d'API tierce, Supabase et Telegram déjà en place | — |

## 6. Découpage en lots

Une branche, une PR, une CI verte, une recette par lot (`dev-mise-en-production`). Ordre : **risque** puis valeur.

| Lot | Contenu | Couvre | Dépend de | Taille |
|---|---|---|---|---|
| **L0** Socle ✅ (29/11/2026, branche `feat/L0-socle`, PR à ouvrir) | `CLAUDE.md` du projet, tests du domaine existant (51 tests), CI (ruff + pytest, Python 3.12) | — | — | 0,5–1 j |
| **L1** Catégories & types ✅ (29/11/2026) | migration + écrans charges/revenus/comptes | B1 B2 B3 | L0 | 1–1,5 j |
| **L2** Réglages ✅ (29/11/2026) | seuil, fourchette, répartition, assistant de config | C1 C2 | L1 | 1 j |
| **L3** Moteur du plan ✅ (29/11/2026) | `plan.py` pur + tests exhaustifs (**le lot à risque**) | D1 R1–R7 | L2 | 1,5–2 j |
| **L4** Plan dans le point ✅ (29/11/2026) | écran du plan, confirmation, historique | D2 D3 | L3 | 1,5 j |
| **L5** Projection 20 ans ✅ (29/11/2026) | `projection.py`, 3 scénarios, écart à l'objectif | E1 E2 | L3 | 1 j |
| **L6** Investissements pro ✅ (29/11/2026) | lignes pro, intégration au plan | F1 (F2 si D8) | L3 | 1 j |
| **L7** Finition UX ✅ (29/11/2026) | accueil guidé, vue globale enrichie, guide d'usage (graphique livré en L5, boutons en ligne écartés) | G1 | L4 | 1 j |

**Si le délai serre, on coupe** : F2, le graphique de L7, l'assurance-vie.
**Ne se coupe jamais** : tests du moteur (R2, R3, R6, R7), migrations idempotentes, aucun secret commité, aucun montant
négatif proposé.

## 7. Décisions à prendre

| # | Question | Recommandation |
|---|---|---|
| D1 | Ordre de la cascade : sécurité d'abord, ou les 400 € d'investissement d'abord ? | ✅ **Sécurité d'abord, remontée plafonnée** (D3) (décidé le 29/11/2026) |
| D2 | Seuil de sécurité : N mois de dépenses ou montant fixe ? | ✅ **Mois de dépenses** (décidé le 29/11/2026) — valeur N à choisir : 3 si revenu stable, 6 si revenu pro variable |
| D3 | Plafond de la remontée vers le seuil par mois | **150 €/mois** par défaut, réglable |
| D4 | Répartition PEA / CTO | ✅ **PEA d'abord, ratio réglable** (ex. 70/30), tout au CTO au plafond du PEA (décidé le 29/11/2026) |
| D5 | Objectif à 20 ans : capital cible ou revenu mensuel visé ? | **Revenu mensuel visé** (« me mettre bien ») converti en capital par une règle de retrait de 4 % |
| D6 | Interface : Telegram seul ou + page web ? | ✅ **Telegram seul en V1** : boutons en ligne + 1 graphique image (décidé le 29/11/2026) |
| D7 | Catégories : 3 fixes ou modifiables ? | **3 par défaut, modifiables** (tu peux ajouter « Association », « Famille »…) |
| D8 | Suivre le retour sur investissement pro (recette Google Ads) ? | **Après la V1** ; en V1, seulement budget et dépensé |
| D9 | Échéance et ordre des lots | L0 → L3 en priorité (le plan chiffré), le reste ensuite |
| D10 | Fiscalité dans la projection | **Brute en V1**, fiscalité estimée en réglage ensuite (taux à vérifier, ils changent) |
| D11 | Hypothèses de rendement des 3 scénarios | **3 % / 5 % / 7 % par an**, avant inflation, modifiables |
| D12 | Confirmer le réel viré : saisie ou déduction ? | **Un tap par ligne** (✅ / ✏️) : les gains de marché empêchent de déduire un versement d'une variation de solde PEA/CTO |

## 8. Risques

| Risque | Parade |
|---|---|
| La projection est lue comme une promesse | 3 scénarios, mention imposée (R9), aucun conseil de produit |
| Charge annuelle oubliée → le plan du mois d'échéance est faux | Rappel à l'avance (déjà là), alerte dans le plan (D2) |
| Revenu pro variable → seuil trop optimiste | Seuil en 6 mois proposé, dépenses lissées sur les derniers relevés |
| Régression du point du mois existant | Tests du domaine **avant** modification (L0), migrations additives |
| Écran trop dense sur Telegram (375 px) | Largeur 28 caractères comme `views.py`, détail à la demande |
| Taux et plafonds fiscaux qui changent | Paramètres en base, jamais en dur ; vérification avant d'afficher un chiffre fiscal |

---

## Annexe — maquette de l'écran « Plan du mois » (exemple chiffré fictif)

```
📍 Plan de novembre
Salaire reçu            2 800 €

CHARGES
  Perso               1 050 €
  Pro                   120 €
  Provision annuelles    60 €
VIE COURANTE (moy.)     600 €
─────────────────────────────
Reste à répartir        970 €

ÉPARGNE DE SÉCURITÉ   + 150 €
  4 800 € / 5 310 € (2,7 mois sur 3)
INVESTIR              + 500 €
  PEA                   350 €
  Compte-titres         150 €
PRO · Google Ads      + 150 €
─────────────────────────────
Reste libre             170 €

🎯 À ce rythme : ≈ 205 000 € dans 20 ans
   (prudent 164 k · attendu 205 k · optimiste 260 k)

[✅ Tout est fait]  [✏️ Ajuster]  [📊 Détail]
```

Lecture : charges 1 170 + provision 60 + vie 600 = 1 830 → reste 970 → sécurité 150 → invest. 400 (minimum) →
pro 150 → invest. +100 (jusqu'au maximum 500) → libre 170. Projection : 500 €/mois versés pendant 20 ans à 3 / 5 / 7 %
par an, avant impôts et inflation (intérêts composés mensuels), sans capital de départ.

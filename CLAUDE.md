# Quotid1

Bot Telegram personnel de budget : l'utilisateur relève ses soldes une fois par mois (le « point »), les dépenses
s'en déduisent, et le bot propose le **plan du mois** (sécurité, PEA / compte-titres, investissements pro).
Cadrage et décisions : `docs/cadrage.md` ; routine d'usage : `docs/guide-utilisateur.md` ; mise en production et
migrations : `docs/deploiement.md`.

Règles d'ingénierie : skill `dev-fondamentaux`, cadrage : `dev-cadrage`, livraison : `dev-mise-en-production`
(dépôt `cnxsolutions/claude-setup`).

## Commandes

```bash
# Python 3.10 : version de la production (Oracle) et de la CI. Ne rien utiliser de plus récent
# (pas de `type X = …`, pas de `typing.Self`, dépendances compatibles 3.10).
python3.10 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt -r requirements-dev.txt

ruff check . && ruff format --check .   # exactement ce que lance la CI
pytest -q
python main.py                          # lance le bot (nécessite .env)
```

## Architecture

- `app/core/` : domaine et dépôts Supabase. `models.py`, `savings.py`, `plan.py` (moteur du plan mensuel),
  `projection.py` et `onboarding.py` sont **purs** : aucun accès réseau, aucune dépendance Telegram. Toute règle métier
  vit là, pas dans le bot. `monthly_point.py` orchestre le point (bilan + plan) ; `plans.py`, `invest_settings.py`,
  `pro_investments.py`, `categories.py` sont des dépôts Supabase.
- `app/bot/` : Telegram uniquement (menus, saisie, rendu HTML). Pas de calcul métier.
- `migrations/` : SQL manuel, à jouer dans Supabase > SQL Editor **avant** de merger la PR qui en dépend.

## Invariants

- Montants en `Decimal`, arrondis au centime par `to_cents`. Jamais de `float`.
- Un mois = la date de son premier jour. La paie tombe en fin de mois : `closed_month` fixe le mois clôturé.
- L'utilisateur ne saisit jamais ses dépenses : `dépensé = revenus reçus − épargné`, où `épargné` = évolution des comptes
  hors placements + versements confirmés sur PEA / compte-titres. Les plus-values de bourse n'y entrent pas.
- Le plan ne propose jamais un montant négatif ; si le salaire ne couvre pas charges + provisions + reste à vivre (courses, sorties…), rien
  n'est investi. Toute projection affiche trois scénarios et la mention « simulation, pas une promesse ».
- Charges et revenus fixes sont informatifs : ils ne modifient jamais un solde.
- Une migration déjà jouée ne se modifie pas (en écrire une nouvelle) ; colonne ajoutée = nullable ou avec défaut ;
  scripts idempotents (`IF NOT EXISTS`, `CREATE OR REPLACE`).
- Bot strictement personnel : tout utilisateur autre que `TELEGRAM_ALLOWED_USER_ID` est ignoré.

## Environnement et tests

- Secrets dans `.env` (modèle : `.env.example`), jamais commité.
- `tests/conftest.py` **écrase** les variables d'environnement par des valeurs factices : aucun test ne peut
  toucher la vraie base. Ne jamais pointer le développement sur la base de production.
- Tout nouveau calcul du domaine arrive avec ses tests (cas nominal, cas limites, montants négatifs, arrondis).

## Design du bot

- Messages en HTML Telegram ; tableaux en `<pre>` de 28 caractères de large (lisible à 375 px).
- Textes en français, courts, avec un état vide qui dit quoi faire ; action destructrice = confirmation.

## Flux de travail

Une branche par lot (`feat/L<n>-<nom>`), une PR, CI verte, squash merge sur feu vert. Pas de push direct sur `main`.
Décisions et lots du cadrage cochés au fil de l'eau.

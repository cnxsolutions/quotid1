# Quotid1

Bot Telegram personnel de budget : l'utilisateur relève ses soldes une fois par mois (le « point »), les dépenses
s'en déduisent. Évolution en cours : plan d'investissement mensuel (voir `docs/cadrage.md`, lots L0 → L7).

Règles d'ingénierie : skill `dev-fondamentaux`, cadrage : `dev-cadrage`, livraison : `dev-mise-en-production`
(dépôt `cnxsolutions/claude-setup`).

## Commandes

```bash
# Python 3.10+ requis (le code utilise `X | None`) ; 3.12 en CI
python3.12 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt -r requirements-dev.txt

ruff check . && ruff format --check .   # exactement ce que lance la CI
pytest -q
python main.py                          # lance le bot (nécessite .env)
```

## Architecture

- `app/core/` : domaine et dépôts Supabase. `models.py`, `savings.py` (et les futurs `plan.py`, `projection.py`) sont
  **purs** : aucun accès réseau, aucune dépendance Telegram. Toute règle métier vit là, pas dans le bot.
- `app/bot/` : Telegram uniquement (menus, saisie, rendu HTML). Pas de calcul métier.
- `migrations/` : SQL manuel, à jouer dans Supabase > SQL Editor **avant** de merger la PR qui en dépend.

## Invariants

- Montants en `Decimal`, arrondis au centime par `to_cents`. Jamais de `float`.
- Un mois = la date de son premier jour. La paie tombe en fin de mois : `closed_month` fixe le mois clôturé.
- L'utilisateur ne saisit jamais ses dépenses : `dépensé = revenus reçus − évolution du total des comptes`.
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

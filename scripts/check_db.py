"""Contrôle de la base réelle, en LECTURE SEULE : lance les requêtes du bot, les calculs et les écrans.

Usage (depuis la racine, avec un .env local dont SUPABASE_URL / SUPABASE_KEY visent la base à contrôler) :
    PYTHONPATH=. .venv/bin/python scripts/check_db.py

N'écrit rien : seules des lectures sont exécutées. Aucune donnée n'est affichée, seulement OK ou l'erreur.
Le jeton Telegram du .env local peut être factice : le bot n'est pas lancé.
"""

import sys
from collections.abc import Callable
from decimal import Decimal

failures: list[str] = []


def check(name: str, action: Callable[[], object]) -> None:
    try:
        action()
    except Exception as error:  # noqa: BLE001 - on veut tout afficher, pas s'arrêter au premier échec
        failures.append(name)
        print(f"ÉCHEC  {name}\n       → {type(error).__name__}: {str(error)[:400]}")
    else:
        print(f"OK     {name}")


def main() -> int:
    try:
        from app.core.config import SUPABASE_URL  # noqa: F401
    except KeyError as missing:
        print(f"Variable manquante dans .env : {missing}")
        return 2

    from app.bot import views
    from app.bot.chart import render_chart
    from app.core.accounts import accounts
    from app.core.budget_settings import budget_settings
    from app.core.categories import charge_categories, income_categories
    from app.core.checkpoints import checkpoints
    from app.core.clock import today
    from app.core.goals import goals
    from app.core.invest_settings import invest_settings
    from app.core.models import ZERO
    from app.core.monthly_point import plan_inputs, prepare_point
    from app.core.overview import load_overview, load_projection, load_savings_plan, load_steps
    from app.core.plan import build_plan
    from app.core.plans import plans
    from app.core.pro_investments import pro_investments
    from app.core.recurring import charges, fixed_incomes

    day = today()
    print("— Lectures table par table")
    check("comptes", accounts.all)
    check("charges (avec catégorie)", charges.all)
    check("revenus fixes (avec catégorie)", fixed_incomes.all)
    check("catégories de charges", charge_categories.all)
    check("catégories de revenus", income_categories.all)
    check("réglages d'investissement", invest_settings.load)
    check("investissements pro", pro_investments.all)
    check("relevés (colonnes du plan)", lambda: checkpoints.recent(5))
    check("plans mensuels", plans.latest)
    check("objectif d'épargne historique", budget_settings.savings_target)
    check("objectifs d'épargne", goals.all)

    print("— Chargements de l'application")
    check("vue globale", load_overview)
    check("épargne", lambda: load_savings_plan(day))
    check("premiers pas", load_steps)
    check("projection", load_projection)

    print("— Point du mois (sans enregistrer)")
    state: dict[str, object] = {}

    def prepare() -> None:
        state["draft"] = prepare_point(day)

    check("préparation du point", prepare)
    draft = state.get("draft")
    if draft is not None:

        def compute() -> None:
            balances = {a.id: a.balance for a in draft.accounts}  # type: ignore[attr-defined]
            state["plan"] = build_plan(plan_inputs(draft, balances, draft.expected_income, ZERO))  # type: ignore[arg-type,attr-defined]

        check("calcul du plan", compute)

    print("— Affichage")
    check("écran vue globale", lambda: views.render_overview(load_overview(), day))
    check("écran accueil", lambda: views.render_home(load_steps()))
    check("écran réglages", lambda: views.render_settings(invest_settings.load()))
    check("écran projection", lambda: views.render_projection(load_projection()))
    check("graphique de projection", lambda: render_chart(load_projection()))
    plan = state.get("plan")
    if plan is not None and draft is not None:
        check(
            "écran du plan",
            lambda: views.render_plan(plan, day, [], load_projection()),  # type: ignore[arg-type]
        )
    _ = Decimal  # import conservé pour les évolutions du contrôle

    print()
    if failures:
        print(f"{len(failures)} contrôle(s) en échec : {', '.join(failures)}")
        return 1
    print("Tous les contrôles de lecture passent.")
    return 0


if __name__ == "__main__":
    sys.exit(main())

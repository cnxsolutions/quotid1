"""Chargement des vues de synthèse : vue globale et épargne."""

from concurrent.futures import ThreadPoolExecutor
from datetime import date
from decimal import Decimal

from app.core.accounts import accounts
from app.core.checkpoints import checkpoints
from app.core.goals import goals
from app.core.invest_settings import InvestSettings, invest_settings
from app.core.models import (
    AccountKind,
    Overview,
    add_months,
    budget_month,
    first_of_month,
    monthly_total,
    total_balance,
)
from app.core.monthly_point import reviews_from
from app.core.onboarding import Step, build_steps
from app.core.plan import LIVING_WINDOW, accrued_provisions, estimate_living, safety_threshold
from app.core.plans import plans
from app.core.pro_investments import pro_investments
from app.core.projection import Projection, build_projection
from app.core.recurring import charges, fixed_incomes
from app.core.savings import PACE_WINDOW, SavingsPlan, build_plan


def load_overview() -> Overview:
    # Lectures indépendantes : en parallèle pour ne pas cumuler les latences réseau.
    with ThreadPoolExecutor(max_workers=7) as pool:
        accounts_future = pool.submit(accounts.all)
        incomes_future = pool.submit(fixed_incomes.all)
        charges_future = pool.submit(charges.all)
        settings_future = pool.submit(invest_settings.load)
        checkpoint_future = pool.submit(checkpoints.latest)
        plan_future = pool.submit(plans.latest)
        pro_future = pool.submit(pro_investments.monthly_budget)
        history_future = pool.submit(checkpoints.recent, LIVING_WINDOW + 3)
        latest_plan = plan_future.result()
        settings = settings_future.result()
        living, living_known = estimate_living(
            reviews_from(history_future.result(), date.max), settings.living_estimate
        )
        return Overview(
            accounts=tuple(accounts_future.result()),
            incomes=tuple(incomes_future.result()),
            charges=tuple(charges_future.result()),
            # L'investissement visé chaque mois est le minimum réglé dans ⚙️ Réglages : une seule source de vérité.
            savings_target=settings.invest_min,
            invest_max=settings.invest_max,
            last_checkpoint=checkpoint_future.result(),
            last_plan=None if latest_plan is None else latest_plan.lines,
            pro_budget=pro_future.result(),
            living_estimate=living if living_known else None,
            last_plan_month=None if latest_plan is None else add_months(latest_plan.month, 1),
        )


def load_savings_plan(day: date) -> SavingsPlan:
    with ThreadPoolExecutor(max_workers=6) as pool:
        accounts_future = pool.submit(accounts.all)
        goals_future = pool.submit(goals.all)
        history_future = pool.submit(checkpoints.recent, max(PACE_WINDOW, LIVING_WINDOW + 3))
        incomes_future = pool.submit(fixed_incomes.all)
        charges_future = pool.submit(charges.all)
        settings_future = pool.submit(invest_settings.load)
        account_list = accounts_future.result()
        settings = settings_future.result()
        history = history_future.result()
        charge_list = charges_future.result()
        monthly_charges = monthly_total(charge_list)
        # Même quotidien et même seuil que dans le plan du mois : les écrans racontent les mêmes chiffres.
        living, living_known = estimate_living(reviews_from(history, date.max), settings.living_estimate)
        return build_plan(
            savings_balance=total_balance(account_list, AccountKind.SAVINGS),
            has_savings_accounts=any(a.kind is AccountKind.SAVINGS for a in account_list),
            history=history[:PACE_WINDOW],
            savings_target=settings.invest_min,
            monthly_incomes=monthly_total(incomes_future.result()),
            monthly_charges=monthly_charges,
            goals=goals_future.result(),
            current_month=first_of_month(day),
            living_estimate=living if living_known else None,
            safety_threshold=safety_threshold(settings, monthly_charges + living),
            reserved_provisions=accrued_provisions(charge_list, budget_month(day).month),
        )


def load_projection() -> Projection:
    """Projection depuis la valeur actuelle des placements et le versement du dernier plan (sinon le minimum réglé)."""
    with ThreadPoolExecutor(max_workers=3) as pool:
        accounts_future = pool.submit(accounts.all)
        settings_future = pool.submit(invest_settings.load)
        plan_future = pool.submit(plans.latest)
        settings = settings_future.result()
        capital = sum((a.balance for a in accounts_future.result() if a.kind.is_investment), Decimal(0))
        latest = plan_future.result()
        monthly = latest.planned("pea") + latest.planned("cto") if latest is not None else settings.invest_min
        return build_projection(settings, capital, monthly)


def load_steps() -> list[Step]:
    """Avancement des premiers pas, pour l'écran d'accueil."""
    with ThreadPoolExecutor(max_workers=5) as pool:
        accounts_future = pool.submit(accounts.all)
        incomes_future = pool.submit(fixed_incomes.all)
        charges_future = pool.submit(charges.all)
        settings_future = pool.submit(invest_settings.load)
        checkpoint_future = pool.submit(checkpoints.latest)
        return build_steps(
            accounts=len(accounts_future.result()),
            incomes=len(incomes_future.result()),
            charges=len(charges_future.result()),
            settings_customized=settings_future.result() != InvestSettings(),
            has_point=checkpoint_future.result() is not None,
        )

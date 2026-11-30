"""Chargement des vues de synthèse : vue globale et épargne."""

from concurrent.futures import ThreadPoolExecutor
from datetime import date
from decimal import Decimal

from app.core.accounts import accounts
from app.core.budget_settings import budget_settings
from app.core.checkpoints import checkpoints
from app.core.goals import goals
from app.core.invest_settings import InvestSettings, invest_settings
from app.core.models import AccountKind, Overview, first_of_month, monthly_total, total_balance
from app.core.onboarding import Step, build_steps
from app.core.plans import plans
from app.core.projection import Projection, build_projection
from app.core.recurring import charges, fixed_incomes
from app.core.savings import PACE_WINDOW, SavingsPlan, build_plan


def load_overview() -> Overview:
    # Lectures indépendantes : en parallèle pour ne pas cumuler les latences réseau.
    with ThreadPoolExecutor(max_workers=6) as pool:
        accounts_future = pool.submit(accounts.all)
        incomes_future = pool.submit(fixed_incomes.all)
        charges_future = pool.submit(charges.all)
        target_future = pool.submit(budget_settings.savings_target)
        checkpoint_future = pool.submit(checkpoints.latest)
        plan_future = pool.submit(plans.latest)
        latest_plan = plan_future.result()
        return Overview(
            accounts=tuple(accounts_future.result()),
            incomes=tuple(incomes_future.result()),
            charges=tuple(charges_future.result()),
            savings_target=target_future.result(),
            last_checkpoint=checkpoint_future.result(),
            last_plan=None if latest_plan is None else latest_plan.lines,
        )


def load_savings_plan(day: date) -> SavingsPlan:
    with ThreadPoolExecutor(max_workers=6) as pool:
        accounts_future = pool.submit(accounts.all)
        goals_future = pool.submit(goals.all)
        history_future = pool.submit(checkpoints.recent, PACE_WINDOW)
        incomes_future = pool.submit(fixed_incomes.all)
        charges_future = pool.submit(charges.all)
        target_future = pool.submit(budget_settings.savings_target)
        account_list = accounts_future.result()
        return build_plan(
            savings_balance=total_balance(account_list, AccountKind.SAVINGS),
            has_savings_accounts=any(a.kind is AccountKind.SAVINGS for a in account_list),
            history=history_future.result(),
            savings_target=target_future.result(),
            monthly_incomes=monthly_total(incomes_future.result()),
            monthly_charges=monthly_total(charges_future.result()),
            goals=goals_future.result(),
            current_month=first_of_month(day),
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

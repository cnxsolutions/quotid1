"""Point du mois : relever tous les soldes, puis en déduire dépenses et épargne, et proposer le plan du mois."""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, replace
from datetime import date
from decimal import Decimal

from app.core.accounts import accounts
from app.core.checkpoints import checkpoints
from app.core.invest_settings import InvestSettings, invest_settings
from app.core.models import (
    ZERO,
    Account,
    AccountKind,
    Checkpoint,
    Frequency,
    MonthReview,
    RecurringItem,
    add_months,
    charges_due,
    closed_month,
    month_diff,
    monthly_total,
    provisions,
    to_cents,
    total_balance,
    upcoming_due,
)
from app.core.plan import (
    LIVING_WINDOW,
    MonthlyPlan,
    PlanInputs,
    accrued_provisions,
    build_plan,
    estimate_living,
    pea_room,
    safety_threshold,
)
from app.core.plans import PlanRecord, plan_lines, plans
from app.core.pro_investments import pro_investments
from app.core.projection import Projection, build_projection
from app.core.recurring import charges, fixed_incomes

UPCOMING_MONTHS = 2  # le mois qui commence et le suivant


@dataclass(frozen=True)
class PointDraft:
    """Tout ce qu'il faut pour mener le point, chargé en une fois au début."""

    month: date
    accounts: tuple[Account, ...]
    previous: Checkpoint | None
    replacing: bool
    monthly_fixed_incomes: Decimal
    charges: tuple[RecurringItem, ...]
    savings_target: Decimal
    settings: InvestSettings = InvestSettings()
    reviews: tuple[MonthReview, ...] = ()  # derniers bilans, du plus récent au plus ancien
    previous_plan: PlanRecord | None = None  # plan du point précédent, dont les virements sont à confirmer
    pro_budget: Decimal = ZERO

    @property
    def covered_months(self) -> list[date]:
        """Mois couverts depuis le point précédent (plusieurs si des points ont été sautés)."""
        if self.previous is None:
            return []
        return [add_months(self.previous.month, i) for i in range(1, month_diff(self.previous.month, self.month) + 1)]

    @property
    def months(self) -> int:
        return max(1, len(self.covered_months))

    @property
    def expected_income(self) -> Decimal:
        return self.monthly_fixed_incomes * self.months

    @property
    def monthly_charges(self) -> Decimal:
        return monthly_total(self.charges)

    @property
    def needs_confirmation(self) -> bool:
        """Des virements du plan précédent restent à confirmer."""
        return self.previous_plan is not None and not self.previous_plan.confirmed

    @property
    def investment_accounts(self) -> tuple[Account, ...]:
        return tuple(account for account in self.accounts if account.kind.is_investment)


@dataclass(frozen=True)
class PointOutcome:
    checkpoint: Checkpoint
    review: MonthReview | None
    replaced: bool
    upcoming: list[tuple[date, RecurringItem]]
    has_undated_yearly: bool
    plan: MonthlyPlan | None = None
    plan_month: date | None = None
    projection: Projection | None = None


def reviews_from(history: list[Checkpoint], before: date) -> tuple[MonthReview, ...]:
    """Bilans entre points consécutifs antérieurs à `before`, du plus récent au plus ancien."""
    past = sorted((c for c in history if c.month < before), key=lambda c: c.month, reverse=True)
    return tuple(MonthReview(previous=older, current=newer) for newer, older in zip(past, past[1:], strict=False))


def prepare_point(day: date) -> PointDraft:
    month = closed_month(day)
    # Lectures indépendantes : en parallèle pour ne pas cumuler les latences réseau.
    with ThreadPoolExecutor(max_workers=8) as pool:
        accounts_future = pool.submit(accounts.all)
        previous_future = pool.submit(checkpoints.latest_before, month)
        existing_future = pool.submit(checkpoints.exists, month)
        incomes_future = pool.submit(fixed_incomes.all)
        charges_future = pool.submit(charges.all)
        settings_future = pool.submit(invest_settings.load)
        history_future = pool.submit(checkpoints.recent, LIVING_WINDOW + 3)
        pro_future = pool.submit(pro_investments.monthly_budget)
        settings = settings_future.result()
        previous = previous_future.result()
        previous_plan = plans.get(previous.month) if previous is not None else None
        return PointDraft(
            month=month,
            accounts=tuple(accounts_future.result()),
            previous=previous,
            replacing=existing_future.result(),
            monthly_fixed_incomes=monthly_total(incomes_future.result()),
            charges=tuple(charges_future.result()),
            savings_target=settings.invest_min,
            settings=settings,
            reviews=reviews_from(history_future.result(), month),
            previous_plan=previous_plan,
            pro_budget=pro_future.result(),
        )


def plan_inputs(draft: PointDraft, balances: dict[int, Decimal], income: Decimal, confirmed_pea: Decimal) -> PlanInputs:
    """Entrées du moteur : soldes relevés, salaire reçu (ramené à un mois), charges et réglages."""
    budget = add_months(draft.month, 1)
    current = tuple(
        Account(a.id, a.name, a.kind, balances.get(a.id, a.balance), a.previous_balance, a.updated_on, a.deposits)
        for a in draft.accounts
    )
    yearly = [c for c in draft.charges if c.frequency is Frequency.YEARLY]
    monthly_items = [c for c in draft.charges if c.frequency is Frequency.MONTHLY]
    monthly_charges = monthly_total(monthly_items)
    yearly_provisions = monthly_total(yearly)
    living, living_known = estimate_living(draft.reviews, draft.settings.living_estimate)
    expenses = monthly_charges + yearly_provisions + living
    pea_accounts = [a for a in current if a.kind is AccountKind.PEA]
    room = pea_room([a.deposits for a in pea_accounts] + [confirmed_pea], has_pea=bool(pea_accounts))
    return PlanInputs(
        income=to_cents(income / draft.months),
        monthly_charges=monthly_charges,
        provisions=yearly_provisions,
        living=living,
        living_known=living_known,
        safety_level=total_balance(current, AccountKind.SAVINGS) - accrued_provisions(draft.charges, budget.month),
        safety_threshold=safety_threshold(draft.settings, expenses),
        safety_refill_cap=draft.settings.safety_refill_cap,
        invest_min=draft.settings.invest_min,
        invest_max=draft.settings.invest_max,
        pea_share=draft.settings.pea_share,
        pea_room=room,
        pro_budget=draft.pro_budget,
    )


def _final_balances(draft: PointDraft, balances: dict[int, Decimal]) -> dict[int, Decimal]:
    """Solde de chaque compte après le point : le solde relevé, sinon l'ancien."""
    return {account.id: balances.get(account.id, account.balance) for account in draft.accounts}


def _fresh_review(
    draft: PointDraft,
    day: date,
    balances: dict[int, Decimal],
    income: Decimal,
    savings_target: Decimal,
    actual: dict[str, Decimal] | None,
) -> MonthReview | None:
    """Bilan du point en cours, calculé avant l'enregistrement avec les mêmes valeurs que le relevé."""
    if draft.previous is None:
        return None
    final = _final_balances(draft, balances)
    months = draft.covered_months
    kinds = {account.id: account.kind for account in draft.accounts}
    preview = Checkpoint(
        month=draft.month,
        taken_on=day,
        total_balance=sum(final.values(), ZERO),
        income=income,
        fixed_incomes=draft.monthly_fixed_incomes,
        charges=draft.monthly_charges,
        savings_target=savings_target,
        savings_balance=sum((v for a, v in final.items() if kinds[a] is AccountKind.SAVINGS), ZERO),
        charges_due=charges_due(draft.charges, months),
        provisions=provisions(draft.charges, months),
        invest_balance=sum((v for a, v in final.items() if kinds[a].is_investment), ZERO),
        invest_deposits=None if actual is None else actual.get("pea", ZERO) + actual.get("cto", ZERO),
        pro_spent=None if actual is None else actual.get("pro", ZERO),
    )
    return MonthReview(previous=draft.previous, current=preview)


def _confirmed_amounts(draft: PointDraft, chosen: dict[str, Decimal] | None) -> dict[str, Decimal] | None:
    """Virements du plan précédent : ceux déjà confirmés, sinon ceux que l'utilisateur vient de confirmer."""
    if draft.previous_plan is None:
        return None
    if draft.previous_plan.actual is not None:
        return draft.previous_plan.actual
    return chosen


def save_point(
    draft: PointDraft,
    day: date,
    balances: dict[int, Decimal],
    income: Decimal,
    confirmed: dict[str, Decimal] | None = None,
) -> PointOutcome:
    months = draft.covered_months
    actual = _confirmed_amounts(draft, confirmed)
    deposits = (actual.get("pea", ZERO) + actual.get("cto", ZERO)) if actual is not None else None
    pro_spent = actual.get("pro", ZERO) if actual is not None else None
    # Objectif d'épargne du mois écoulé : ce que le plan précédent prévoyait de mettre de côté et d'investir.
    previous_plan = draft.previous_plan
    savings_target = (
        previous_plan.planned("safety") + previous_plan.planned("pea") + previous_plan.planned("cto")
        if previous_plan is not None
        else draft.savings_target
    )
    # Le bilan qui vient d'être mesuré est la meilleure estimation de la vie courante : il alimente le plan.
    fresh = _fresh_review(draft, day, balances, income, savings_target, actual)
    planning_draft = replace(draft, reviews=(fresh, *draft.reviews) if fresh is not None else draft.reviews)
    plan = build_plan(
        plan_inputs(planning_draft, balances, income, actual.get("pea", ZERO) if actual is not None else ZERO)
    )
    to_confirm = confirmed if previous_plan is not None and not previous_plan.confirmed else None
    checkpoint = checkpoints.record(
        month=draft.month,
        taken_on=day,
        balances=balances,
        income=income,
        fixed_incomes=draft.monthly_fixed_incomes,
        charges=draft.monthly_charges,
        charges_due=charges_due(draft.charges, months),
        provisions=provisions(draft.charges, months),
        savings_target=savings_target,
        invest_deposits=deposits,
        pro_spent=pro_spent,
        plan=plan_lines(plan),
        confirmed_month=previous_plan.month if previous_plan is not None and to_confirm is not None else None,
        confirmed=None if to_confirm is None else {key: str(to_cents(value)) for key, value in to_confirm.items()},
    )
    review = MonthReview(previous=draft.previous, current=checkpoint) if draft.previous is not None else None
    final = _final_balances(draft, balances)
    invest_capital = sum((final[account.id] for account in draft.investment_accounts), ZERO)
    return PointOutcome(
        checkpoint=checkpoint,
        review=review,
        replaced=draft.replacing,
        upcoming=upcoming_due(draft.charges, add_months(draft.month, 1), UPCOMING_MONTHS),
        has_undated_yearly=any(c.frequency is Frequency.YEARLY and c.due_month is None for c in draft.charges),
        plan=plan,
        plan_month=add_months(draft.month, 1),
        projection=build_projection(draft.settings, invest_capital, plan.invest),
    )


@dataclass(frozen=True)
class RecomputedPlan:
    plan: MonthlyPlan
    plan_month: date
    projection: Projection
    upcoming: list[tuple[date, RecurringItem]]


def recompute_plan(day: date) -> RecomputedPlan | None:
    """Recalcule le plan du dernier point avec les réglages et les soldes d'aujourd'hui, sans refaire le point.

    Renvoie None s'il n'y a pas encore de point pour le mois à clôturer.
    """
    draft = prepare_point(day)
    saved = checkpoints.latest()
    if saved is None or saved.month != draft.month:
        return None
    actual = draft.previous_plan.actual if draft.previous_plan is not None else None
    reviews = draft.reviews
    if draft.previous is not None:
        reviews = (MonthReview(previous=draft.previous, current=saved), *reviews)
    balances = {account.id: account.balance for account in draft.accounts}
    confirmed_pea = actual.get("pea", ZERO) if actual is not None else ZERO
    plan = build_plan(plan_inputs(replace(draft, reviews=reviews), balances, saved.income, confirmed_pea))
    plans.update_lines(draft.month, plan_lines(plan))
    invest_capital = sum((balances[account.id] for account in draft.investment_accounts), ZERO)
    return RecomputedPlan(
        plan=plan,
        plan_month=add_months(draft.month, 1),
        projection=build_projection(draft.settings, invest_capital, plan.invest),
        upcoming=upcoming_due(draft.charges, add_months(draft.month, 1), UPCOMING_MONTHS),
    )


def is_point_done(day: date) -> bool:
    return checkpoints.exists(closed_month(day))


def upcoming_charges(day: date) -> list[tuple[date, RecurringItem]]:
    return upcoming_due(charges.all(), add_months(closed_month(day), 1), UPCOMING_MONTHS)

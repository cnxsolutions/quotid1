"""Point du mois v2 : bilans avec comptes de placement, entrées du moteur et enregistrement du plan."""

from dataclasses import replace
from datetime import date
from decimal import Decimal

import pytest

from app.bot import views
from app.core import monthly_point
from app.core.invest_settings import InvestSettings
from app.core.models import Account, AccountKind, Checkpoint, Frequency, MonthReview, RecurringItem
from app.core.monthly_point import PointDraft, plan_inputs, reviews_from, save_point
from app.core.plan import AlertKind
from app.core.plans import PlanRecord, plan_lines

D = Decimal
NOV, DEC = date(2026, 11, 1), date(2026, 12, 1)


def point(month: date, total: str, invest: str | None = None, **extra: Decimal | None) -> Checkpoint:
    return Checkpoint(
        month=month,
        taken_on=month,
        total_balance=D(total),
        income=D("2800"),
        fixed_incomes=D("2800"),
        charges=D("1230"),
        savings_target=D("0"),
        invest_balance=None if invest is None else D(invest),
        **extra,
    )


# ── Bilan avec comptes de placement ──────────────────────────────────────────


def test_saved_excludes_market_performance_and_counts_deposits():
    # Avant : 1 000 de liquidités + 5 000 investis. Après : 700 de liquidités (500 viré sur le PEA, 300 dépensés
    # en plus) + 5 700 investis (500 versés + 200 de plus-value).
    previous = point(NOV, "6000", "5000")
    current = point(DEC, "6400", "5700", invest_deposits=D("500"))
    review = MonthReview(previous, current)
    assert review.saved == D("200")  # (700 − 1 000) + 500
    assert review.market_gain == D("200")
    assert review.spent == D("2800") - D("200")


def test_review_without_investments_is_unchanged():
    review = MonthReview(point(NOV, "1000"), point(DEC, "1300"))
    assert review.saved == D("300")
    assert review.market_gain == D("0")


def test_pro_spending_is_not_living_expenses():
    previous, current = point(NOV, "1000"), point(DEC, "1000", pro_spent=D("150"))
    review = MonthReview(previous, current)
    assert review.spent == D("2800")
    assert review.living == D("2800") - review.charges - D("150")


def test_reviews_from_pairs_consecutive_points_before_a_month():
    history = [point(date(2026, 12, 1), "1300"), point(NOV, "1100"), point(date(2026, 10, 1), "1000")]
    reviews = reviews_from(history, date(2027, 1, 1))
    assert [(r.previous.month, r.current.month) for r in reviews] == [
        (NOV, date(2026, 12, 1)),
        (date(2026, 10, 1), NOV),
    ]
    assert reviews_from(history, NOV) == ()  # un seul point avant novembre : pas de bilan
    assert reviews_from([point(NOV, "1")], date(2027, 1, 1)) == ()


# ── Entrées du moteur ────────────────────────────────────────────────────────


def account(account_id: int, kind: AccountKind, balance: str, deposits: str | None = None) -> Account:
    return Account(
        account_id, f"c{account_id}", kind, D(balance), None, None, None if deposits is None else D(deposits)
    )


def draft(**overrides: object) -> PointDraft:
    base = PointDraft(
        month=NOV,
        accounts=(
            account(1, AccountKind.CURRENT, "1000"),
            account(2, AccountKind.SAVINGS, "5000"),
            account(3, AccountKind.PEA, "8000", "7000"),
        ),
        previous=point(date(2026, 10, 1), "13000"),
        replacing=False,
        monthly_fixed_incomes=D("2800"),
        charges=(
            RecurringItem(1, "Loyer", D("1000"), Frequency.MONTHLY),
            RecurringItem(2, "Impôt", D("1200"), Frequency.YEARLY, due_month=11),
        ),
        savings_target=D("300"),
        settings=InvestSettings(living_estimate=D("600")),
    )
    return replace(base, **overrides)  # type: ignore[arg-type]


def test_plan_inputs_use_the_new_balances_and_net_out_provisions():
    result = plan_inputs(draft(), {2: D("5200")}, D("2800"), D("0"))
    assert result.income == D("2800")
    assert result.monthly_charges == D("1000")
    assert result.provisions == D("100")
    assert result.living == D("600") and result.living_known
    # Budget de décembre : 1 200 d'impôt dû en novembre, 1 mois déjà mis de côté = 100.
    assert result.safety_level == D("5200") - D("100")
    assert result.safety_threshold == D("6") * D("1700")
    assert result.pea_room == D("143000")


def test_plan_inputs_count_the_deposits_just_confirmed_against_the_pea_ceiling():
    assert plan_inputs(draft(), {}, D("2800"), D("3000")).pea_room == D("140000")


def test_without_a_pea_everything_goes_to_the_compte_titres():
    no_pea = draft(accounts=(account(1, AccountKind.CURRENT, "1000"), account(2, AccountKind.SAVINGS, "5000")))
    assert plan_inputs(no_pea, {}, D("2800"), D("0")).pea_room == D("0")


def test_income_over_several_months_is_averaged_for_the_plan():
    skipped = draft(previous=point(date(2026, 9, 1), "13000"))
    assert skipped.months == 2
    assert plan_inputs(skipped, {}, D("5600"), D("0")).income == D("2800")


# ── Enregistrement ───────────────────────────────────────────────────────────


class FakeCheckpoints:
    def __init__(self) -> None:
        self.recorded: dict[str, object] = {}

    def record(self, **kwargs: object) -> Checkpoint:
        self.recorded = kwargs
        return replace(
            point(DEC if kwargs["month"] == DEC else NOV, "14000", "8500"),
            invest_deposits=kwargs["invest_deposits"],  # type: ignore[arg-type]
            pro_spent=kwargs["pro_spent"],  # type: ignore[arg-type]
        )


@pytest.fixture
def fake(monkeypatch: pytest.MonkeyPatch) -> FakeCheckpoints:
    repo = FakeCheckpoints()
    monkeypatch.setattr(monthly_point, "checkpoints", repo)
    return repo


def plan_record(actual: dict[str, Decimal] | None = None) -> PlanRecord:
    lines = {"safety": D("150"), "pea": D("350"), "cto": D("150"), "pro": D("150"), "savings": D("210")}
    return PlanRecord(date(2026, 10, 1), D("2800"), lines, actual)


def test_first_point_records_a_plan_and_nothing_to_confirm(fake: FakeCheckpoints):
    outcome = save_point(draft(previous=None), date(2026, 12, 1), {1: D("900")}, D("2800"))
    assert outcome.review is None and outcome.plan is not None
    assert outcome.plan_month == DEC
    assert fake.recorded["confirmed"] is None and fake.recorded["confirmed_month"] is None
    assert fake.recorded["invest_deposits"] is None
    assert fake.recorded["savings_target"] == D("300")  # réglage historique, faute de plan précédent
    plan = fake.recorded["plan"]
    assert isinstance(plan, dict) and set(plan) >= {"charges", "provisions", "living", "safety", "pea", "cto", "pro"}


def test_confirmed_transfers_become_deposits_and_the_previous_plan_is_confirmed_once(fake: FakeCheckpoints):
    chosen = {"savings": D("210"), "pea": D("300"), "cto": D("150"), "pro": D("100")}
    save_point(draft(previous_plan=plan_record()), date(2026, 12, 1), {}, D("2800"), chosen)
    assert fake.recorded["invest_deposits"] == D("450")
    assert fake.recorded["pro_spent"] == D("100")
    assert fake.recorded["confirmed_month"] == date(2026, 10, 1)
    assert fake.recorded["confirmed"] == {"savings": "210.00", "pea": "300.00", "cto": "150.00", "pro": "100.00"}
    assert fake.recorded["savings_target"] == D("650")  # sécurité 150 + PEA 350 + CTO 150 prévus


def test_an_already_confirmed_plan_is_reused_without_confirming_again(fake: FakeCheckpoints):
    actual = {"savings": D("210"), "pea": D("350"), "cto": D("150"), "pro": D("150")}
    save_point(draft(previous_plan=plan_record(actual)), date(2026, 12, 1), {}, D("2800"), None)
    assert fake.recorded["invest_deposits"] == D("500")
    assert fake.recorded["confirmed"] is None and fake.recorded["confirmed_month"] is None


# ── Affichage ────────────────────────────────────────────────────────────────


def test_plan_card_shows_amounts_alerts_and_transfers(fake: FakeCheckpoints):
    outcome = save_point(draft(previous=None), date(2026, 12, 1), {1: D("900")}, D("2800"))
    text = views.render_point_outcome(outcome, date(2026, 12, 1))
    assert "Plan de décembre 2026" in text
    assert "Virements" in text and "PEA" in text
    assert outcome.plan is not None
    assert outcome.plan.has(AlertKind.SAFETY_LOW) == ("Seuil de sécurité pas encore atteint" in text)


def test_plan_confirmation_prompt_lists_the_planned_transfers():
    text = views.render_plan_confirmation(plan_record())
    assert "350,00 €" in text and "novembre 2026" in text


def test_plan_lines_are_stored_as_text():
    outcome_plan = monthly_point.build_plan(plan_inputs(draft(), {}, D("2800"), D("0")))
    lines = plan_lines(outcome_plan)
    assert all(isinstance(value, str) for value in lines.values())
    assert D(lines["savings"]) == outcome_plan.savings


def test_outcome_carries_a_projection_from_the_invested_balances(fake: FakeCheckpoints):
    outcome = save_point(draft(), date(2026, 12, 1), {3: D("9000")}, D("2800"), {"pea": D("0")})
    assert outcome.projection is not None
    assert outcome.projection.capital == D("9000")  # le PEA, nouveau solde
    assert outcome.plan is not None and outcome.projection.monthly == outcome.plan.invest


def test_the_plan_uses_the_living_expenses_just_measured_in_the_bilan(fake: FakeCheckpoints):
    # Pas de réglage de vie courante ni d'ancien bilan : seul le bilan du point en cours peut l'estimer.
    previous = point(date(2026, 10, 1), "13000", "8000")
    outcome = save_point(draft(previous=previous, settings=InvestSettings()), date(2026, 12, 1), {}, D("5000"), None)
    assert outcome.plan is not None
    # revenus 5 000 − épargné 1 000 = 4 000 dépensés, dont 2 200 de charges (loyer + impôt annuel de novembre)
    assert outcome.plan.living == D("1800.00")
    assert not outcome.plan.has(AlertKind.NO_LIVING_ESTIMATE)


def test_the_first_point_still_flags_unknown_living_expenses(fake: FakeCheckpoints):
    outcome = save_point(draft(previous=None, settings=InvestSettings()), date(2026, 12, 1), {}, D("2800"))
    assert outcome.plan is not None and outcome.plan.has(AlertKind.NO_LIVING_ESTIMATE)


class FakePlans:
    def __init__(self) -> None:
        self.updated: dict[str, object] = {}

    def update_lines(self, month: date, lines: dict[str, str]) -> bool:
        self.updated = {"month": month, "lines": lines}
        return True


class FakeLatest:
    def __init__(self, saved: Checkpoint | None) -> None:
        self.saved = saved

    def latest(self) -> Checkpoint | None:
        return self.saved


def test_recompute_uses_todays_settings_without_redoing_the_point(monkeypatch: pytest.MonkeyPatch):
    saved = replace(point(NOV, "14000", "8000"), income=D("2676"))
    fake_plans = FakePlans()
    new_settings = InvestSettings(living_estimate=D("400"), invest_min=D("500"), invest_max=D("500"))
    monkeypatch.setattr(monthly_point, "prepare_point", lambda day: draft(settings=new_settings))
    monkeypatch.setattr(monthly_point, "checkpoints", FakeLatest(saved))
    monkeypatch.setattr(monthly_point, "plans", fake_plans)
    result = monthly_point.recompute_plan(date(2026, 12, 1))
    assert result is not None
    assert result.plan.living == D("400")  # le nouveau réglage, pas l'ancien plan
    assert result.plan_month == DEC
    assert fake_plans.updated["month"] == NOV
    assert isinstance(fake_plans.updated["lines"], dict) and fake_plans.updated["lines"]["living"] == "400"
    assert result.projection.monthly == result.plan.invest


def test_recompute_does_nothing_without_a_point_for_the_month(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(monthly_point, "prepare_point", lambda day: draft())
    monkeypatch.setattr(monthly_point, "checkpoints", FakeLatest(None))
    assert monthly_point.recompute_plan(date(2026, 12, 1)) is None
    older = point(date(2026, 10, 1), "13000")
    monkeypatch.setattr(monthly_point, "checkpoints", FakeLatest(older))
    assert monthly_point.recompute_plan(date(2026, 12, 1)) is None

"""Épargne : rythme mesuré, répartition entre objectifs, matelas de sécurité."""

from datetime import date
from decimal import Decimal

from app.core.models import Checkpoint
from app.core.savings import GoalStatus, SavingsGoal, SavingsPlan, build_plan, savings_pace

D = Decimal
NOW = date(2026, 11, 1)


def point(month: date, savings: str | None) -> Checkpoint:
    return Checkpoint(
        month=month,
        taken_on=month,
        total_balance=D("0"),
        income=D("0"),
        fixed_incomes=D("0"),
        charges=D("0"),
        savings_target=D("0"),
        savings_balance=None if savings is None else D(savings),
    )


def goal(goal_id: int, amount: str, deadline: date | None = None) -> SavingsGoal:
    return SavingsGoal(id=goal_id, name=f"g{goal_id}", amount=D(amount), deadline=deadline)


def plan(*, balance: str, goals: list[SavingsGoal], history: list[Checkpoint] | None = None) -> SavingsPlan:
    return build_plan(
        savings_balance=D(balance),
        has_savings_accounts=True,
        history=history or [],
        savings_target=D("300"),
        monthly_incomes=D("2500"),
        monthly_charges=D("900"),
        goals=goals,
        current_month=NOW,
    )


def by_name(result: SavingsPlan) -> dict[str, GoalStatus]:
    return {status.goal.name: status for status in result.goals}


# ── Rythme ───────────────────────────────────────────────────────────────────


def test_pace_needs_two_measured_points():
    assert savings_pace([]) == (None, 0)
    assert savings_pace([point(date(2026, 10, 1), "1000")]) == (None, 0)
    assert savings_pace([point(date(2026, 9, 1), None), point(date(2026, 10, 1), "1000")]) == (None, 0)


def test_pace_is_the_average_monthly_change_between_oldest_and_latest():
    history = [point(date(2026, 10, 1), "1600"), point(date(2026, 7, 1), "1000"), point(date(2026, 9, 1), "1400")]
    assert savings_pace(history) == (D("200"), 3)


def test_pace_ignores_points_without_a_savings_balance():
    history = [point(date(2026, 8, 1), "1000"), point(date(2026, 9, 1), None), point(date(2026, 10, 1), "1200")]
    assert savings_pace(history) == (D("100"), 2)


def test_pace_can_be_negative():
    assert savings_pace([point(date(2026, 9, 1), "1000"), point(date(2026, 10, 1), "900")]) == (D("-100"), 1)


# ── Matelas de sécurité ──────────────────────────────────────────────────────


def test_coverage_months_is_savings_over_planned_expenses():
    result = plan(balance="5200", goals=[])
    assert result.living_budget == D("1300")
    assert result.monthly_expenses == D("2200")  # 900 de charges + 1 300 de vie courante
    assert result.coverage_months == D("5200") / D("2200")


def test_coverage_is_unknown_when_nothing_is_planned():
    result = build_plan(
        savings_balance=D("100"),
        has_savings_accounts=True,
        history=[],
        savings_target=D("0"),
        monthly_incomes=D("0"),
        monthly_charges=D("0"),
        goals=[],
        current_month=NOW,
    )
    assert result.coverage_months is None


def test_living_budget_never_counts_as_negative_expenses():
    result = build_plan(
        savings_balance=D("100"),
        has_savings_accounts=True,
        history=[],
        savings_target=D("500"),
        monthly_incomes=D("1000"),
        monthly_charges=D("800"),
        goals=[],
        current_month=NOW,
    )
    assert result.living_budget == D("-300")
    assert result.monthly_expenses == D("800")


def test_projection_extends_the_measured_pace():
    history = [point(date(2026, 9, 1), "1000"), point(date(2026, 10, 1), "1100")]
    assert plan(balance="1100", goals=[], history=history).projection(6) == D("1700")
    assert plan(balance="1100", goals=[]).projection(6) is None


# ── Objectifs ────────────────────────────────────────────────────────────────


def test_undated_goals_are_funded_before_dated_ones_then_by_deadline():
    goals = [
        goal(1, "1000", date(2027, 6, 1)),
        goal(2, "800"),
        goal(3, "1000", date(2027, 1, 1)),
    ]
    statuses = by_name(plan(balance="2000", goals=goals))
    assert statuses["g2"].funded == D("800")
    assert statuses["g3"].funded == D("1000")
    assert statuses["g1"].funded == D("200")
    assert statuses["g2"].reached and statuses["g3"].reached and not statuses["g1"].reached


def test_negative_savings_fund_nothing():
    statuses = by_name(plan(balance="-50", goals=[goal(1, "100")]))
    assert statuses["g1"].funded == D("0")
    assert statuses["g1"].gap == D("100")


def test_required_per_month_covers_the_goal_and_those_ahead_of_it():
    goals = [goal(1, "1000"), goal(2, "2000", date(2027, 5, 1))]
    statuses = by_name(plan(balance="1000", goals=goals))
    # il manque 2 000 d'ici 6 mois (nov. 2026 → mai 2027)
    assert statuses["g2"].required_per_month == D("2000") / 6
    assert statuses["g1"].required_per_month is None  # sans date, rien à rythmer


def test_goal_past_its_deadline_is_overdue_without_a_required_amount():
    statuses = by_name(plan(balance="0", goals=[goal(1, "500", date(2026, 10, 1))]))
    assert statuses["g1"].overdue
    assert statuses["g1"].required_per_month is None


def test_eta_follows_the_measured_pace_and_drives_on_track():
    history = [point(date(2026, 9, 1), "800"), point(date(2026, 10, 1), "1000")]  # +200 / mois
    goals = [goal(1, "1600", date(2027, 3, 1)), goal(2, "3000", date(2027, 3, 1))]
    statuses = by_name(plan(balance="1000", goals=goals, history=history))
    assert statuses["g1"].eta == date(2027, 2, 1)  # il manque 600 : 3 mois
    assert statuses["g1"].on_track is True
    assert statuses["g2"].eta == date(2028, 5, 1)  # (1 600 + 3 000 − 1 000) / 200 = 18 mois
    assert statuses["g2"].on_track is False


def test_on_track_is_unknown_without_pace_or_deadline():
    assert by_name(plan(balance="0", goals=[goal(1, "500", date(2027, 3, 1))]))["g1"].on_track is None
    history = [point(date(2026, 9, 1), "800"), point(date(2026, 10, 1), "1000")]
    assert by_name(plan(balance="0", goals=[goal(1, "500")], history=history))["g1"].on_track is None


def test_a_reached_goal_is_always_on_track():
    assert by_name(plan(balance="900", goals=[goal(1, "500", date(2026, 12, 1))]))["g1"].on_track is True


def test_no_eta_when_savings_are_not_growing():
    history = [point(date(2026, 9, 1), "1000"), point(date(2026, 10, 1), "900")]
    assert by_name(plan(balance="900", goals=[goal(1, "2000")], history=history))["g1"].eta is None

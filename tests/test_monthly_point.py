"""Mois couverts par un point : un point sauté double les montants attendus."""

from datetime import date
from decimal import Decimal

from app.core.models import Checkpoint, Frequency, RecurringItem
from app.core.monthly_point import PointDraft

D = Decimal


def previous(month: date) -> Checkpoint:
    return Checkpoint(month, month, D("0"), D("0"), D("0"), D("0"), D("0"))


def draft(month: date, last: date | None) -> PointDraft:
    return PointDraft(
        month=month,
        accounts=(),
        previous=None if last is None else previous(last),
        replacing=False,
        monthly_fixed_incomes=D("2500"),
        charges=(
            RecurringItem(1, "Loyer", D("800"), Frequency.MONTHLY),
            RecurringItem(2, "Assurance", D("600"), Frequency.YEARLY),
        ),
        savings_target=D("300"),
    )


def test_first_point_covers_no_month_but_counts_as_one():
    first = draft(date(2026, 11, 1), None)
    assert first.covered_months == []
    assert first.months == 1
    assert first.expected_income == D("2500")


def test_consecutive_points_cover_one_month():
    result = draft(date(2026, 11, 1), date(2026, 10, 1))
    assert result.covered_months == [date(2026, 11, 1)]
    assert result.expected_income == D("2500")


def test_skipped_points_cover_every_month_in_between():
    result = draft(date(2027, 1, 1), date(2026, 10, 1))
    assert result.covered_months == [date(2026, 11, 1), date(2026, 12, 1), date(2027, 1, 1)]
    assert result.months == 3
    assert result.expected_income == D("7500")


def test_monthly_charges_smooth_yearly_items():
    assert draft(date(2026, 11, 1), None).monthly_charges == D("850")

"""Règles du domaine : mois, charges, provisions, bilans et avancement du mois."""

from datetime import date
from decimal import Decimal

import pytest

from app.core.models import (
    ZERO,
    Account,
    AccountKind,
    Change,
    Checkpoint,
    Frequency,
    MonthReview,
    Overview,
    ProgressStatus,
    RecurringItem,
    add_months,
    budget_month,
    charges_due,
    closed_month,
    month_diff,
    monthly_by_category,
    monthly_total,
    months_between,
    provisions,
    to_cents,
    total_balance,
    upcoming_due,
)

D = Decimal


def monthly(name: str, amount: str) -> RecurringItem:
    return RecurringItem(id=1, name=name, amount=D(amount), frequency=Frequency.MONTHLY)


def yearly(name: str, amount: str, due_month: int | None = None) -> RecurringItem:
    return RecurringItem(id=2, name=name, amount=D(amount), frequency=Frequency.YEARLY, due_month=due_month)


def account(balance: str, kind: AccountKind = AccountKind.CURRENT, *, updated_on: date | None = None) -> Account:
    return Account(id=1, name="c", kind=kind, balance=D(balance), previous_balance=None, updated_on=updated_on)


def checkpoint(month: date, total: str, **overrides: Decimal | None) -> Checkpoint:
    values = {
        "taken_on": month,
        "total_balance": D(total),
        "income": D("0"),
        "fixed_incomes": D("0"),
        "charges": D("0"),
        "savings_target": D("0"),
    }
    values.update(overrides)
    return Checkpoint(month=month, **values)  # type: ignore[arg-type]


# ── Arrondi et mois ──────────────────────────────────────────────────────────


def test_to_cents_rounds_half_up():
    assert to_cents(D("1.005")) == D("1.01")
    assert to_cents(D("1.004")) == D("1.00")
    assert to_cents(D("-1.005")) == D("-1.01")


def test_add_months_crosses_year_boundaries():
    assert add_months(date(2026, 11, 1), 2) == date(2027, 1, 1)
    assert add_months(date(2026, 1, 1), -1) == date(2025, 12, 1)
    assert add_months(date(2026, 5, 1), 0) == date(2026, 5, 1)


def test_month_diff_is_signed_and_months_between_is_at_least_one():
    assert month_diff(date(2026, 10, 1), date(2027, 2, 1)) == 4
    assert month_diff(date(2026, 2, 1), date(2026, 1, 1)) == -1
    assert months_between(date(2026, 5, 1), date(2026, 5, 1)) == 1
    assert months_between(date(2026, 5, 1), date(2026, 3, 1)) == 1
    assert months_between(date(2026, 1, 1), date(2026, 4, 1)) == 3


@pytest.mark.parametrize(
    ("day", "expected"),
    [
        (date(2026, 11, 25), date(2026, 10, 1)),  # novembre a 30 jours : la paie n'est pas encore tombée
        (date(2026, 11, 26), date(2026, 11, 1)),
        (date(2026, 11, 29), date(2026, 11, 1)),
        (date(2026, 12, 1), date(2026, 11, 1)),  # le 1er, on clôture le mois qui vient de finir
        (date(2026, 12, 26), date(2026, 11, 1)),  # décembre a 31 jours : la bascule est au 27 (écart assumé)
        (date(2026, 12, 27), date(2026, 12, 1)),
        (date(2027, 1, 25), date(2026, 12, 1)),  # passage d'année
    ],
)
def test_closed_month_follows_the_payday_margin(day: date, expected: date):
    assert closed_month(day) == expected


def test_budget_month_is_the_month_after_the_closed_one():
    assert budget_month(date(2026, 11, 29)) == date(2026, 12, 1)
    assert budget_month(date(2026, 12, 27)) == date(2027, 1, 1)


# ── Charges ──────────────────────────────────────────────────────────────────


def test_yearly_amount_is_smoothed_over_twelve_months():
    assert yearly("Assurance", "600").monthly_amount == D("50")
    assert monthly("Loyer", "800").monthly_amount == D("800")


def test_is_dated_yearly_needs_a_yearly_frequency_and_a_due_month():
    assert yearly("A", "120", due_month=3).is_dated_yearly
    assert not yearly("A", "120").is_dated_yearly
    assert not monthly("A", "120").is_dated_yearly


def test_monthly_total_and_total_balance_by_kind():
    assert monthly_total([monthly("Loyer", "800"), yearly("Assurance", "600")]) == D("850")
    assert monthly_total([]) == ZERO
    accounts = [account("100"), account("400", AccountKind.SAVINGS), account("-20")]
    assert total_balance(accounts) == D("480")
    assert total_balance(accounts, AccountKind.SAVINGS) == D("400")
    assert total_balance(accounts, AccountKind.CURRENT) == D("80")


def test_charges_due_counts_a_dated_yearly_charge_in_full_in_its_month():
    items = [monthly("Loyer", "800"), yearly("Impôt", "1200", due_month=11)]
    months = [date(2026, 10, 1), date(2026, 11, 1)]
    assert charges_due(items, months) == D("800") * 2 + D("1200")
    assert charges_due(items, [date(2026, 10, 1)]) == D("800")


def test_charges_due_keeps_an_undated_yearly_charge_smoothed():
    assert charges_due([yearly("Assurance", "600")], [date(2026, 1, 1), date(2026, 2, 1)]) == D("100")


def test_provisions_are_positive_before_the_due_month_and_negative_in_it():
    items = [yearly("Impôt", "1200", due_month=11)]
    assert provisions(items, [date(2026, 10, 1)]) == D("100")
    assert provisions(items, [date(2026, 11, 1)]) == D("100") - D("1200")


def test_provisions_over_a_full_year_cancel_out_for_a_dated_charge():
    items = [yearly("Impôt", "1200", due_month=11)]
    year = [add_months(date(2026, 1, 1), i) for i in range(12)]
    assert provisions(items, year) == ZERO


def test_upcoming_due_lists_dated_yearly_charges_in_the_window():
    tax = yearly("Impôt", "1200", due_month=12)
    insurance = yearly("Assurance", "600", due_month=3)
    undated = yearly("Autre", "60")
    result = upcoming_due([tax, insurance, undated, monthly("Loyer", "800")], date(2026, 11, 1), 2)
    assert result == [(date(2026, 12, 1), tax)]
    assert upcoming_due([insurance], date(2026, 12, 1), 4) == [(date(2027, 3, 1), insurance)]


# ── Comptes et changements ───────────────────────────────────────────────────


def test_account_last_change_needs_a_previous_balance():
    current = Account(1, "c", AccountKind.CURRENT, D("120"), D("100"), None)
    assert current.last_change == D("20")
    assert account("120").last_change is None


def test_change_delta():
    assert Change("Livret", D("100"), D("80")).delta == D("-20")


# ── Bilan entre deux points ──────────────────────────────────────────────────


def test_month_review_deduces_spending_from_income_and_balance_change():
    previous = checkpoint(date(2026, 10, 1), "1000")
    current = checkpoint(
        date(2026, 11, 1),
        "1300",
        income=D("2500"),
        fixed_incomes=D("2500"),
        charges=D("900"),
        savings_target=D("300"),
    )
    review = MonthReview(previous, current)
    assert review.months == 1
    assert review.saved == D("300")
    assert review.spent == D("2200")  # 2500 reçus − 300 mis de côté
    assert review.charges == D("900")  # relevé ancien : charges mensuelles × mois
    assert review.living == D("1300")
    assert review.living_budget == D("1300")  # 2500 − 900 − 300
    assert review.savings_goal == D("300")


def test_month_review_over_several_months_scales_planned_amounts():
    previous = checkpoint(date(2026, 9, 1), "1000")
    current = checkpoint(
        date(2026, 11, 1), "1600", income=D("5000"), fixed_incomes=D("2500"), charges=D("900"), savings_target=D("300")
    )
    review = MonthReview(previous, current)
    assert review.months == 2
    assert review.charges == D("1800")
    assert review.living_budget == D("2600")
    assert review.savings_goal == D("600")


def test_month_review_prefers_charges_actually_due_and_removes_provisions_from_net_saved():
    previous = checkpoint(date(2026, 10, 1), "1000")
    current = checkpoint(
        date(2026, 11, 1), "1400", income=D("2500"), charges=D("900"), charges_due=D("2100"), provisions=D("100")
    )
    review = MonthReview(previous, current)
    assert review.charges == D("2100")
    assert review.net_saved == D("300")  # 400 mis de côté dont 100 déjà promis à une charge annuelle
    assert review.living == review.spent - D("2100")


def test_month_review_without_provisions_treats_them_as_zero():
    review = MonthReview(checkpoint(date(2026, 10, 1), "100"), checkpoint(date(2026, 11, 1), "150"))
    assert review.provisions == ZERO
    assert review.net_saved == review.saved == D("50")


# ── Avancement du mois ───────────────────────────────────────────────────────


def overview(last: Checkpoint | None, accounts: tuple[Account, ...] = (), target: str = "300") -> Overview:
    return Overview(
        accounts=accounts,
        incomes=(monthly("Salaire", "2500"),),
        charges=(monthly("Loyer", "900"),),
        savings_target=D(target),
        last_checkpoint=last,
    )


def test_overview_budget_maths():
    view = overview(None)
    assert view.monthly_incomes == D("2500")
    assert view.monthly_charges == D("900")
    assert view.living_budget == D("1300")
    assert overview(None).is_empty is False
    assert Overview((), (), (), ZERO, None).is_empty is True


def test_progress_without_any_point():
    assert overview(None).progress(date(2026, 11, 29)).status is ProgressStatus.NO_POINT


def test_progress_asks_for_the_point_once_payday_has_passed():
    last = checkpoint(date(2026, 10, 1), "1000")
    progress = overview(last).progress(date(2026, 11, 29))
    assert progress.status is ProgressStatus.POINT_DUE
    assert progress.due_month == date(2026, 11, 1)


def test_progress_is_stale_until_an_account_is_updated_after_the_last_point():
    last = checkpoint(date(2026, 10, 1), "1000", taken_on=date(2026, 11, 2))
    old = account("900", updated_on=date(2026, 11, 2))
    assert overview(last, (old,)).progress(date(2026, 11, 10)).status is ProgressStatus.STALE
    assert overview(last, ()).progress(date(2026, 11, 10)).status is ProgressStatus.STALE


def test_progress_tracks_spending_since_the_last_point():
    last = checkpoint(date(2026, 10, 1), "1000", taken_on=date(2026, 11, 2))
    fresh = account("700", updated_on=date(2026, 11, 8))
    progress = overview(last, (fresh,)).progress(date(2026, 11, 10))
    assert progress.status is ProgressStatus.TRACKED
    assert progress.spent == D("300")
    assert progress.remaining == D("1900")  # 2500 − 300 d'épargne − 300 dépensés


# ── Catégories et types de compte ────────────────────────────────────────────


def test_investment_kinds_are_pea_and_cto_only():
    assert AccountKind.PEA.is_investment and AccountKind.CTO.is_investment
    assert not AccountKind.CURRENT.is_investment and not AccountKind.SAVINGS.is_investment


def test_monthly_by_category_smooths_yearly_items_and_puts_uncategorized_last():
    items = [
        RecurringItem(1, "Loyer", D("800"), Frequency.MONTHLY, category="Personnelle"),
        RecurringItem(2, "Assurance pro", D("600"), Frequency.YEARLY, due_month=3, category="Professionnelle"),
        RecurringItem(3, "Logiciel", D("30"), Frequency.MONTHLY, category="Professionnelle"),
        RecurringItem(4, "Divers", D("10"), Frequency.MONTHLY),
    ]
    assert monthly_by_category(items) == {
        "Personnelle": D("800"),
        "Professionnelle": D("80"),
        "Sans catégorie": D("10"),
    }
    assert monthly_by_category([]) == {}

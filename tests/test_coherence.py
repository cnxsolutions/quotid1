"""Cohérence entre écrans : un seul réglage pour l'investissement visé, un même quotidien et un même seuil partout."""

from datetime import date
from decimal import Decimal

from app.bot import keyboards as kb
from app.bot import views
from app.core.invest_settings import InvestSettings
from app.core.models import Checkpoint, Frequency, MonthReview, Overview, RecurringItem
from app.core.plan import MIN_REVIEW_DAYS, estimate_living
from app.core.savings import build_plan

D = Decimal


def checkpoint(month: date, taken_on: date, total: str, **extra: Decimal | None) -> Checkpoint:
    return Checkpoint(
        month=month,
        taken_on=taken_on,
        total_balance=D(total),
        income=D("2000"),
        fixed_incomes=D("2000"),
        charges=D("1000"),
        savings_target=D("0"),
        **extra,
    )


def review(days: int, total: str = "1000") -> MonthReview:
    start = date(2026, 10, 1)
    previous = checkpoint(date(2026, 9, 1), start, "1000")
    current = checkpoint(date(2026, 10, 1), date.fromordinal(start.toordinal() + days), total)
    return MonthReview(previous, current)


# ── Un bilan trop court n'est pas un mois ────────────────────────────────────


def test_review_days_are_the_real_gap_between_the_two_points():
    assert review(13).days == 13


def test_a_short_review_is_ignored_when_estimating_the_daily_spending():
    short, full = review(13, "1900"), review(30, "1500")
    assert estimate_living([short], None) == (D("0"), False)
    amount, known = estimate_living([short, full], None)
    assert known and amount == D("500.00")  # 2 000 − 500 épargnés − 1 000 de charges, sur le seul bilan complet
    assert MIN_REVIEW_DAYS == 25


def outcome_for(days: int):
    from app.core.monthly_point import PointOutcome

    return PointOutcome(
        checkpoint=review(days).current,
        review=review(days),
        replaced=False,
        upcoming=[],
        has_undated_yearly=False,
    )


def test_the_bilan_warns_when_the_period_is_short():
    text = views.render_point_outcome(outcome_for(13), date(2026, 12, 1))
    assert "13 jours" in text and "Période courte" in text
    assert "Période courte" not in views.render_point_outcome(outcome_for(30), date(2026, 12, 1))


# ── Pro et investissement dans le budget ─────────────────────────────────────


def overview(pro: str = "0") -> Overview:
    return Overview(
        accounts=(),
        incomes=(RecurringItem(1, "Salaire", D("2800"), Frequency.MONTHLY),),
        charges=(RecurringItem(2, "Loyer", D("1000"), Frequency.MONTHLY),),
        savings_target=D("400"),
        last_checkpoint=None,
        pro_budget=D(pro),
    )


def test_pro_budget_is_part_of_the_monthly_envelope():
    assert overview("0").living_budget == D("1400")
    assert overview("150").living_budget == D("1250")


def test_overview_names_the_investment_target_and_the_pro_line():
    text = views.render_overview(overview("150"), date(2026, 12, 1))
    assert "Investir (min)" in text and "Pro / pubs" in text and "Reste à vivre" in text
    assert "Épargne visée" not in text


def test_pro_spending_lowers_the_budget_compared_with_the_measured_daily_spending():
    previous = checkpoint(date(2026, 9, 1), date(2026, 10, 1), "1000")
    without = MonthReview(previous, checkpoint(date(2026, 10, 1), date(2026, 11, 1), "1000", pro_spent=None))
    with_pro = MonthReview(previous, checkpoint(date(2026, 10, 1), date(2026, 11, 1), "1000", pro_spent=D("150")))
    assert with_pro.living_budget == without.living_budget - D("150")


# ── Sécurité : même seuil et mêmes dépenses que le plan ──────────────────────


def savings_plan(**extra: Decimal | None):
    return build_plan(
        savings_balance=D("6000"),
        has_savings_accounts=True,
        history=[],
        savings_target=D("400"),
        monthly_incomes=D("2800"),
        monthly_charges=D("1000"),
        goals=[],
        current_month=date(2026, 12, 1),
        **extra,
    )


def test_safety_screen_uses_the_measured_daily_spending_for_the_coverage():
    assert savings_plan(living_estimate=D("500")).monthly_expenses == D("1500")
    # Sans mesure, on retombe sur le budget restant (2 800 − 1 000 − 400).
    assert savings_plan().monthly_expenses == D("2400")


def test_safety_screen_shows_the_threshold_and_no_legacy_target():
    text = views.render_savings(savings_plan(living_estimate=D("500"), safety_threshold=D("9000")))
    assert "Seuil sécurité" in text and "9 000,00 €" in text
    assert "Visée" not in text and "Épargne dispo" in text and "PEA" in text


# ── Réglages et menus ────────────────────────────────────────────────────────


def test_settings_card_lists_every_setting_that_has_a_button():
    text = views.render_settings(InvestSettings(target_income=D("2000")))
    for label in ("Seuil sécurité", "Investir min", "PEA / CTO", "Quotidien", "Horizon", "Revenu visé", "Rendements"):
        assert label in text
    assert "2 000,00 €" in text and "20 ans" in text and "3 · 5 · 7 %" in text


def test_no_menu_button_points_to_the_removed_savings_target():
    buttons = {button.text for markup in (kb.MAIN, kb.SETTINGS) for row in markup.keyboard for button in row}
    assert "💶 Épargne / mois" not in buttons
    assert kb.BTN_SAVINGS == "🛟 Sécurité" and kb.BTN_SAVINGS in buttons
    assert not hasattr(kb, "BTN_MONTHLY_TARGET")


def test_safety_screen_counts_the_same_net_level_as_the_plan():
    plan = savings_plan(living_estimate=D("500"), safety_threshold=D("9000"), reserved_provisions=D("450"))
    assert plan.safety_level == D("5550")  # 6 000 − 450 réservés pour les charges annuelles
    assert plan.coverage_months == D("5550") / D("1500")
    text = views.render_savings(plan)
    assert "  provisions" in text and "Sécurité nette" in text and "5 550,00 €" in text


def test_the_lines_sent_to_the_savings_account_are_named_like_the_account_type():
    assert "Livret" in kb.BTN_KIND_SAVINGS
    from app.core.plan import MonthlyPlan

    plan = MonthlyPlan(
        income=D("2800"),
        charges=D("1000"),
        provisions=D("50"),
        living=D("600"),
        safety=D("0"),
        pea=D("360"),
        cto=D("240"),
        pro=D("150"),
        free=D("400"),
        safety_level_after=D("9000"),
        safety_threshold=D("9000"),
        alerts=(),
    )
    text = views.render_plan(plan, date(2026, 12, 1), [])
    assert "livret 50,00 €" in text and "épargne 50" not in text

"""Moteur du plan mensuel : cascade, plafonds, alertes et invariants."""

from dataclasses import replace
from datetime import date
from decimal import Decimal
from itertools import product

import pytest

from app.core.invest_settings import InvestSettings, SafetyMode
from app.core.models import Checkpoint, Frequency, MonthReview, RecurringItem
from app.core.plan import (
    PEA_CEILING,
    AlertKind,
    PlanInputs,
    accrued_provisions,
    build_plan,
    estimate_living,
    pea_room,
    safety_threshold,
)

D = Decimal


def inputs(**overrides: object) -> PlanInputs:
    """Le mois type du cadrage : 2 800 € reçus, 1 170 € de charges, 60 € de provisions, 600 € de vie courante."""
    base = PlanInputs(
        income=D("2800"),
        monthly_charges=D("1170"),
        provisions=D("60"),
        living=D("600"),
        living_known=True,
        safety_level=D("4800"),
        safety_threshold=D("5310"),
        safety_refill_cap=D("150"),
        invest_min=D("400"),
        invest_max=D("500"),
        pea_share=D("0.70"),
        pea_room=None,
        pro_budget=D("150"),
    )
    return replace(base, **overrides)  # type: ignore[arg-type]


# ── Cascade ──────────────────────────────────────────────────────────────────


def test_reference_month_from_the_scoping_document():
    plan = build_plan(inputs())
    assert (plan.safety, plan.pea, plan.cto, plan.pro, plan.free) == (D("150"), D("350"), D("150"), D("150"), D("170"))
    assert plan.invest == D("500")
    assert plan.savings == D("210")  # 60 de provisions + 150 de remontée
    assert plan.safety_level_after == D("4950")
    assert plan.has(AlertKind.SAFETY_LOW)
    assert not plan.has(AlertKind.MIN_NOT_REACHED)
    assert plan.allocated == D("2800")


def test_safety_comes_before_investment_and_is_capped():
    plan = build_plan(inputs(safety_level=D("0"), safety_threshold=D("9000")))
    assert plan.safety == D("150")  # plafonnée, pas 9 000
    alert = next(a for a in plan.alerts if a.kind is AlertKind.SAFETY_LOW)
    assert alert.amount == D("8850") and alert.months == 59


def test_no_refill_once_the_threshold_is_reached():
    plan = build_plan(inputs(safety_level=D("6000")))
    assert plan.safety == D("0")
    assert not plan.has(AlertKind.SAFETY_LOW)
    assert plan.free == D("320")  # 970 − 400 − 150 pro − 100 d'investissement supplémentaire


def test_refill_is_the_exact_gap_when_smaller_than_the_cap():
    plan = build_plan(inputs(safety_level=D("5260")))
    assert plan.safety == D("50")
    assert not plan.has(AlertKind.SAFETY_LOW)


def test_minimum_is_served_before_pro_and_pro_before_the_extra_investment():
    plan = build_plan(inputs(income=D("2230")))  # reste 400 : 150 sécurité puis 250 pour investir
    assert (plan.safety, plan.invest, plan.pro, plan.free) == (D("150"), D("250"), D("0"), D("0"))
    assert plan.has(AlertKind.MIN_NOT_REACHED) and plan.has(AlertKind.PRO_PARTIAL)
    assert next(a for a in plan.alerts if a.kind is AlertKind.MIN_NOT_REACHED).amount == D("150")

    plan = build_plan(inputs(income=D("2530")))  # reste 700 : 150 + 400 + 150 pro, 0 pour le supplément
    assert (plan.safety, plan.invest, plan.pro, plan.free) == (D("150"), D("400"), D("0") + D("150"), D("0"))
    assert not plan.has(AlertKind.MIN_NOT_REACHED) and not plan.has(AlertKind.PRO_PARTIAL)


def test_extra_investment_never_exceeds_the_maximum():
    plan = build_plan(inputs(income=D("9000")))
    assert plan.invest == D("500")
    assert plan.free == D("9000") - D("1170") - D("60") - D("600") - D("150") - D("500") - D("150")


def test_shortfall_allocates_nothing_and_reports_the_missing_amount():
    plan = build_plan(inputs(income=D("1500")))
    assert (plan.safety, plan.pea, plan.cto, plan.pro, plan.free) == (D("0"),) * 5
    alert = next(a for a in plan.alerts if a.kind is AlertKind.SHORTFALL)
    assert alert.amount == D("330")  # 1 830 − 1 500
    assert plan.has(AlertKind.MIN_NOT_REACHED)


def test_exact_coverage_is_not_a_shortfall():
    plan = build_plan(inputs(income=D("1830")))
    assert not plan.has(AlertKind.SHORTFALL)
    assert plan.invest == D("0") and plan.has(AlertKind.MIN_NOT_REACHED)


def test_unknown_living_expenses_are_flagged():
    assert build_plan(inputs(living=D("0"), living_known=False)).has(AlertKind.NO_LIVING_ESTIMATE)
    assert not build_plan(inputs()).has(AlertKind.NO_LIVING_ESTIMATE)


# ── PEA / compte-titres ──────────────────────────────────────────────────────


def test_split_follows_the_share_and_rounds_to_the_cent():
    plan = build_plan(inputs(invest_min=D("333.33"), invest_max=D("333.33"), pea_share=D("0.70")))
    assert plan.pea == D("233.33")
    assert plan.cto == D("100.00")
    assert plan.pea + plan.cto == D("333.33")


def test_pea_ceiling_sends_the_excess_to_the_cto():
    plan = build_plan(inputs(pea_room=D("100")))
    assert (plan.pea, plan.cto) == (D("100"), D("400"))
    assert plan.has(AlertKind.PEA_FULL)


def test_full_pea_or_no_pea_sends_everything_to_the_cto():
    assert build_plan(inputs(pea_room=D("0"))).cto == D("500")
    assert build_plan(inputs(pea_room=D("0"))).pea == D("0")


def test_room_that_is_not_binding_raises_no_alert():
    plan = build_plan(inputs(pea_room=D("10000")))
    assert plan.pea == D("350") and not plan.has(AlertKind.PEA_FULL)


@pytest.mark.parametrize("share", [D("0"), D("1")])
def test_extreme_shares(share: Decimal):
    plan = build_plan(inputs(pea_share=share))
    assert plan.pea + plan.cto == D("500")
    assert (plan.pea, plan.cto) == ((D("0"), D("500")) if share == 0 else (D("500"), D("0")))


# ── Invariants sur une grille de situations ──────────────────────────────────


def test_invariants_hold_across_many_situations():
    for income, level, cap, pro, share in product(
        [D("0"), D("1000"), D("1830"), D("2000"), D("2500"), D("3200"), D("6000")],
        [D("0"), D("2000"), D("5310"), D("20000")],
        [D("0"), D("150"), D("10000")],
        [D("0"), D("150"), D("5000")],
        [D("0"), D("0.7"), D("1")],
    ):
        plan = build_plan(
            inputs(income=income, safety_level=level, safety_refill_cap=cap, pro_budget=pro, pea_share=share)
        )
        lines = [plan.safety, plan.pea, plan.cto, plan.pro, plan.free]
        assert all(line >= 0 for line in lines), (income, level, cap, pro, share)
        assert plan.invest <= D("500")
        if not plan.has(AlertKind.SHORTFALL):
            assert plan.allocated == income  # on répartit exactement le salaire reçu
            assert plan.safety <= cap
        else:
            assert plan.invest == 0


# ── Briques ──────────────────────────────────────────────────────────────────


def test_safety_threshold_in_months_or_fixed():
    assert safety_threshold(InvestSettings(safety_months=D("6")), D("1830")) == D("10980")
    fixed = InvestSettings(safety_mode=SafetyMode.FIXED, safety_fixed=D("8000"))
    assert safety_threshold(fixed, D("99999")) == D("8000")


def yearly(amount: str, due: int | None) -> RecurringItem:
    return RecurringItem(1, "x", D(amount), Frequency.YEARLY, due_month=due)


def test_accrued_provisions_count_the_months_since_the_last_due_date():
    tax = yearly("1200", due=11)  # 100 €/mois
    assert accrued_provisions([tax], 12) == D("100")  # le mois suivant l'échéance
    assert accrued_provisions([tax], 3) == D("400")
    assert accrued_provisions([tax], 11) == D("1200")  # le mois de l'échéance : tout est provisionné
    assert accrued_provisions([tax], 1) == D("200")


def test_accrued_provisions_ignore_undated_and_monthly_items():
    items = [yearly("600", due=None), RecurringItem(2, "Loyer", D("800"), Frequency.MONTHLY)]
    assert accrued_provisions(items, 5) == D("0")


def review(living_spent: str, months: int = 1) -> MonthReview:
    start = date(2026, 1, 1)
    end = date(2026, 1 + months, 1)
    previous = Checkpoint(start, start, D("1000"), D("0"), D("0"), D("0"), D("0"))
    # revenus 2000, charges 0 : vie courante = dépensé = 2000 − (solde − 1000)
    current = Checkpoint(
        end, end, D("1000") + D("2000") * months - D(living_spent), D("2000") * months, D("0"), D("0"), D("0")
    )
    return MonthReview(previous, current)


def test_estimate_living_prefers_the_configured_amount():
    assert estimate_living([review("700")], D("650")) == (D("650"), True)


def test_estimate_living_averages_recent_reviews_per_month():
    reviews = [review("700"), review("1600", months=2), review("600")]  # 700, 800/mois, 600
    assert estimate_living(reviews, None) == (D("700.00"), True)


def test_estimate_living_only_uses_the_three_latest_reviews():
    reviews = [review("600"), review("600"), review("600"), review("9000")]
    assert estimate_living(reviews, None) == (D("600.00"), True)


def test_estimate_living_without_history_is_unknown():
    assert estimate_living([], None) == (D("0"), False)


def test_pea_room_subtracts_known_deposits():
    assert pea_room([D("20000"), None], has_pea=True) == PEA_CEILING - D("20000")
    assert pea_room([D("200000")], has_pea=True) == D("0")
    assert pea_room([], has_pea=False) == D("0")

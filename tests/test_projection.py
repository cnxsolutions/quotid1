"""Projection à long terme : intérêts composés, scénarios, objectif."""

from decimal import Decimal

import pytest

from app.bot import views
from app.bot.chart import render_chart
from app.bot.money import format_approx
from app.bot.settings_input import parse_horizon, parse_returns
from app.core.invest_settings import InvestSettings
from app.core.projection import (
    build_projection,
    capital_for_income,
    income_from_capital,
    project,
    required_monthly,
)

D = Decimal


def test_monthly_savings_compound_over_twenty_years():
    assert abs(project(D("0"), D("500"), D("0.05"), 20) - D("205517")) < D("2")
    assert abs(project(D("0"), D("500"), D("0.03"), 20) - D("164151")) < D("2")
    assert abs(project(D("0"), D("500"), D("0.07"), 20) - D("260463")) < D("2")


def test_zero_rate_is_plain_addition():
    assert project(D("1000"), D("100"), D("0"), 5) == D("7000")


def test_starting_capital_grows_on_its_own():
    assert project(D("10000"), D("0"), D("0.05"), 10) == pytest.approx(
        D("10000") * (1 + D("0.05") / 12) ** 120, abs=D("0.01")
    )
    assert project(D("0"), D("0"), D("0.05"), 10) == D("0")


def test_required_monthly_is_the_inverse_of_project():
    target = D("300000")
    for capital, rate, years in [(D("0"), D("0.05"), 20), (D("20000"), D("0.03"), 15), (D("5000"), D("0"), 10)]:
        monthly = required_monthly(target, capital, rate, years)
        assert abs(project(capital, monthly, rate, years) - target) < D("5")


def test_required_monthly_is_zero_when_the_capital_alone_is_enough():
    assert required_monthly(D("10000"), D("50000"), D("0.05"), 10) == D("0")
    assert required_monthly(D("10000"), D("50000"), D("0"), 10) == D("0")


def test_four_percent_rule_round_trip():
    assert capital_for_income(D("2000")) == D("600000")
    assert income_from_capital(D("600000")) == D("2000")


def settings(**overrides: object) -> InvestSettings:
    return InvestSettings(**overrides)  # type: ignore[arg-type]


def test_scenarios_are_ordered_and_cover_every_year():
    projection = build_projection(settings(), D("1000"), D("450"))
    low, mid, high = projection.scenarios
    assert low.final < mid.final < high.final
    assert len(mid.yearly) == 21 and mid.yearly[0] == D("1000") and mid.yearly[-1] == mid.final
    assert projection.invested == D("1000") + D("450") * 240
    assert projection.target_capital is None and projection.required_monthly is None and projection.shortfall is None


def test_target_income_gives_the_required_capital_and_monthly_payment():
    projection = build_projection(settings(target_income=D("2000")), D("0"), D("500"))
    assert projection.target_capital == D("600000")
    assert projection.required_monthly is not None and projection.required_monthly > D("500")
    assert projection.shortfall is not None and projection.shortfall > 0


def test_shortfall_is_zero_once_the_target_is_reached():
    projection = build_projection(settings(target_income=D("500")), D("0"), D("800"))
    assert projection.shortfall == D("0")


# ── Affichage ────────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("value", "expected"),
    [(D("205517.35"), "205 500 €"), (D("9876"), "9 880 €"), (D("260463"), "260 500 €"), (D("0"), "0 €")],
)
def test_format_approx_rounds_for_readability(value: Decimal, expected: str):
    assert format_approx(value) == expected


def test_projection_text_always_states_it_is_a_simulation():
    text = views.render_projection(build_projection(settings(target_income=D("2000")), D("5000"), D("500")))
    assert "Prudent" in text and "Attendu" in text and "Optimiste" in text
    assert "pas une promesse" in text
    assert "Il manque" in text


def test_projection_without_investments_points_to_the_accounts_section():
    text = views.render_projection(build_projection(settings(), D("0"), D("0")))
    assert "Aucun placement" in text


def test_chart_is_a_png():
    image = render_chart(build_projection(settings(), D("1000"), D("450")))
    assert image.startswith(b"\x89PNG") and len(image) > 5000


# ── Saisie des réglages ──────────────────────────────────────────────────────


def test_parse_horizon():
    assert parse_horizon("20") == 20
    assert parse_horizon("20 ans") == 20
    assert parse_horizon("0") is None and parse_horizon("61") is None and parse_horizon("2,5") is None
    assert parse_horizon("bientôt") is None


def test_parse_returns_needs_three_increasing_percentages():
    assert parse_returns("3 5 7") == (D("0.03"), D("0.05"), D("0.07"))
    assert parse_returns("2,5 / 5 / 8") == (D("0.025"), D("0.05"), D("0.08"))
    assert parse_returns("5 3 7") is None and parse_returns("3 5") is None and parse_returns("3 5 25") is None

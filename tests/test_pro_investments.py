"""Investissements pro : total, affichage et lien avec le plan."""

from decimal import Decimal

from app.bot import keyboards as kb
from app.bot import sections, views
from app.core.monthly_point import PointDraft, plan_inputs
from app.core.pro_investments import ProInvestment, monthly_total

D = Decimal


def test_total_adds_every_line():
    assert monthly_total([ProInvestment(1, "Google Ads", D("150")), ProInvestment(2, "Outils", D("39.90"))]) == D(
        "189.90"
    )
    assert monthly_total([]) == D("0")


def test_pro_section_is_reachable_from_the_main_menu():
    assert kb.BTN_PRO in {button.text for row in kb.MAIN.keyboard for button in row}
    assert sections.PRO.title.startswith("🚀")


def test_render_pro_lists_lines_and_total_or_explains_when_empty():
    text = views.render_pro("🚀 Pro", [ProInvestment(1, "Google Ads", D("150"))], "vide")
    assert "Google Ads" in text and "150,00 €" in text and "Total / mois" in text
    assert views.render_pro("🚀 Pro", [], "vide").endswith("vide")


def test_the_pro_budget_feeds_the_plan():
    from datetime import date

    draft = PointDraft(
        month=date(2026, 11, 1),
        accounts=(),
        previous=None,
        replacing=False,
        monthly_fixed_incomes=D("0"),
        charges=(),
        savings_target=D("0"),
        pro_budget=D("189.90"),
    )
    assert plan_inputs(draft, {}, D("2800"), D("0")).pro_budget == D("189.90")

"""Lecture des réponses de l'écran Réglages."""

from decimal import Decimal

import pytest

from app.bot.settings import Setting, _apply
from app.bot.settings_input import parse_optional_amount, parse_range, parse_safety, parse_share
from app.core.invest_settings import InvestSettings, SafetyMode

D = Decimal


def test_safety_is_months_without_euro_sign_and_fixed_with_it():
    assert parse_safety("6") == (SafetyMode.MONTHS, D("6"))
    assert parse_safety("4,5") == (SafetyMode.MONTHS, D("4.50"))
    assert parse_safety("8000 €") == (SafetyMode.FIXED, D("8000"))
    assert parse_safety("8 000€") == (SafetyMode.FIXED, D("8000"))


@pytest.mark.parametrize("text", ["", "abc", "0", "-3", "40", "0 €"])
def test_safety_rejects_invalid_answers(text: str):
    assert parse_safety(text) is None


@pytest.mark.parametrize("text", ["400 500", "400-500", "de 400 à 500", "400,50 / 500"])
def test_range_reads_two_numbers_in_order(text: str):
    result = parse_range(text)
    assert result is not None and result[0] <= result[1]


def test_range_values():
    assert parse_range("400 500") == (D("400"), D("500"))
    assert parse_range("450") is None
    assert parse_range("500 400") is None
    assert parse_range("1 2 3") is None
    assert parse_range("500 500") == (D("500"), D("500"))


def test_share_accepts_percent_signs_and_bounds():
    assert parse_share("70") == D("0.7")
    assert parse_share("70 %") == D("0.7")
    assert parse_share("0") == D("0")
    assert parse_share("100") == D("1")
    assert parse_share("101") is None
    assert parse_share("-1") is None
    assert parse_share("beaucoup") is None


def test_optional_amount_accepts_empty_words_only_when_given():
    auto = frozenset({"auto"})
    assert parse_optional_amount("auto", auto) == (True, None)
    assert parse_optional_amount("AUTO", auto) == (True, None)
    assert parse_optional_amount("600", auto) == (True, D("600"))
    assert parse_optional_amount("-5", auto) == (False, None)
    assert parse_optional_amount("auto", frozenset()) == (False, None)


def test_apply_updates_only_the_targeted_setting():
    base = InvestSettings()
    assert _apply(Setting.RANGE, "300 450", base) == InvestSettings(invest_min=D("300"), invest_max=D("450"))
    assert _apply(Setting.SHARE, "60", base) == InvestSettings(pea_share=D("0.6"))
    assert _apply(Setting.CAP, "0", base) == InvestSettings(safety_refill_cap=D("0"))
    assert _apply(Setting.LIVING, "auto", InvestSettings(living_estimate=D("700"))) == InvestSettings()
    assert _apply(Setting.SAFETY, "9000 €", base) == InvestSettings(
        safety_mode=SafetyMode.FIXED, safety_fixed=D("9000")
    )
    assert _apply(Setting.SAFETY, "n'importe quoi", base) is None

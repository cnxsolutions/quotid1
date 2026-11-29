"""Lecture des réponses de l'utilisateur dans l'écran Réglages (fonctions pures, testées)."""

import re
from decimal import Decimal

from app.bot.money import parse_amount
from app.core.invest_settings import SafetyMode

_NUMBER = re.compile(r"\d+(?:[.,]\d+)?")
_MAX_SAFETY_MONTHS = Decimal("36")
_ONE_HUNDRED = Decimal("100")


def parse_safety(text: str) -> tuple[SafetyMode, Decimal] | None:
    """« 6 » → 6 mois de dépenses ; « 8000 € » → montant fixe."""
    amount = parse_amount(text)
    if amount is None or amount <= 0:
        return None
    if "€" in text:
        return SafetyMode.FIXED, amount
    if amount > _MAX_SAFETY_MONTHS:
        return None
    return SafetyMode.MONTHS, amount


def parse_range(text: str) -> tuple[Decimal, Decimal] | None:
    """« 400 500 », « 400-500 », « de 400 à 500 » → (400, 500). Le minimum ne dépasse pas le maximum."""
    numbers = [Decimal(found.replace(",", ".")) for found in _NUMBER.findall(text)]
    if len(numbers) != 2 or numbers[0] > numbers[1]:
        return None
    return numbers[0], numbers[1]


def parse_share(text: str) -> Decimal | None:
    """« 70 » ou « 70 % » → 0,70."""
    amount = parse_amount(text.replace("%", ""))
    if amount is None or not Decimal(0) <= amount <= _ONE_HUNDRED:
        return None
    return amount / _ONE_HUNDRED


def parse_optional_amount(text: str, empty_words: frozenset[str]) -> tuple[bool, Decimal | None]:
    """(valide, valeur). Un mot de `empty_words` (ex. « auto ») remet le réglage à vide."""
    if text.strip().lower() in empty_words:
        return True, None
    amount = parse_amount(text)
    if amount is None or amount < 0:
        return False, None
    return True, amount

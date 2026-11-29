"""Garde-fous d'assemblage : chaque étape d'un parcours doit avoir son gestionnaire."""

from app.bot.common import State
from app.bot.conversation import build_conversation_handler
from app.bot.keyboards import RESERVED_LABELS
from app.core.models import AccountKind, Frequency
from app.core.rows import as_embedded_name


def test_every_state_has_a_handler():
    handler = build_conversation_handler()
    assert {int(state) for state in State} <= {key for key in handler.states if isinstance(key, int)}


def test_reserved_labels_cover_all_account_kind_buttons():
    from app.bot.keyboards import KIND_BY_LABEL

    assert set(KIND_BY_LABEL.values()) == set(AccountKind)
    assert set(KIND_BY_LABEL) <= RESERVED_LABELS
    assert {frequency.value for frequency in Frequency} <= RESERVED_LABELS


def test_embedded_category_name_is_read_or_none():
    assert as_embedded_name({"name": "Professionnelle"}) == "Professionnelle"
    assert as_embedded_name(None) is None

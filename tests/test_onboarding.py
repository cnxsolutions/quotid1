"""Premiers pas et écran d'accueil."""

from datetime import date
from decimal import Decimal

from app.bot import views
from app.core.models import Frequency, Overview, RecurringItem
from app.core.onboarding import build_steps, next_step

D = Decimal


def steps(**overrides: object):
    values = {"accounts": 0, "incomes": 0, "charges": 0, "settings_customized": False, "has_point": False}
    values.update(overrides)
    return build_steps(**values)  # type: ignore[arg-type]


def test_a_new_user_starts_with_the_accounts():
    result = steps()
    assert not any(step.done for step in result)
    pending = next_step(result)
    assert pending is not None and "Comptes" in pending.where


def test_next_step_skips_what_is_done_in_order():
    pending = next_step(steps(accounts=2, incomes=1))
    assert pending is not None and "Charges" in pending.where


def test_nothing_is_pending_once_everything_is_set_up():
    done = steps(accounts=3, incomes=1, charges=8, settings_customized=True, has_point=True)
    assert next_step(done) is None
    assert "Menu principal" in views.render_home(done)
    assert "Premiers pas" not in views.render_home(done)


def test_home_lists_the_checklist_and_the_next_action():
    text = views.render_home(steps(accounts=1))
    assert text.count("✅") == 1 and text.count("⬜") == 4
    assert "Prochaine étape" in text and "Revenus fixes" in text


def test_overview_shows_the_last_plan():
    overview = Overview(
        accounts=(),
        incomes=(RecurringItem(1, "Salaire", D("2800"), Frequency.MONTHLY),),
        charges=(),
        savings_target=D("0"),
        last_checkpoint=None,
        last_plan={"pea": D("350"), "cto": D("150"), "savings": D("210"), "pro": D("150")},
    )
    text = views.render_overview(overview, date(2026, 12, 1))
    assert "DERNIER PLAN" in text and "500,00 €" in text and "210,00 €" in text
    assert "DERNIER PLAN" not in views.render_overview(
        Overview((), overview.incomes, (), D("0"), None), date(2026, 12, 1)
    )

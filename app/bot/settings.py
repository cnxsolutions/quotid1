"""Écran Réglages : seuil de sécurité, fourchette investie, part du PEA, plafond de remontée, vie courante.

Chaque réglage se change seul ; « Tout paramétrer » les enchaîne (assistant de première configuration).
"""

import asyncio
from dataclasses import dataclass, field, replace
from enum import Enum, auto

from telegram import Update
from telegram.ext import ContextTypes

from app.bot import keyboards as kb
from app.bot import settings_input as parse
from app.bot import views
from app.bot.common import State, get_flow, reply, set_flow, show_main_menu, text_of
from app.bot.money import format_eur
from app.core.invest_settings import InvestSettings, SafetyMode, invest_settings


class Setting(Enum):
    SAFETY = auto()
    RANGE = auto()
    SHARE = auto()
    CAP = auto()
    LIVING = auto()
    HORIZON = auto()
    TARGET = auto()
    RETURNS = auto()


_BY_BUTTON = {
    kb.BTN_SET_SAFETY: Setting.SAFETY,
    kb.BTN_SET_RANGE: Setting.RANGE,
    kb.BTN_SET_SHARE: Setting.SHARE,
    kb.BTN_SET_CAP: Setting.CAP,
    kb.BTN_SET_LIVING: Setting.LIVING,
    kb.BTN_SET_HORIZON: Setting.HORIZON,
    kb.BTN_SET_TARGET: Setting.TARGET,
    kb.BTN_SET_RETURNS: Setting.RETURNS,
}
_ORDER = list(Setting)
_AUTO_WORDS = frozenset({"auto", "automatique"})
_NONE_WORDS = frozenset({"aucun", "aucune", "non", "0"})


@dataclass
class SettingsFlow:
    current: InvestSettings
    queue: list[Setting] = field(default_factory=list)
    asking: Setting | None = None


def _prompt(setting: Setting, current: InvestSettings) -> str:
    match setting:
        case Setting.SAFETY:
            return (
                f"🛟 <b>Seuil de sécurité</b> (actuel : {views.safety_text(current)})\n"
                "L'épargne à garder avant d'investir davantage.\n"
                "• Un nombre de <b>mois de dépenses</b> : <code>6</code>\n"
                "• ou un <b>montant fixe</b> : <code>8000 €</code>\n"
                "<i>3 mois si ton revenu est stable, 6 s'il est variable (pro).</i>"
            )
        case Setting.RANGE:
            return (
                f"💶 <b>Fourchette investie</b> (actuelle : {format_eur(current.invest_min)} à "
                f"{format_eur(current.invest_max)} / mois)\n"
                "Le minimum est visé en priorité, le maximum si le mois le permet.\n"
                "Écris les deux montants : <code>400 500</code>"
            )
        case Setting.SHARE:
            pea = int((current.pea_share * 100).to_integral_value())
            return (
                f"🔀 <b>Part du PEA</b> (actuelle : {pea} %)\n"
                "Le reste va au compte-titres ; tout va au compte-titres quand le PEA atteint son plafond.\n"
                "Écris un pourcentage : <code>70</code>"
            )
        case Setting.CAP:
            return (
                f"⬆️ <b>Plafond de remontée</b> (actuel : {format_eur(current.safety_refill_cap)} / mois)\n"
                "Le maximum mis chaque mois pour remonter vers le seuil de sécurité : "
                "il empêche l'investissement de sauter.\nÉcris un montant : <code>150</code>"
            )
        case Setting.HORIZON:
            return (
                f"⏳ <b>Horizon</b> (actuel : {current.horizon_years} ans)\n"
                "Dans combien d'années veux-tu être « bien installé » ?\nÉcris un nombre d'années : <code>20</code>"
            )
        case Setting.TARGET:
            target = format_eur(current.target_income) if current.target_income is not None else "aucun"
            return (
                f"🎯 <b>Revenu mensuel visé</b> (actuel : {target})\n"
                "Combien veux-tu pouvoir te verser par mois grâce à tes placements ? Je calcule le capital "
                "nécessaire (règle des 4 % par an) et le versement mensuel pour y arriver.\n"
                "Écris un montant (<code>2000</code>) ou <code>aucun</code>."
            )
        case Setting.RETURNS:
            low, mid, high = (
                int(rate * 10000) / 100 for rate in (current.return_low, current.return_mid, current.return_high)
            )
            return (
                f"📉 <b>Rendements annuels supposés</b> (actuels : {low} · {mid} · {high} %)\n"
                "Trois scénarios, du prudent à l'optimiste, avant impôts et inflation. Ce sont des hypothèses, "
                "pas des promesses.\nÉcris trois pourcentages : <code>3 5 7</code>"
            )
        case Setting.LIVING:
            living = format_eur(current.living_estimate) if current.living_estimate is not None else "auto"
            return (
                f"🏠 <b>Reste à vivre</b> (actuel : {living})\n"
                "Ce que tu veux avoir chaque mois pour vivre, hors charges fixes : courses, sorties, transport…\n"
                "<code>auto</code> = moyenne de tes derniers bilans (à défaut de bilan, indique un montant).\n"
                "Écris un montant ou <code>auto</code>."
            )


def _apply(setting: Setting, raw: str, current: InvestSettings) -> InvestSettings | None:
    match setting:
        case Setting.SAFETY:
            parsed = parse.parse_safety(raw)
            if parsed is None:
                return None
            mode, value = parsed
            if mode is SafetyMode.FIXED:
                return replace(current, safety_mode=mode, safety_fixed=value)
            return replace(current, safety_mode=mode, safety_months=value)
        case Setting.RANGE:
            bounds = parse.parse_range(raw)
            return None if bounds is None else replace(current, invest_min=bounds[0], invest_max=bounds[1])
        case Setting.SHARE:
            share = parse.parse_share(raw)
            return None if share is None else replace(current, pea_share=share)
        case Setting.CAP:
            valid, amount = parse.parse_optional_amount(raw, frozenset())
            return replace(current, safety_refill_cap=amount) if valid and amount is not None else None
        case Setting.LIVING:
            valid, amount = parse.parse_optional_amount(raw, _AUTO_WORDS)
            return replace(current, living_estimate=amount) if valid else None
        case Setting.HORIZON:
            years = parse.parse_horizon(raw)
            return None if years is None else replace(current, horizon_years=years)
        case Setting.TARGET:
            valid, amount = parse.parse_optional_amount(raw, _NONE_WORDS)
            return replace(current, target_income=amount) if valid else None
        case Setting.RETURNS:
            rates = parse.parse_returns(raw)
            if rates is None:
                return None
            return replace(current, return_low=rates[0], return_mid=rates[1], return_high=rates[2])


_ERRORS = {
    Setting.SAFETY: "❌ Écris un nombre de mois (ex. 6) ou un montant avec € (ex. 8000 €).",
    Setting.RANGE: "❌ Écris deux montants, le plus petit d'abord (ex. 400 500).",
    Setting.SHARE: "❌ Écris un pourcentage entre 0 et 100 (ex. 70).",
    Setting.CAP: "❌ Écris un montant positif ou 0 (ex. 150).",
    Setting.LIVING: "❌ Écris un montant positif ou « auto ».",
    Setting.HORIZON: "❌ Écris un nombre d'années entre 1 et 60 (ex. 20).",
    Setting.TARGET: "❌ Écris un montant positif ou « aucun ».",
    Setting.RETURNS: "❌ Écris trois pourcentages croissants, jusqu'à 20 (ex. 3 5 7).",
}


async def _show(update: Update, context: ContextTypes.DEFAULT_TYPE, notice: str | None = None) -> int:
    current = await asyncio.to_thread(invest_settings.load)
    set_flow(context, SettingsFlow(current))
    text = views.render_settings(current)
    await reply(update, f"{notice}\n\n{text}" if notice else text, kb.SETTINGS)
    return State.SETTINGS_MENU


async def open_settings(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    return await _show(update, context)


async def _ask_next(update: Update, flow: SettingsFlow) -> int:
    flow.asking = flow.queue.pop(0)
    await reply(update, _prompt(flow.asking, flow.current), kb.BACK)
    return State.SETTINGS_VALUE


async def on_menu(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    flow = get_flow(context, SettingsFlow)
    choice = text_of(update)
    if choice == kb.BTN_BACK:
        return await show_main_menu(update, context)
    if choice == kb.BTN_WIZARD:
        flow.queue = list(_ORDER)
        return await _ask_next(update, flow)
    setting = _BY_BUTTON.get(choice)
    if setting is None:
        await reply(update, "Choisis un réglage avec les boutons 👇", kb.SETTINGS)
        return State.SETTINGS_MENU
    flow.queue = [setting]
    return await _ask_next(update, flow)


async def on_value(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    flow = get_flow(context, SettingsFlow)
    raw = text_of(update)
    if raw == kb.BTN_BACK:
        return await _show(update, context)
    if flow.asking is None:
        raise RuntimeError("Valeur reçue sans réglage en cours")
    updated = _apply(flow.asking, raw, flow.current)
    if updated is None:
        await reply(update, _ERRORS[flow.asking], kb.BACK)
        return State.SETTINGS_VALUE
    await asyncio.to_thread(invest_settings.save, updated)
    flow.current = updated
    if flow.queue:
        return await _ask_next(update, flow)
    return await _show(update, context, f"✅ Réglage enregistré. Pour mettre à jour ton plan : « {kb.BTN_RECOMPUTE} ».")

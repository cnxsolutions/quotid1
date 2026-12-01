"""Point du mois, vue globale et rappel mensuel."""

import asyncio
from dataclasses import dataclass, field
from decimal import Decimal

from telegram import Update
from telegram.constants import ParseMode
from telegram.ext import ContextTypes, ConversationHandler

from app.bot import keyboards as kb
from app.bot import views
from app.bot.chart import render_chart
from app.bot.common import State, get_flow, reply, set_flow, show_main_menu, text_of
from app.bot.money import format_eur, parse_amount
from app.core.clock import today
from app.core.models import ZERO, Account, closed_month
from app.core.monthly_point import (
    PointDraft,
    is_point_done,
    prepare_point,
    recompute_plan,
    save_point,
    upcoming_charges,
)
from app.core.overview import load_overview, load_projection
from app.core.plan import CONFIRMABLE


@dataclass
class PointFlow:
    draft: PointDraft
    balances: dict[int, Decimal] = field(default_factory=dict)
    confirmed: dict[str, Decimal] = field(default_factory=dict)  # virements du plan précédent
    adjusting: list[str] = field(default_factory=list)  # lignes restant à saisir
    asking_line: str | None = None

    @property
    def current_account(self) -> Account | None:
        index = len(self.balances)
        return self.draft.accounts[index] if index < len(self.draft.accounts) else None

    @property
    def income_button(self) -> str | None:
        if self.draft.monthly_fixed_incomes <= 0:
            return None
        return f"✅ {format_eur(self.draft.expected_income)}"


# ── Vue globale ──────────────────────────────────────────────────────────────


async def show_overview(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    set_flow(context, None)
    overview = await asyncio.to_thread(load_overview)
    await reply(update, views.render_overview(overview, today()), kb.MAIN)
    return ConversationHandler.END


async def show_projection(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    set_flow(context, None)
    projection = await asyncio.to_thread(load_projection)
    await reply(update, views.render_projection(projection), kb.MAIN)
    message = update.effective_message
    if message is not None and (projection.capital > 0 or projection.monthly > 0):
        image = await asyncio.to_thread(render_chart, projection)
        await message.reply_photo(
            photo=image, caption=f"Projection à {projection.years} ans · simulation, pas une promesse"
        )
    return ConversationHandler.END


async def show_recomputed_plan(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    set_flow(context, None)
    result = await asyncio.to_thread(recompute_plan, today())
    if result is None:
        text = f"Aucun point à recalculer : fais d'abord « {kb.BTN_POINT} »."
    else:
        text = "🔄 <b>Plan recalculé</b> avec tes réglages et tes soldes actuels.\n\n" + views.render_plan(
            result.plan, result.plan_month, result.upcoming, result.projection
        )
    await reply(update, text, kb.MAIN)
    return ConversationHandler.END


# ── Point du mois ────────────────────────────────────────────────────────────


async def start_point(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    draft = await asyncio.to_thread(prepare_point, today())
    if not draft.accounts:
        return await show_main_menu(
            update, context, f"Ajoute d'abord tes comptes ({kb.BTN_ACCOUNTS} → {kb.BTN_ADD}) pour faire le point."
        )
    flow = PointFlow(draft)
    set_flow(context, flow)
    intro = views.render_point_intro(draft)
    if draft.needs_confirmation and draft.previous_plan is not None:
        await reply(update, f"{intro}\n\n{views.render_plan_confirmation(draft.previous_plan)}", kb.POINT_CONFIRM)
        return State.POINT_CONFIRM
    return await _ask_next(update, context, flow, intro)


async def on_point_confirm(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    flow = get_flow(context, PointFlow)
    raw = text_of(update)
    plan = flow.draft.previous_plan
    if raw == kb.BTN_CANCEL_POINT:
        return await _cancel_point(update, context)
    if plan is None:
        raise RuntimeError("Confirmation reçue sans plan précédent")
    if raw == kb.BTN_CONFIRM_PLAN:
        flow.confirmed = {key: plan.planned(key) for key in CONFIRMABLE}
        return await _ask_next(update, context, flow, "✓ Virements confirmés.")
    if raw == kb.BTN_ADJUST_PLAN:
        flow.adjusting = [key for key in CONFIRMABLE if plan.planned(key) > 0]
        flow.confirmed = {key: ZERO for key in CONFIRMABLE}
        if not flow.adjusting:
            return await _ask_next(update, context, flow, "✓ Aucun virement prévu.")
        return await _ask_line(update, flow)
    await reply(update, "Réponds avec les boutons 👇", kb.POINT_CONFIRM)
    return State.POINT_CONFIRM


async def _ask_line(update: Update, flow: PointFlow) -> int:
    plan = flow.draft.previous_plan
    if plan is None:
        raise RuntimeError("Ligne demandée sans plan précédent")
    flow.asking_line = flow.adjusting.pop(0)
    planned = plan.planned(flow.asking_line)
    await reply(update, views.render_line_prompt(flow.asking_line, planned), kb.point_line(f"✅ {format_eur(planned)}"))
    return State.POINT_LINE


async def on_point_line(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    flow = get_flow(context, PointFlow)
    raw = text_of(update)
    plan = flow.draft.previous_plan
    if raw == kb.BTN_CANCEL_POINT:
        return await _cancel_point(update, context)
    if plan is None or flow.asking_line is None:
        raise RuntimeError("Montant reçu sans ligne de plan en cours")
    planned = plan.planned(flow.asking_line)
    amount = planned if raw == f"✅ {format_eur(planned)}" else parse_amount(raw)
    if amount is None or amount < 0:
        await reply(
            update, "❌ Montant invalide : un nombre positif ou 0, ex. 350", kb.point_line(f"✅ {format_eur(planned)}")
        )
        return State.POINT_LINE
    flow.confirmed[flow.asking_line] = amount
    if flow.adjusting:
        return await _ask_line(update, flow)
    return await _ask_next(update, context, flow, "✓ Virements enregistrés.")


async def _ask_next(update: Update, context: ContextTypes.DEFAULT_TYPE, flow: PointFlow, prefix: str) -> int:
    account = flow.current_account
    if account is not None:
        position = len(flow.balances) + 1
        question = views.render_point_account(account, position, len(flow.draft.accounts), today())
        await reply(update, f"{prefix}\n\n{question}", kb.POINT_BALANCE)
        return State.POINT_BALANCE
    question = views.render_point_income(flow.draft, today())
    await reply(update, f"{prefix}\n\n{question}", kb.point_income(flow.income_button))
    return State.POINT_INCOME


async def on_point_balance(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    flow = get_flow(context, PointFlow)
    raw = text_of(update)
    if raw == kb.BTN_CANCEL_POINT:
        return await _cancel_point(update, context)
    account = flow.current_account
    if account is None:
        raise RuntimeError("Solde reçu alors que tous les comptes sont relevés")
    balance = account.balance if raw == kb.BTN_UNCHANGED else parse_amount(raw)
    if balance is None:
        await reply(
            update, f"❌ Solde invalide. Exemples : 1250,50 · -80 · 0 — ou « {kb.BTN_UNCHANGED} »", kb.POINT_BALANCE
        )
        return State.POINT_BALANCE
    flow.balances[account.id] = balance
    return await _ask_next(update, context, flow, views.render_point_ack(account, balance))


async def on_point_income(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    flow = get_flow(context, PointFlow)
    raw = text_of(update)
    if raw == kb.BTN_CANCEL_POINT:
        return await _cancel_point(update, context)
    income = flow.draft.expected_income if raw == flow.income_button else parse_amount(raw)
    if income is None or income < 0:
        await reply(
            update, "❌ Montant invalide : un nombre positif ou 0, ex. 2500", kb.point_income(flow.income_button)
        )
        return State.POINT_INCOME
    return await _finish_point(update, context, flow, income)


async def _finish_point(update: Update, context: ContextTypes.DEFAULT_TYPE, flow: PointFlow, income: Decimal) -> int:
    day = today()
    outcome = await asyncio.to_thread(save_point, flow.draft, day, flow.balances, income, flow.confirmed or None)
    return await show_main_menu(update, context, views.render_point_outcome(outcome, day))


async def _cancel_point(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    return await show_main_menu(update, context, "Point annulé : rien n'a été enregistré.")


async def remind_point(context: ContextTypes.DEFAULT_TYPE) -> None:
    """Rappel du 1er du mois, sauf si le point du mois clôturé est déjà fait."""
    job = context.job
    if job is None or job.chat_id is None:
        return
    day = today()
    if await asyncio.to_thread(is_point_done, day):
        return
    upcoming = await asyncio.to_thread(upcoming_charges, day)
    await context.bot.send_message(
        chat_id=job.chat_id,
        text=views.render_point_reminder(closed_month(day), upcoming),
        parse_mode=ParseMode.HTML,
        reply_markup=kb.MAIN,
    )

"""Briques partagées par tous les parcours : états, réponses, saisie en cours, menu principal."""

import asyncio
import logging
from enum import IntEnum
from html import escape
from typing import TypeVar

from telegram import ReplyKeyboardMarkup, Update
from telegram.constants import ParseMode
from telegram.ext import ContextTypes, ConversationHandler

from app.bot import keyboards as kb

FlowT = TypeVar("FlowT")

logger = logging.getLogger(__name__)

_FLOW_KEY = "flow"


class State(IntEnum):
    MENU = 0
    PICK = 1
    NAME = 2
    AMOUNT = 3
    FREQUENCY = 4
    KIND = 5
    DUE_MONTH = 6
    DEADLINE = 7
    CONFIRM_DELETE = 8
    TARGET = 9
    POINT_BALANCE = 10
    POINT_INCOME = 11
    CATEGORY = 12
    NEW_CATEGORY = 13
    DEPOSITS = 14
    SETTINGS_MENU = 15
    SETTINGS_VALUE = 16
    POINT_CONFIRM = 17
    POINT_LINE = 18


def text_of(update: Update) -> str:
    message = update.effective_message
    return (message.text or "").strip() if message is not None else ""


def bold(name: str) -> str:
    return f"<b>{escape(name)}</b>"


async def reply(update: Update, text: str, keyboard: ReplyKeyboardMarkup) -> None:
    message = update.effective_message
    if message is not None:
        await message.reply_text(text, parse_mode=ParseMode.HTML, reply_markup=keyboard)


def peek_flow(context: ContextTypes.DEFAULT_TYPE) -> object | None:
    return context.user_data.get(_FLOW_KEY) if context.user_data is not None else None


def get_flow(context: ContextTypes.DEFAULT_TYPE, flow_type: type[FlowT]) -> FlowT:
    """Saisie en cours, conservée entre deux messages dans user_data."""
    flow = peek_flow(context)
    if not isinstance(flow, flow_type):
        raise RuntimeError(f"Saisie en cours absente ou inattendue : {type(flow).__name__}")
    return flow


def set_flow(context: ContextTypes.DEFAULT_TYPE, flow: object | None) -> None:
    if context.user_data is None:
        return
    if flow is None:
        context.user_data.pop(_FLOW_KEY, None)
    else:
        context.user_data[_FLOW_KEY] = flow


async def show_main_menu(update: Update, context: ContextTypes.DEFAULT_TYPE, text: str | None = None) -> int:
    set_flow(context, None)
    await reply(update, text if text is not None else await _home_text(), kb.MAIN)
    return ConversationHandler.END


async def _home_text() -> str:
    # Import local : views dépend de la couche core, common est importé partout.
    from app.bot import views
    from app.core.overview import load_steps

    try:
        return views.render_home(await asyncio.to_thread(load_steps))
    except Exception:
        # Le menu doit rester utilisable si la base ne répond pas ; l'erreur est journalisée, pas avalée.
        logger.exception("Chargement des premiers pas impossible")
        return "🏠 <b>Menu principal</b>"

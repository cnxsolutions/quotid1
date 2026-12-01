"""Messages Telegram (HTML). Les tableaux passent en <pre> : police à chasse fixe, montants alignés.

Largeur d'une ligne : 28 caractères, lisible sans retour à la ligne sur un écran de 375 px.
"""

from datetime import date
from decimal import Decimal
from html import escape

from app.bot.money import format_approx, format_eur
from app.bot.months import month_abbr, month_name, of_month
from app.core.invest_settings import InvestSettings, SafetyMode
from app.core.models import (
    MONTHS_PER_YEAR,
    ZERO,
    Account,
    AccountKind,
    Change,
    Frequency,
    MonthProgress,
    MonthReview,
    Overview,
    ProgressStatus,
    RecurringItem,
    add_months,
    monthly_by_category,
    monthly_total,
    total_balance,
)
from app.core.monthly_point import PointDraft, PointOutcome
from app.core.onboarding import Step, next_step
from app.core.plan import MIN_REVIEW_DAYS, Alert, AlertKind, MonthlyPlan
from app.core.plans import PlanRecord
from app.core.pro_investments import ProInvestment
from app.core.pro_investments import monthly_total as pro_total
from app.core.projection import Projection
from app.core.savings import GoalStatus, SavingsPlan

_LABEL_WIDTH = 16
_AMOUNT_WIDTH = 12
_KIND_HEADERS = {
    AccountKind.CURRENT: "COURANT",
    AccountKind.SAVINGS: "LIVRET/ÉPARGNE",
    AccountKind.PEA: "PEA",
    AccountKind.CTO: "COMPTE-TITRES",
}
_PROJECTION_MONTHS = (6, 12)
_COVERAGE_ADVICE_MIN = Decimal("3")


# ── Briques ──────────────────────────────────────────────────────────────────


def _fit(label: str) -> str:
    return label if len(label) <= _LABEL_WIDTH else label[: _LABEL_WIDTH - 1] + "…"


def _line(label: str, amount: Decimal, *, signed: bool = False) -> str:
    return f"{_fit(label):<{_LABEL_WIDTH}} {format_eur(amount, signed=signed):>{_AMOUNT_WIDTH}}"


def _pre(lines: list[str]) -> str:
    return "<pre>" + escape("\n".join(lines)) + "</pre>"


def short_date(day: date, today: date) -> str:
    return day.strftime("%d/%m" if day.year == today.year else "%d/%m/%Y")


def _upcoming_text(title: str, upcoming: list[tuple[date, RecurringItem]]) -> str:
    lines = [f"• {month_name(month)} : {escape(item.name)} — {format_eur(item.amount)}" for month, item in upcoming]
    return f"📅 <b>{title}</b>\n" + "\n".join(lines)


def _account_lines(accounts: list[Account] | tuple[Account, ...], today: date, *, details: bool) -> list[str]:
    """Comptes regroupés par type (avec sous-total) dès qu'il y a du courant et de l'épargne."""
    grouped = len({account.kind for account in accounts}) > 1
    indent = "  " if grouped else ""
    lines: list[str] = []
    for kind in AccountKind:
        group = [account for account in accounts if account.kind is kind]
        if not group:
            continue
        if grouped:
            lines.append(_line(_KIND_HEADERS[kind], total_balance(group)))
        for account in group:
            lines.append(_line(indent + account.name, account.balance))
            detail = _account_detail(account, today) if details else None
            if detail is not None:
                lines.append(f"{indent}  ↳ {detail}")
    return lines


def _account_detail(account: Account, today: date) -> str | None:
    parts: list[str] = []
    if account.updated_on is not None:
        parts.append(f"màj {short_date(account.updated_on, today)}")
    if account.last_change is not None:
        parts.append(format_eur(account.last_change, signed=True))
    if account.deposits is not None:
        parts.append(f"versé {format_eur(account.deposits)}")
    return " · ".join(parts) if parts else None


# ── Sections ─────────────────────────────────────────────────────────────────


def render_accounts(title: str, accounts: list[Account], empty_text: str, today: date) -> str:
    if not accounts:
        return f"<b>{title}</b>\n\n{empty_text}"
    lines = _account_lines(accounts, today, details=True)
    if len(accounts) > 1:
        lines += ["", _line("Total", total_balance(accounts))]
    return f"<b>{title}</b>\n{_pre(lines)}"


def render_recurring(title: str, items: list[RecurringItem], empty_text: str) -> str:
    if not items:
        return f"<b>{title}</b>\n\n{empty_text}"
    lines: list[str] = []
    undated = False
    for item in items:
        lines.append(_line(item.name, item.amount))
        if item.frequency is Frequency.YEARLY:
            when = month_abbr(item.due_month) if item.due_month is not None else "annuel"
            undated = undated or item.due_month is None
            lines.append(f"  ↳ {when} · {format_eur(item.monthly_amount)}/mois")
    monthly = monthly_total(items)
    by_category = monthly_by_category(items)
    if len(by_category) > 1:
        lines += ["", "PAR CATÉGORIE (/mois)", *(_line(name, amount) for name, amount in by_category.items())]
    lines += ["", _line("Total / mois", monthly), _line("Total / an", monthly * MONTHS_PER_YEAR)]
    text = f"<b>{title}</b>\n{_pre(lines)}"
    if undated:
        text += "\n<i>📅 Indique le mois d'échéance de tes charges annuelles : rappel à l'avance et bilan exact.</i>"
    return text


def render_change(change: Change, today: date) -> str:
    lines = [
        _line("Avant", change.before),
        _line("Maintenant", change.after),
        _line("Écart", change.delta, signed=True),
    ]
    text = f"✅ Mise à jour : <b>{escape(change.name)}</b>\n{_pre(lines)}"
    if change.previous_date is not None:
        text += f"\n<i>Écart depuis le {short_date(change.previous_date, today)}.</i>"
    return text


# ── Vue globale ──────────────────────────────────────────────────────────────


def _progress_text(progress: MonthProgress, today: date) -> str:
    since = progress.since
    if progress.status is ProgressStatus.NO_POINT or since is None:
        return "<i>📍 Fais ton premier point du mois pour suivre tes dépenses et obtenir ton plan.</i>"
    if progress.status is ProgressStatus.POINT_DUE and progress.due_month is not None:
        return f"📍 <b>Le point {of_month(progress.due_month)} est à faire</b> : ta paie est tombée."
    header = f"<b>Ce mois-ci</b> · depuis le point du {short_date(since.taken_on, today)}"
    if progress.status is ProgressStatus.STALE:
        return f"{header}\n<i>Mets à jour ton compte courant (🏦 Comptes → 🔄) pour voir où tu en es.</i>"
    lines = [_line("Dépensé", progress.spent), _line("Reste", progress.remaining)]
    text = (
        f"{header}\n{_pre(lines)}\n"
        "<i>Reste = revenus fixes − investissement visé − pro − dépensé (charges comprises).</i>"
    )
    if progress.remaining < 0:
        text += f"\n⚠️ Tu entames ton investissement visé de {format_eur(-progress.remaining)}."
    return text


def render_overview(overview: Overview, today: date) -> str:
    title = "<b>📊 Vue globale</b>"
    if overview.is_empty:
        return (
            f"{title}\n\nRien à afficher pour l'instant.\nAjoute tes comptes, charges et revenus fixes depuis le menu."
        )
    accounts = _account_lines(overview.accounts, today, details=False) or ["Comptes : aucun"]
    lines = [
        *accounts,
        _line("TOTAL", overview.total_balance),
        "",
        "PAR MOIS",
        _line("Revenus fixes", overview.monthly_incomes),
        _line("Charges", -overview.monthly_charges),
    ]
    if overview.living_estimate is not None:
        lines.append(_line("Reste à vivre", -overview.living_estimate))
    lines.append(_line("Investir (min)", -overview.savings_target))
    if overview.pro_budget > 0:
        lines.append(_line("Pro / pubs", -overview.pro_budget))
    margin = overview.margin
    if margin is not None:
        lines += ["", _line("Marge", margin, signed=True)]
    plan = overview.last_plan
    if plan is not None:
        lines += [
            "",
            f"DERNIER PLAN ({month_abbr(overview.last_plan_month.month)})"
            if overview.last_plan_month is not None
            else "DERNIER PLAN",
            _line("Investi", plan.get("pea", Decimal(0)) + plan.get("cto", Decimal(0))),
            _line("Vers livret", plan.get("savings", Decimal(0))),
        ]
        if plan.get("pro", Decimal(0)) > 0:
            lines.append(_line("Pro", plan["pro"]))
    text = f"{title}\n{_pre(lines)}"
    if margin is not None and margin > 0:
        extra = min(margin, max(overview.invest_max - overview.savings_target, ZERO))
        if extra > 0:
            text += (
                f"\n💡 Marge positive : le plan investit jusqu'à {format_eur(extra)} de plus "
                f"(maximum {format_eur(overview.invest_max)}), le reste est libre."
            )
    if plan is not None:
        text += "\n<i>Vers livret = ce que le plan met sur ton livret tant que la sécurité n'est pas au seuil.</i>"
    if margin is not None and margin < 0:
        text += (
            f"\n⚠️ Tes engagements dépassent tes revenus de {format_eur(-margin)} : "
            "baisse l'investissement, le pro ou le reste à vivre."
        )
    elif margin is None:
        text += "\nℹ️ Indique ton reste à vivre dans ⚙️ Réglages pour voir ta marge."
    upcoming = overview.upcoming(today)
    if upcoming:
        text += "\n\n" + _upcoming_text("Prochaines échéances", upcoming)
    return f"{text}\n\n{_progress_text(overview.progress(today), today)}"


# ── Sécurité et objectifs ────────────────────────────────────────────────────


def _goal_text(position: int, status: GoalStatus) -> str:
    goal = status.goal
    head = f"{position}. <b>{escape(goal.name)}</b> · {format_eur(status.funded)} / {format_eur(goal.amount)}"
    if goal.deadline is not None:
        head += f" · {month_name(goal.deadline)}"
    if status.reached:
        return f"{head}\n   ✅ Atteint"
    if status.overdue:
        return f"{head}\n   ⚠️ Date dépassée : il manque {format_eur(status.gap)}"
    details: list[str] = []
    if status.required_per_month is not None:
        details.append(f"il faut {format_eur(status.required_per_month)}/mois")
    else:
        details.append(f"il manque {format_eur(status.gap)}")
    if status.eta is not None:
        verdict = {True: " ✅", False: " ⚠️ en retard", None: ""}[status.on_track]
        details.append(f"au rythme actuel : {month_name(status.eta)}{verdict}")
    sentence = " · ".join(details)
    return f"{head}\n   {sentence[0].upper()}{sentence[1:]}"


def render_savings(plan: SavingsPlan) -> str:
    lines = [_line("Épargne dispo", plan.savings_balance)]
    if plan.reserved_provisions > 0:
        lines += [
            _line("  provisions", -plan.reserved_provisions),
            _line("Sécurité nette", plan.safety_level),
        ]
    if plan.safety_threshold is not None:
        lines.append(_line("Seuil sécurité", plan.safety_threshold))
    if plan.monthly_pace is not None:
        lines.append(_line("Rythme / mois", plan.monthly_pace, signed=True))
        for months in _PROJECTION_MONTHS:
            projected = plan.projection(months)
            if projected is not None:
                lines.append(_line(f"Dans {months} mois", projected))
    parts = [f"<b>🛟 Sécurité &amp; objectifs</b>\n{_pre(lines)}"]

    notes: list[str] = []
    if plan.safety_threshold is not None and plan.has_savings_accounts:
        gap = plan.safety_threshold - plan.safety_level
        if gap <= 0:
            notes.append("✅ Seuil atteint : le plan ne verse rien vers le livret et investit ton budget.")
        else:
            notes.append(
                f"⚠️ Il manque {format_eur(gap)} pour atteindre le seuil : le plan met d'abord un peu sur "
                "ton livret chaque mois (plafond dans ⚙️ Réglages) avant d'investir."
            )
    if not plan.has_savings_accounts:
        notes.append("⚠️ Aucun compte de type « Livret / épargne » : 🏦 Comptes → 🏷 Type.")
    if plan.monthly_pace is None:
        notes.append("<i>Rythme et projections : disponibles après deux points du mois.</i>")
    else:
        notes.append(
            f"<i>Rythme mesuré sur {plan.pace_months} mois. Rythme et projections sont indicatifs : "
            "ils ne changent pas ton plan.</i>"
        )
    coverage = plan.coverage_months
    if coverage is not None and plan.has_savings_accounts:
        advice = " ⚠️ On conseille 3 à 6 mois." if coverage < _COVERAGE_ADVICE_MIN else ""
        coverage_text = f"{coverage:.1f}".replace(".", ",")
        notes.append(
            f"🛟 Ton épargne dispo couvre <b>{coverage_text} mois</b> de dépenses "
            f"({format_eur(plan.monthly_expenses)}/mois).{advice}"
        )
    if plan.reserved_provisions > 0:
        notes.append(
            "<i>Provisions = part déjà mise de côté pour tes charges annuelles : "
            "elle ne compte pas dans la sécurité.</i>"
        )
    notes.append(
        "<i>Épargne dispo = tes comptes de type Livret / épargne. Tes placements (PEA, compte-titres) sont suivis "
        "dans 📈 Projection ; le montant à investir se règle dans ⚙️ Réglages.</i>"
    )
    parts.append("\n".join(notes))

    if plan.goals:
        goals = "\n".join(_goal_text(i, status) for i, status in enumerate(plan.goals, start=1))
        parts.append(
            f"<b>Objectifs</b>\n{goals}\n"
            "<i>Ton épargne dispo remplit d'abord les objectifs sans date, puis les autres par date.</i>"
        )
    else:
        parts.append(
            "<b>Objectifs</b>\nAucun pour l'instant : « ➕ Ajouter » pour viser un projet "
            "(voyage, voiture…) ou un matelas de sécurité."
        )
    return "\n\n".join(parts)


# ── Point du mois ────────────────────────────────────────────────────────────


def render_point_reminder(month: date, upcoming: list[tuple[date, RecurringItem]]) -> str:
    text = (
        f"📍 <b>C'est l'heure du point {of_month(month)}</b>\n"
        "Ta paie est tombée : relève tes comptes en 2 minutes pour voir ce que tu as dépensé et mis de côté, "
        "et obtenir ton plan du mois.\n"
        "Appuie sur « 📍 Point du mois »."
    )
    if upcoming:
        text += "\n\n" + _upcoming_text("À prévoir", upcoming)
    return text


def render_point_intro(draft: PointDraft) -> str:
    count = len(draft.accounts)
    text = (
        f"📍 <b>Point {of_month(draft.month)}</b>\n"
        f"{count} compte{'s' if count > 1 else ''} à relever, rien n'est enregistré avant la fin."
    )
    if draft.replacing:
        text += "\n<i>Ce point existe déjà : il sera remplacé.</i>"
    if draft.previous is None:
        text += "\n<i>Premier point : il servira de référence pour les prochains bilans.</i>"
    return text


def render_point_account(account: Account, position: int, count: int, today: date) -> str:
    text = f"🏦 <b>{escape(account.name)}</b> ({position}/{count})\nDernier solde : {format_eur(account.balance)}"
    if account.updated_on is not None:
        text += f" (màj {short_date(account.updated_on, today)})"
    return f"{text}\nNouveau solde ?"


def render_point_ack(account: Account, balance: Decimal) -> str:
    delta = balance - account.balance
    change = "inchangé" if delta == 0 else format_eur(delta, signed=True)
    return f"✓ {escape(account.name)} : {format_eur(balance)} ({change})"


def render_point_income(draft: PointDraft, today: date) -> str:
    since = f" depuis le point du {short_date(draft.previous.taken_on, today)}" if draft.previous else ""
    text = f"💼 <b>Revenus reçus</b>{since}\n<i>Ils servent à calculer ton plan du mois.</i>"
    if draft.monthly_fixed_incomes <= 0:
        return f"{text}\nAucun revenu fixe enregistré : tape le montant reçu (0 si rien)."
    months = f" sur {draft.months} mois" if draft.months > 1 else ""
    return (
        f"{text}\nRevenus fixes prévus{months} : {format_eur(draft.expected_income)}\n"
        "Si c'est bien ça, touche le bouton. Sinon tape le montant réel (prime, remboursement, vente…)."
    )


def _living_verdict(review: MonthReview, has_undated_yearly: bool) -> str:
    budget = review.living_budget
    gap = review.living - budget
    if gap <= 0:
        return f"✅ Au quotidien (courses, sorties…) : {format_eur(-gap)} sous le budget ({format_eur(budget)})"
    text = f"⚠️ Au quotidien (courses, sorties…) : {format_eur(gap)} au-dessus du budget ({format_eur(budget)})"
    if has_undated_yearly:
        text += "\n<i>Une charge annuelle sans mois d'échéance (📦 Charges → 📅) peut fausser ce chiffre.</i>"
    return text


def _savings_verdict(review: MonthReview) -> str | None:
    goal = review.savings_goal
    saved = review.net_saved
    label = "Mis de côté (net)" if review.provisions != 0 else "Mis de côté"
    if goal <= 0:
        return f"⚠️ Tes comptes ont baissé de {format_eur(-review.saved)}." if review.saved < 0 else None
    if saved >= goal:
        return f"✅ {label} : objectif de {format_eur(goal)} atteint ({format_eur(saved - goal, signed=True)})"
    return f"⚠️ {label} : {format_eur(saved)} pour {format_eur(goal)} visés ({format_eur(saved - goal, signed=True)})"


def render_point_outcome(outcome: PointOutcome, today: date) -> str:
    checkpoint = outcome.checkpoint
    replaced = "\n<i>Remplace le point déjà enregistré pour ce mois.</i>" if outcome.replaced else ""
    plan_card = (
        "\n\n" + render_plan(outcome.plan, outcome.plan_month, outcome.upcoming, outcome.projection)
        if outcome.plan is not None and outcome.plan_month is not None
        else ""
    )
    # Les échéances à venir sont déjà dans le plan ; sans plan, elles restent affichées ici.
    upcoming = "\n\n" + _upcoming_text("À prévoir", outcome.upcoming) if outcome.upcoming and not plan_card else ""
    review = outcome.review
    if review is None:
        return (
            f"📍 <b>Premier point enregistré</b> ({month_name(checkpoint.month)})\n"
            f"Total de tes comptes : <b>{format_eur(checkpoint.total_balance)}</b>\n\n"
            "Il sert de référence : ton premier bilan (dépenses, épargne) arrivera "
            f"au prochain point, fin {month_name(add_months(checkpoint.month, 1))}.{replaced}{upcoming}{plan_card}"
        )
    lines = [
        _line("Total comptes", checkpoint.total_balance),
        _line("Revenus reçus", checkpoint.income),
        _line("Mis de côté", review.saved, signed=True),
    ]
    if review.provisions != 0:
        lines += [
            _line("  provisions", review.provisions, signed=True),
            _line("  nette", review.net_saved, signed=True),
        ]
    if review.market_gain != 0:
        lines.append(_line("Plus-value", review.market_gain, signed=True))
    lines += [
        _line("Dépensé", review.spent),
        _line("  charges fixes", review.charges),
        _line("  au quotidien", review.living),
    ]
    verdicts = [_living_verdict(review, outcome.has_undated_yearly)]
    savings = _savings_verdict(review)
    if savings is not None:
        verdicts.append(savings)
    if review.provisions != 0:
        verdicts.append(
            "<i>Provisions : part de tes charges annuelles mise de côté (négative le mois d'une échéance).</i>"
        )
    period = f"depuis le point du {short_date(review.previous.taken_on, today)} ({review.days} jours)"
    if review.months > 1:
        period += f", sur {review.months} mois"
    if review.days < MIN_REVIEW_DAYS:
        verdicts.append(
            f"⚠️ Période courte ({review.days} jours) : ton rythme de dépenses est peu fiable, "
            "il n'est pas utilisé pour calculer ton plan."
        )
    return (
        f"📍 <b>Bilan {of_month(checkpoint.month)}</b>\n{_pre(lines)}\n"
        + "\n".join(verdicts)
        + f"\n<i>Calculé {period}.</i>{replaced}{upcoming}{plan_card}"
    )


# ── Réglages d'investissement ────────────────────────────────────────────────


def _text_line(label: str, value: str) -> str:
    return f"{_fit(label):<{_LABEL_WIDTH}} {value:>{_AMOUNT_WIDTH}}"


def safety_text(settings: InvestSettings) -> str:
    if settings.safety_mode is SafetyMode.FIXED:
        return format_eur(settings.safety_fixed)
    return f"{settings.safety_months.normalize():f} mois".replace(".", ",")


def render_settings(settings: InvestSettings) -> str:
    pea = int((settings.pea_share * 100).to_integral_value())
    living = format_eur(settings.living_estimate) if settings.living_estimate is not None else "auto"
    rates = (settings.return_low, settings.return_mid, settings.return_high)
    lines = [
        _text_line("Seuil sécurité", safety_text(settings)),
        _line("Remontée max", settings.safety_refill_cap),
        _line("Investir min", settings.invest_min),
        _line("Investir max", settings.invest_max),
        _text_line("PEA / CTO", f"{pea} / {100 - pea} %"),
        _text_line("Reste à vivre", living),
        _text_line("Horizon", f"{settings.horizon_years} ans"),
        _text_line(
            "Revenu visé", format_eur(settings.target_income) if settings.target_income is not None else "aucun"
        ),
        _text_line(
            "Rendements", " · ".join(f"{(rate * 100).normalize():f}".replace(".", ",") for rate in rates) + " %"
        ),
    ]
    return (
        f"<b>⚙️ Réglages d'investissement</b>\n{_pre(lines)}\n"
        "<i>Chaque mois, le plan remplit dans l'ordre : charges → seuil de sécurité (remontée plafonnée) → "
        "investissement minimum → investissement jusqu'au maximum.\n"
        "Reste à vivre = ce que tu veux avoir chaque mois hors charges fixes (courses, sorties, transport…) ; "
        "« auto » = moyenne de tes derniers bilans.</i>"
    )


# ── Plan du mois ─────────────────────────────────────────────────────────────

_LINE_LABELS = {
    "savings": "Livret / épargne (provisions + sécurité)",
    "pea": "PEA",
    "cto": "Compte-titres",
    "pro": "Investissement pro",
}


def render_plan_confirmation(record: PlanRecord) -> str:
    lines = [
        _line("Livret / épargne", record.planned("savings")),
        _line("PEA", record.planned("pea")),
        _line("Compte-titres", record.planned("cto")),
        _line("Pro", record.planned("pro")),
    ]
    return (
        f"🔁 <b>Plan {of_month(add_months(record.month, 1))}</b> : l'as-tu suivi ?\n{_pre(lines)}\n"
        "Touche « Oui » si tout est viré, ou ajuste ce qui a vraiment été fait."
    )


def render_line_prompt(key: str, planned: Decimal) -> str:
    return f"💶 <b>{_LINE_LABELS[key]}</b> : prévu {format_eur(planned)}.\nMontant réellement viré ?"


def _alert_text(alert: Alert) -> str:
    amount = format_eur(alert.amount)
    match alert.kind:
        case AlertKind.SHORTFALL:
            return (
                f"🚨 Ton salaire ne couvre pas charges, provisions et reste à vivre : il manque {amount}. "
                "Rien n'est investi ce mois-ci."
            )
        case AlertKind.NO_LIVING_ESTIMATE:
            return (
                "ℹ️ Reste à vivre inconnu (courses, sorties, transport…), faute de bilan : "
                "indique-le dans ⚙️ Réglages → Reste à vivre pour un plan juste."
            )
        case AlertKind.SAFETY_LOW:
            when = f", soit environ {alert.months} mois" if alert.months is not None else ""
            return f"🛟 Seuil de sécurité pas encore atteint : il manque {amount} après ce mois{when}."
        case AlertKind.MIN_NOT_REACHED:
            return f"⚠️ Investissement minimum non atteint : il manque {amount}."
        case AlertKind.PRO_PARTIAL:
            return f"⚠️ Budget pro couvert en partie : il manque {amount}."
        case AlertKind.PEA_FULL:
            return "ℹ️ Plafond du PEA atteint : le reste va au compte-titres."


def render_plan(
    plan: MonthlyPlan,
    month: date,
    upcoming: list[tuple[date, RecurringItem]],
    projection: Projection | None = None,
) -> str:
    lines = [
        _line("Salaire reçu", plan.income),
        "À PAYER",
        _line("  Charges fixes", plan.charges),
        _line("  Provisions", plan.provisions),
        _line("  Reste à vivre", plan.living),
    ]
    reste = plan.income - plan.charges - plan.provisions - plan.living
    lines += [_line("À répartir", max(reste, Decimal(0))), "", "À VIRER"]
    lines += [_line("  Épargne sécu.", plan.safety, signed=True), _line("  Investir", plan.invest, signed=True)]
    if plan.invest > 0:
        lines += [_line("   PEA", plan.pea), _line("   Compte-titres", plan.cto)]
    if plan.pro > 0:
        lines.append(_line("  Pro / pubs", plan.pro, signed=True))
    lines += ["", _line("Reste libre", plan.free)]
    coverage = ""
    if plan.safety_threshold > 0:
        coverage = f"\n🛟 Sécurité : {format_eur(plan.safety_level_after)} / {format_eur(plan.safety_threshold)}"
    notes = "".join(f"\n{_alert_text(alert)}" for alert in plan.alerts)
    due = "\n\n" + _upcoming_text("À prévoir", upcoming) if upcoming else ""
    outlook = f"\n\n{projection_line(projection)}\n<i>Simulation, pas une promesse.</i>" if projection else ""
    virements = (
        f"\n\n➡️ <b>Virements</b> : livret {format_eur(plan.savings)} · PEA {format_eur(plan.pea)} · "
        f"compte-titres {format_eur(plan.cto)}" + (f" · pro {format_eur(plan.pro)}" if plan.pro > 0 else "")
    )
    return f"🗓 <b>Plan de {month_name(month)}</b>\n{_pre(lines)}{coverage}{notes}{virements}{outlook}{due}"


# ── Projection à long terme ──────────────────────────────────────────────────

PROJECTION_DISCLAIMER = (
    "<i>Simulation à partir de tes versements et de rendements supposés, avant impôts et inflation : "
    "une estimation, pas une promesse ni un conseil en investissement.</i>"
)


def projection_line(projection: Projection) -> str:
    low, mid, high = projection.scenarios
    return (
        f"🎯 À ce rythme, dans {projection.years} ans : ≈ {format_approx(mid.final)} "
        f"(prudent {format_approx(low.final)} · optimiste {format_approx(high.final)})"
    )


def render_projection(projection: Projection) -> str:
    low, mid, high = projection.scenarios
    lines = [
        _line("Placements", projection.capital),
        _line("Versement / mois", projection.monthly),
        _line("Horizon", Decimal(projection.years)).replace(" €", " ans").replace(",00", ""),
        "",
        _line("Versé au total", projection.invested),
    ]
    for scenario in (low, mid, high):
        label = f"{scenario.label} {int(scenario.rate * 10000) / 100:g} %"
        lines.append(_text_line(label, format_approx(scenario.final)))
    gain = mid.final - projection.invested
    lines += ["", _text_line("Gains (attendu)", format_approx(gain))]
    text = f"<b>📈 Projection à {projection.years} ans</b>\n{_pre(lines)}"
    text += (
        f"\n💬 Le scénario attendu pourrait te verser ≈ {format_eur(projection.expected_income)} / mois "
        "(retrait de 4 % par an)."
    )
    if projection.target_capital is not None and projection.required_monthly is not None:
        shortfall = projection.shortfall or Decimal(0)
        if shortfall == 0:
            text += f"\n✅ Objectif atteint : {format_approx(projection.target_capital)} nécessaires."
        else:
            text += (
                f"\n🎯 Objectif : {format_approx(projection.target_capital)} nécessaires. Il manque "
                f"{format_approx(shortfall)} : vise ≈ {format_eur(projection.required_monthly)} / mois "
                f"(tu en mets {format_eur(projection.monthly)})."
            )
    else:
        text += "\n<i>Indique ton revenu mensuel visé dans ⚙️ Réglages pour savoir combien verser.</i>"
    if projection.capital == 0 and projection.monthly == 0:
        text += "\n<i>Aucun placement pour l'instant : ajoute un PEA ou un compte-titres dans 🏦 Comptes.</i>"
    return f"{text}\n\n{PROJECTION_DISCLAIMER}"


# ── Investissements pro ──────────────────────────────────────────────────────


def render_pro(title: str, items: list[ProInvestment], empty_text: str) -> str:
    if not items:
        return f"<b>{title}</b>\n\n{empty_text}"
    lines = [_line(item.name, item.amount) for item in items]
    lines += ["", _line("Total / mois", pro_total(items))]
    return (
        f"<b>{title}</b>\n{_pre(lines)}\n"
        "<i>Ce budget entre dans ton plan du mois, après l'investissement minimum. "
        "Au point suivant, tu confirmes ce qui a vraiment été dépensé.</i>"
    )


# ── Accueil ──────────────────────────────────────────────────────────────────


def render_home(steps: list[Step]) -> str:
    pending = next_step(steps)
    if pending is None:
        return "🏠 <b>Menu principal</b>\n<i>Chaque fin de mois : 📍 Point du mois, puis suis le plan.</i>"
    lines = [f"{'✅' if step.done else '⬜'} {step.label}" for step in steps]
    return (
        "🏠 <b>Premiers pas</b>\n" + "\n".join(lines) + f"\n\n👉 Prochaine étape : <b>{pending.where}</b>"
        f" — {pending.label[0].lower()}{pending.label[1:]}."
    )

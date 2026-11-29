"""Moteur du plan mensuel : à partir du salaire reçu, combien mettre où.

Fonctions pures (aucun accès réseau). Cascade, dans cet ordre :
    1. charges mensuelles   2. provisions des charges annuelles   3. vie courante estimée
    4. remontée vers le seuil de sécurité (plafonnée)   5. investissement jusqu'au minimum
    6. budget pro   7. investissement jusqu'au maximum   8. reste libre
Si le salaire ne couvre pas 1 à 3, rien n'est alloué et le manque est signalé : jamais de montant négatif.
"""

import math
from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal
from enum import Enum

from app.core.invest_settings import InvestSettings, SafetyMode
from app.core.models import MONTHS_PER_YEAR, ZERO, MonthReview, RecurringItem, to_cents

PEA_CEILING = Decimal("150000")  # plafond de versements du PEA
LIVING_WINDOW = 3  # nombre de bilans moyennés pour estimer la vie courante

# Lignes que l'utilisateur confirme au point suivant (D12) : épargne = provisions + remontée de sécurité.
CONFIRMABLE = ("savings", "pea", "cto", "pro")


class AlertKind(Enum):
    SHORTFALL = "shortfall"  # le salaire ne couvre pas charges + provisions + vie courante
    NO_LIVING_ESTIMATE = "no_living_estimate"  # ni bilan, ni réglage : vie courante inconnue (comptée 0)
    SAFETY_LOW = "safety_low"  # le seuil n'est pas atteint après la remontée de ce mois
    MIN_NOT_REACHED = "min_not_reached"  # l'investissement minimum n'est pas atteint
    PRO_PARTIAL = "pro_partial"  # le budget pro n'est pas entièrement couvert
    PEA_FULL = "pea_full"  # le plafond du PEA limite le versement : le reste va au compte-titres


@dataclass(frozen=True)
class Alert:
    kind: AlertKind
    amount: Decimal = ZERO  # manque ou montant concerné
    months: int | None = None  # SAFETY_LOW : mois pour atteindre le seuil au rythme du plafond


@dataclass(frozen=True)
class PlanInputs:
    income: Decimal  # salaire (revenus) reçu à répartir
    monthly_charges: Decimal  # charges mensuelles, hors provisions annuelles
    provisions: Decimal  # part mensuelle (1/12) des charges annuelles
    living: Decimal  # vie courante mensuelle estimée
    living_known: bool
    safety_level: Decimal  # épargne liquide hors provisions déjà accumulées
    safety_threshold: Decimal
    safety_refill_cap: Decimal
    invest_min: Decimal
    invest_max: Decimal
    pea_share: Decimal  # de 0 à 1
    pea_room: Decimal | None  # versements possibles avant le plafond du PEA ; None = non limité
    pro_budget: Decimal  # investissements pro souhaités par mois


@dataclass(frozen=True)
class MonthlyPlan:
    income: Decimal
    charges: Decimal
    provisions: Decimal
    living: Decimal
    safety: Decimal  # remontée vers le seuil de sécurité
    pea: Decimal
    cto: Decimal
    pro: Decimal
    free: Decimal
    safety_level_after: Decimal
    safety_threshold: Decimal
    alerts: tuple[Alert, ...]

    @property
    def invest(self) -> Decimal:
        return self.pea + self.cto

    @property
    def savings(self) -> Decimal:
        """À virer vers l'épargne : provisions des charges annuelles + remontée de sécurité."""
        return self.provisions + self.safety

    @property
    def allocated(self) -> Decimal:
        return self.charges + self.provisions + self.living + self.safety + self.invest + self.pro + self.free

    def amounts(self) -> dict[str, Decimal]:
        """Montants à confirmer au point suivant."""
        return {"savings": self.savings, "pea": self.pea, "cto": self.cto, "pro": self.pro}

    def has(self, kind: AlertKind) -> bool:
        return any(alert.kind is kind for alert in self.alerts)


def build_plan(inputs: PlanInputs) -> MonthlyPlan:
    alerts: list[Alert] = []
    if not inputs.living_known:
        alerts.append(Alert(AlertKind.NO_LIVING_ESTIMATE))

    committed = inputs.monthly_charges + inputs.provisions + inputs.living
    shortfall = committed - inputs.income
    level = max(inputs.safety_level, ZERO)

    if shortfall > 0:
        alerts.append(Alert(AlertKind.SHORTFALL, shortfall))
        if inputs.invest_min > 0:
            alerts.append(Alert(AlertKind.MIN_NOT_REACHED, inputs.invest_min))
        return MonthlyPlan(
            income=inputs.income,
            charges=inputs.monthly_charges,
            provisions=inputs.provisions,
            living=inputs.living,
            safety=ZERO,
            pea=ZERO,
            cto=ZERO,
            pro=ZERO,
            free=ZERO,
            safety_level_after=level,
            safety_threshold=inputs.safety_threshold,
            alerts=tuple(alerts),
        )

    remaining = inputs.income - committed

    safety = min(max(inputs.safety_threshold - level, ZERO), inputs.safety_refill_cap, remaining)
    remaining -= safety

    base = min(inputs.invest_min, remaining)
    remaining -= base

    pro = min(inputs.pro_budget, remaining)
    remaining -= pro

    extra = min(max(inputs.invest_max - base, ZERO), remaining)
    remaining -= extra

    invest = base + extra
    pea = to_cents(invest * inputs.pea_share)
    if inputs.pea_room is not None and pea > inputs.pea_room:
        pea = max(inputs.pea_room, ZERO)
        alerts.append(Alert(AlertKind.PEA_FULL, pea))
    cto = invest - pea

    level_after = level + safety
    if level_after < inputs.safety_threshold:
        gap = inputs.safety_threshold - level_after
        months = math.ceil(gap / inputs.safety_refill_cap) if inputs.safety_refill_cap > 0 else None
        alerts.append(Alert(AlertKind.SAFETY_LOW, gap, months))
    if invest < inputs.invest_min:
        alerts.append(Alert(AlertKind.MIN_NOT_REACHED, inputs.invest_min - invest))
    if pro < inputs.pro_budget:
        alerts.append(Alert(AlertKind.PRO_PARTIAL, inputs.pro_budget - pro))

    return MonthlyPlan(
        income=inputs.income,
        charges=inputs.monthly_charges,
        provisions=inputs.provisions,
        living=inputs.living,
        safety=safety,
        pea=pea,
        cto=cto,
        pro=pro,
        free=remaining,
        safety_level_after=level_after,
        safety_threshold=inputs.safety_threshold,
        alerts=tuple(alerts),
    )


# ── Briques du plan ──────────────────────────────────────────────────────────


def safety_threshold(settings: InvestSettings, monthly_expenses: Decimal) -> Decimal:
    """Seuil de sécurité : N mois de dépenses, ou montant fixe."""
    if settings.safety_mode is SafetyMode.FIXED:
        return settings.safety_fixed
    return to_cents(settings.safety_months * monthly_expenses)


def accrued_provisions(items: Sequence[RecurringItem], month: int) -> Decimal:
    """Provisions déjà mises de côté au début du mois `month` (1 à 12) pour les charges annuelles datées.

    Le mois suivant une échéance, 1/12 est de côté ; le mois d'une échéance, la charge est entièrement provisionnée.
    Une charge annuelle sans mois d'échéance n'a pas de réserve connue : elle est ignorée.
    """
    total = ZERO
    for item in items:
        if item.is_dated_yearly and item.due_month is not None:
            months_set_aside = (month - item.due_month - 1) % 12 + 1
            total += item.amount / MONTHS_PER_YEAR * months_set_aside
    return total


def estimate_living(reviews: Sequence[MonthReview], configured: Decimal | None) -> tuple[Decimal, bool]:
    """Vie courante mensuelle : le réglage s'il existe, sinon la moyenne des derniers bilans (du plus récent au plus
    ancien). Renvoie (montant, connu)."""
    if configured is not None:
        return configured, True
    recent = reviews[:LIVING_WINDOW]
    if not recent:
        return ZERO, False
    monthly = [max(review.living, ZERO) / review.months for review in recent]
    return to_cents(sum(monthly, ZERO) / len(monthly)), True


def pea_room(deposits: Sequence[Decimal | None], has_pea: bool) -> Decimal | None:
    """Versements encore possibles sur le PEA. Sans PEA, tout va au compte-titres (marge nulle)."""
    if not has_pea:
        return ZERO
    return max(PEA_CEILING - sum((d for d in deposits if d is not None), ZERO), ZERO)

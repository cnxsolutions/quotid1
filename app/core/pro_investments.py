"""Investissements pro (Google Ads, outils, formation…) : un budget mensuel par ligne.

Contenu complété au lot L6 ; le plan mensuel n'a besoin ici que du budget total.
"""

from decimal import Decimal

from app.core.models import ZERO


class ProInvestmentRepository:
    def monthly_budget(self) -> Decimal:
        return ZERO


pro_investments = ProInvestmentRepository()

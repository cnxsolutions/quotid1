"""Projection à long terme : intérêts composés mensuels, trois scénarios, objectif et versement nécessaire.

Simulation à hypothèses modifiables (réglages), avant impôts et inflation : jamais une promesse de rendement.
"""

from dataclasses import dataclass
from decimal import Decimal

from app.core.invest_settings import InvestSettings
from app.core.models import MONTHS_PER_YEAR, ZERO, to_cents

WITHDRAWAL_RATE = Decimal("0.04")  # règle des 4 % : un capital finance 4 % de retrait par an


def _growth(annual_rate: Decimal, months: int) -> Decimal:
    return (1 + annual_rate / MONTHS_PER_YEAR) ** months


def project(capital: Decimal, monthly: Decimal, annual_rate: Decimal, years: int) -> Decimal:
    """Capital après `years` ans : capital de départ + versement mensuel, intérêts composés chaque mois."""
    months = years * 12
    if annual_rate == 0:
        return to_cents(capital + monthly * months)
    growth = _growth(annual_rate, months)
    return to_cents(capital * growth + monthly * (growth - 1) / (annual_rate / MONTHS_PER_YEAR))


def required_monthly(target: Decimal, capital: Decimal, annual_rate: Decimal, years: int) -> Decimal:
    """Versement mensuel pour atteindre `target` (0 si le capital de départ suffit déjà à lui seul)."""
    months = years * 12
    if annual_rate == 0:
        need = target - capital
        return to_cents(max(need, ZERO) / months)
    growth = _growth(annual_rate, months)
    need = target - capital * growth
    if need <= 0:
        return ZERO
    return to_cents(need * (annual_rate / MONTHS_PER_YEAR) / (growth - 1))


def capital_for_income(monthly_income: Decimal) -> Decimal:
    """Capital à constituer pour se verser ce revenu mensuel (règle des 4 %)."""
    return to_cents(monthly_income * MONTHS_PER_YEAR / WITHDRAWAL_RATE)


def income_from_capital(capital: Decimal) -> Decimal:
    return to_cents(capital * WITHDRAWAL_RATE / MONTHS_PER_YEAR)


@dataclass(frozen=True)
class Scenario:
    label: str
    rate: Decimal
    final: Decimal
    yearly: tuple[Decimal, ...]  # capital à la fin de chaque année, de l'année 0 à l'horizon


@dataclass(frozen=True)
class Projection:
    capital: Decimal  # valeur actuelle des comptes de placement
    monthly: Decimal  # versement mensuel supposé constant
    years: int
    scenarios: tuple[Scenario, Scenario, Scenario]  # prudent, attendu, optimiste
    target_capital: Decimal | None  # capital correspondant au revenu mensuel visé
    required_monthly: Decimal | None  # versement nécessaire pour l'atteindre au scénario attendu

    @property
    def invested(self) -> Decimal:
        """Total mis de sa poche : capital de départ + versements."""
        return self.capital + self.monthly * self.years * 12

    @property
    def expected(self) -> Scenario:
        return self.scenarios[1]

    @property
    def expected_income(self) -> Decimal:
        """Revenu mensuel que le capital attendu permettrait de retirer."""
        return income_from_capital(self.expected.final)

    @property
    def shortfall(self) -> Decimal | None:
        """Ce qu'il manque au scénario attendu pour atteindre l'objectif (0 s'il est atteint)."""
        if self.target_capital is None:
            return None
        return max(self.target_capital - self.expected.final, ZERO)


def build_projection(settings: InvestSettings, capital: Decimal, monthly: Decimal) -> Projection:
    years = settings.horizon_years
    rates = (("Prudent", settings.return_low), ("Attendu", settings.return_mid), ("Optimiste", settings.return_high))
    scenarios = tuple(
        Scenario(
            label=label,
            rate=rate,
            final=project(capital, monthly, rate, years),
            yearly=tuple(project(capital, monthly, rate, year) for year in range(years + 1)),
        )
        for label, rate in rates
    )
    target = None if settings.target_income is None else capital_for_income(settings.target_income)
    needed = None if target is None else required_monthly(target, capital, settings.return_mid, years)
    return Projection(
        capital=capital,
        monthly=monthly,
        years=years,
        scenarios=(scenarios[0], scenarios[1], scenarios[2]),
        target_capital=target,
        required_monthly=needed,
    )

"""Premiers pas : ce qui reste à faire pour que le plan du mois soit juste (fonctions pures)."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Step:
    label: str
    where: str  # bouton du menu où le faire
    done: bool


def build_steps(*, accounts: int, incomes: int, charges: int, settings_customized: bool, has_point: bool) -> list[Step]:
    return [
        Step("Ajoute tes comptes (courant, épargne, PEA, compte-titres)", "🏦 Comptes", accounts > 0),
        Step("Recense tes revenus fixes", "💼 Revenus fixes", incomes > 0),
        Step("Recense tes charges, perso et pro", "📦 Charges", charges > 0),
        Step("Règle ton seuil de sécurité et ta fourchette d'investissement", "⚙️ Réglages", settings_customized),
        Step("Fais ton premier point du mois", "📍 Point du mois", has_point),
    ]


def next_step(steps: list[Step]) -> Step | None:
    return next((step for step in steps if not step.done), None)

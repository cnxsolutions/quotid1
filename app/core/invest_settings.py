"""Réglages d'investissement : une seule ligne (id = 1), créée par la migration."""

from dataclasses import dataclass
from decimal import Decimal
from enum import Enum

from app.core.database import supabase
from app.core.models import ZERO
from app.core.rows import Row, as_decimal, as_int, as_optional_decimal, as_str

_TABLE = "invest_settings"
_ROW_ID = 1


class SafetyMode(str, Enum):
    MONTHS = "months"  # N mois de dépenses
    FIXED = "fixed"  # montant fixe


@dataclass(frozen=True)
class InvestSettings:
    safety_mode: SafetyMode = SafetyMode.MONTHS
    safety_months: Decimal = Decimal("6")
    safety_fixed: Decimal = ZERO
    safety_refill_cap: Decimal = Decimal("150")  # remontée maximale vers le seuil, par mois
    invest_min: Decimal = Decimal("400")
    invest_max: Decimal = Decimal("500")
    pea_share: Decimal = Decimal("0.70")  # part du PEA dans l'investissement, de 0 à 1
    living_estimate: Decimal | None = None  # vie courante mensuelle ; vide = moyenne des derniers bilans
    horizon_years: int = 20
    target_income: Decimal | None = None  # revenu mensuel visé à l'horizon
    return_low: Decimal = Decimal("0.03")
    return_mid: Decimal = Decimal("0.05")
    return_high: Decimal = Decimal("0.07")


def _to_settings(row: Row) -> InvestSettings:
    return InvestSettings(
        safety_mode=SafetyMode(as_str(row["safety_mode"])),
        safety_months=as_decimal(row["safety_months"]),
        safety_fixed=as_decimal(row["safety_fixed"]),
        safety_refill_cap=as_decimal(row["safety_refill_cap"]),
        invest_min=as_decimal(row["invest_min"]),
        invest_max=as_decimal(row["invest_max"]),
        pea_share=as_decimal(row["pea_share"]),
        living_estimate=as_optional_decimal(row["living_estimate"]),
        horizon_years=as_int(row["horizon_years"]),
        target_income=as_optional_decimal(row["target_income"]),
        return_low=as_decimal(row["return_low"]),
        return_mid=as_decimal(row["return_mid"]),
        return_high=as_decimal(row["return_high"]),
    )


def _to_row(settings: InvestSettings) -> Row:
    return {
        "id": _ROW_ID,
        "safety_mode": settings.safety_mode.value,
        "safety_months": str(settings.safety_months),
        "safety_fixed": str(settings.safety_fixed),
        "safety_refill_cap": str(settings.safety_refill_cap),
        "invest_min": str(settings.invest_min),
        "invest_max": str(settings.invest_max),
        "pea_share": str(settings.pea_share),
        "living_estimate": None if settings.living_estimate is None else str(settings.living_estimate),
        "horizon_years": settings.horizon_years,
        "target_income": None if settings.target_income is None else str(settings.target_income),
        "return_low": str(settings.return_low),
        "return_mid": str(settings.return_mid),
        "return_high": str(settings.return_high),
    }


class InvestSettingsRepository:
    def load(self) -> InvestSettings:
        rows: list[Row] = supabase.table(_TABLE).select("*").eq("id", _ROW_ID).limit(1).execute().data
        return _to_settings(rows[0]) if rows else InvestSettings()

    def save(self, settings: InvestSettings) -> None:
        supabase.table(_TABLE).upsert(_to_row(settings)).execute()


invest_settings = InvestSettingsRepository()

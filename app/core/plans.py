"""Plans mensuels enregistrés : ce qui était proposé, puis ce qui a vraiment été viré (confirmé au point suivant)."""

from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from app.core.database import supabase
from app.core.plan import MonthlyPlan
from app.core.rows import JsonValue, Row, as_date, as_decimal

_TABLE = "monthly_plans"
_COLUMNS = "month, income, lines, actual"


@dataclass(frozen=True)
class PlanRecord:
    month: date  # mois clôturé par le point qui a produit ce plan
    income: Decimal
    lines: dict[str, Decimal]
    actual: dict[str, Decimal] | None  # None tant que les virements ne sont pas confirmés

    @property
    def confirmed(self) -> bool:
        return self.actual is not None

    def planned(self, key: str) -> Decimal:
        return self.lines.get(key, Decimal(0))


def plan_lines(plan: MonthlyPlan) -> dict[str, str]:
    """Photo du plan, telle qu'elle est stockée (montants en texte pour éviter les arrondis binaires)."""
    return {
        "charges": str(plan.charges),
        "provisions": str(plan.provisions),
        "living": str(plan.living),
        "safety": str(plan.safety),
        "pea": str(plan.pea),
        "cto": str(plan.cto),
        "pro": str(plan.pro),
        "free": str(plan.free),
        "savings": str(plan.savings),
    }


def _decimals(value: JsonValue) -> dict[str, Decimal]:
    if not isinstance(value, dict):
        raise TypeError(f"Objet attendu, reçu {value!r}")
    return {key: as_decimal(amount) for key, amount in value.items()}


def _to_record(row: Row) -> PlanRecord:
    actual = row["actual"]
    return PlanRecord(
        month=as_date(row["month"]),
        income=as_decimal(row["income"]),
        lines=_decimals(row["lines"]),
        actual=None if actual is None else _decimals(actual),
    )


class PlanRepository:
    def get(self, month: date) -> PlanRecord | None:
        rows: list[Row] = supabase.table(_TABLE).select(_COLUMNS).eq("month", month.isoformat()).limit(1).execute().data
        return _to_record(rows[0]) if rows else None

    def update_lines(self, month: date, lines: dict[str, str]) -> bool:
        """Remplace les lignes d'un plan (recalcul) sans toucher aux virements déjà confirmés."""
        rows: list[Row] = supabase.table(_TABLE).update({"lines": lines}).eq("month", month.isoformat()).execute().data
        return bool(rows)

    def latest(self) -> PlanRecord | None:
        rows: list[Row] = supabase.table(_TABLE).select(_COLUMNS).order("month", desc=True).limit(1).execute().data
        return _to_record(rows[0]) if rows else None


plans = PlanRepository()

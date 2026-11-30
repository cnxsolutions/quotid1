"""Investissements pro (Google Ads, outils, formation…) : un budget mensuel par ligne.

Le total alimente la ligne « pro » du plan mensuel ; ce qui est réellement dépensé se confirme au point suivant.
"""

from dataclasses import dataclass
from decimal import Decimal

from app.core.database import supabase
from app.core.models import ZERO, Change
from app.core.rows import Row, as_decimal, as_int, as_str
from app.core.tables import delete_by_id, name_exists

_TABLE = "pro_investments"
_COLUMNS = "id, name, monthly_budget"
_MAX_ROWS = 100


@dataclass(frozen=True)
class ProInvestment:
    id: int
    name: str
    amount: Decimal  # budget mensuel


def monthly_total(items: list[ProInvestment]) -> Decimal:
    return sum((item.amount for item in items), ZERO)


def _to_item(row: Row) -> ProInvestment:
    return ProInvestment(id=as_int(row["id"]), name=as_str(row["name"]), amount=as_decimal(row["monthly_budget"]))


class ProInvestmentRepository:
    def all(self) -> list[ProInvestment]:
        rows: list[Row] = supabase.table(_TABLE).select(_COLUMNS).order("name").limit(_MAX_ROWS).execute().data
        return [_to_item(row) for row in rows]

    def monthly_budget(self) -> Decimal:
        return monthly_total(self.all())

    def name_exists(self, name: str) -> bool:
        return name_exists(_TABLE, name)

    def create(self, name: str, amount: Decimal) -> ProInvestment:
        rows: list[Row] = supabase.table(_TABLE).insert({"name": name, "monthly_budget": str(amount)}).execute().data
        return _to_item(rows[0])

    def set_amount(self, item_id: int, amount: Decimal) -> Change | None:
        rows: list[Row] = supabase.table(_TABLE).select(_COLUMNS).eq("id", item_id).limit(1).execute().data
        if not rows:
            return None
        current = _to_item(rows[0])
        updated: list[Row] = (
            supabase.table(_TABLE).update({"monthly_budget": str(amount)}).eq("id", item_id).execute().data
        )
        return Change(name=current.name, before=current.amount, after=amount) if updated else None

    def delete(self, item_id: int) -> bool:
        return delete_by_id(_TABLE, item_id)


pro_investments = ProInvestmentRepository()

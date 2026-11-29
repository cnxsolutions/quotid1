"""Catégories des charges et des revenus (Personnelle, Professionnelle, Autre… et les tiennes)."""

from dataclasses import dataclass
from enum import Enum

from app.core.database import supabase
from app.core.rows import Row, as_int, as_str

_TABLE = "categories"
_MAX_ROWS = 50


class CategoryScope(str, Enum):
    CHARGE = "charge"
    INCOME = "revenu"


PROFESSIONAL = "Professionnelle"


@dataclass(frozen=True)
class Category:
    id: int
    name: str


class CategoryRepository:
    def __init__(self, scope: CategoryScope) -> None:
        self._scope = scope

    def all(self) -> list[Category]:
        rows: list[Row] = (
            supabase.table(_TABLE)
            .select("id, name")
            .eq("scope", self._scope.value)
            .order("id")
            .limit(_MAX_ROWS)
            .execute()
            .data
        )
        return [Category(id=as_int(row["id"]), name=as_str(row["name"])) for row in rows]

    def name_exists(self, name: str) -> bool:
        rows: list[Row] = (
            supabase.table(_TABLE).select("id").eq("scope", self._scope.value).eq("name", name).limit(1).execute().data
        )
        return bool(rows)

    def create(self, name: str) -> Category:
        rows: list[Row] = supabase.table(_TABLE).insert({"scope": self._scope.value, "name": name}).execute().data
        return Category(id=as_int(rows[0]["id"]), name=as_str(rows[0]["name"]))


charge_categories = CategoryRepository(CategoryScope.CHARGE)
income_categories = CategoryRepository(CategoryScope.INCOME)

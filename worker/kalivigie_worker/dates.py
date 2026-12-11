"""Date de référence d'un article : une seule définition, en SQL et en Python.

La date de publication est retenue si elle est plausible. Absente, antérieure à `DATE_MIN` ou
postérieure de plus d'un jour à la collecte (flux déréglé), elle est remplacée par la date de
collecte. Le résultat est plafonné à maintenant.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

__all__ = ["DATE_MIN", "DATE_REF_SQL", "date_ref", "date_ref_sql"]

DATE_MIN = "2000-01-01"  # une date de publication antérieure est une erreur de flux
_DATE_MIN = datetime.fromisoformat(DATE_MIN).replace(tzinfo=UTC)
_TOLERANCE = timedelta(days=1)


def date_ref_sql(alias: str = "") -> str:
    """Expression SQL de la date de référence ; `alias` qualifie les colonnes de `articles`."""
    p = f"{alias}." if alias else ""
    return (
        f"least(case when {p}publie_le >= '{DATE_MIN}'"
        f" and {p}publie_le <= {p}collecte_le + interval '1 day'"
        f" then {p}publie_le else {p}collecte_le end, now())"
    )


DATE_REF_SQL = date_ref_sql()  # colonnes non qualifiées (sous-requête sur `articles`)


def date_ref(
    publie_le: datetime | None, collecte_le: datetime, maintenant: datetime | None = None
) -> datetime:
    """Version Python de `DATE_REF_SQL` (datetimes avec fuseau)."""
    plausible = (
        publie_le is not None and publie_le >= _DATE_MIN and publie_le <= collecte_le + _TOLERANCE
    )
    return min(publie_le if plausible else collecte_le, maintenant or datetime.now(UTC))

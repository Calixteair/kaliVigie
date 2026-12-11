from datetime import UTC, datetime, timedelta

import psycopg

from kalivigie_worker.dates import DATE_REF_SQL, date_ref, date_ref_sql

COLLECTE = datetime(2026, 12, 10, 12, tzinfo=UTC)
MAINTENANT = datetime(2026, 12, 11, tzinfo=UTC)


def test_publication_plausible_retenue() -> None:
    pub = COLLECTE - timedelta(days=3)
    assert date_ref(pub, COLLECTE, MAINTENANT) == pub


def test_publication_absente_ou_ancienne_remplacee() -> None:
    assert date_ref(None, COLLECTE, MAINTENANT) == COLLECTE
    assert date_ref(datetime(1999, 12, 31, tzinfo=UTC), COLLECTE, MAINTENANT) == COLLECTE


def test_publication_dans_le_futur_remplacee() -> None:
    assert date_ref(COLLECTE + timedelta(days=2), COLLECTE, MAINTENANT) == COLLECTE
    proche = COLLECTE + timedelta(hours=10)
    assert date_ref(proche, COLLECTE, MAINTENANT) == proche


def test_plafonnee_a_maintenant() -> None:
    assert date_ref(None, MAINTENANT + timedelta(hours=1), MAINTENANT) == MAINTENANT


def test_sql_qualifie() -> None:
    assert "a.publie_le" in date_ref_sql("a") and "a.publie_le" not in DATE_REF_SQL


def test_sql_equivalent_au_python(db: psycopg.Connection) -> None:
    cas = [None, COLLECTE - timedelta(days=3), datetime(1999, 1, 1, tzinfo=UTC)]
    cas += [COLLECTE + timedelta(days=2), COLLECTE + timedelta(hours=10)]
    for pub in cas:
        row = db.execute(
            f"select {DATE_REF_SQL} from (select %s::timestamptz as publie_le,"  # noqa: S608
            " %s::timestamptz as collecte_le) t",
            (pub, COLLECTE),
        ).fetchone()
        assert row[0] == date_ref(pub, COLLECTE)

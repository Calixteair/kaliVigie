from pathlib import Path

import psycopg
import pytest

from kalivigie_worker import inventaire as inv
from kalivigie_worker.config import Config
from kalivigie_worker.criticite import (
    GROUPE_HIBP,
    RAISON_REVENDICATION,
    ConfirmationFuite,
    motif_confirmation,
    urgent_fuite,
)
from kalivigie_worker.fiabilite import evaluer
from kalivigie_worker.packs import load_packs

CONFIG = Config(database_url="postgresql://x/y", migrations_dir=Path("."))
PACKS = Path(__file__).resolve().parents[2] / "packs"


def test_pack_fuites_du_depot() -> None:
    pack = next(p for p in load_packs(PACKS) if p.id == "fuites")
    assert pack.fenetre_jours == 30
    hibp = next(s for s in pack.sources if s.groupe == GROUPE_HIBP)
    assert (hibp.niveau, hibp.primaire, hibp.connecteur) == ("reference", True, "hibp")
    assert hibp.url == "https://haveibeenpwned.com/api/v3/breaches"
    assert sum(1 for s in pack.sources if s.connecteur) == 1
    for s in pack.sources:
        if s.niveau == "communaute":
            assert not s.primaire
    assert len(pack.entites["liste"]) >= 40


@pytest.mark.parametrize(
    ("conf", "motif"),
    [
        (ConfirmationFuite(True, 1, "rouge"), "Have I Been Pwned"),
        (ConfirmationFuite(False, 2, "rouge"), "2 sources indépendantes"),
        (ConfirmationFuite(False, 1, "orange"), "fiabilité orange"),
        (ConfirmationFuite(False, 1, "rouge"), None),
    ],
)
def test_motif_confirmation(conf: ConfirmationFuite, motif: str | None) -> None:
    assert motif_confirmation(conf) == motif


@pytest.mark.parametrize(
    ("concerne", "confirmee", "attendu"),
    [(True, True, True), (True, False, False), (False, True, False), (False, False, False)],
)
def test_urgence_des_fuites(concerne: bool, confirmee: bool, attendu: bool) -> None:
    assert urgent_fuite(concerne, confirmee) is attendu


def _fuite(db: psycopg.Connection, titre: str, sources: list[tuple[str, str, str | None]]) -> int:
    """Sujet du domaine fuites ; chaque source est (url, niveau, groupe)."""
    sid = db.execute(
        "insert into sujets (titre, domaines) values ('S', '{fuites}') returning id"
    ).fetchone()[0]
    for i, (url, niveau, groupe) in enumerate(sources):
        src = db.execute(
            "insert into sources (url, nom, niveau, primaire, groupe)"
            " values (%s, %s, %s::niveau_source, false, %s)"
            " on conflict (url) do update set nom = excluded.nom returning id",
            (url, f"s{i}", niveau, groupe),
        ).fetchone()[0]
        aid = db.execute(
            "insert into articles (source_id, url, titre, empreinte)"
            " values (%s, %s, %s, 'e') returning id",
            (src, f"{url}/{sid}", titre),
        ).fetchone()[0]
        db.execute(
            "insert into sujet_articles (sujet_id, article_id, apporte, urgent)"
            " values (%s, %s, true, true)",
            (sid, aid),
        )
    return sid


def _lire(db: psycopg.Connection, sid: int):
    return db.execute(
        "select criticite, concerne, urgent_criticite, criticite_raisons, importance"
        " from sujets where id = %s",
        (sid,),
    ).fetchone()


HIBP = ("https://feeds.feedburner.com/HaveIBeenPwnedLatestBreaches", "reference", GROUPE_HIBP)
CLAIM = ("https://www.ransomware.live/rss.xml", "communaute", None)
MEDIA = ("https://databreaches.net/feed/", "media", None)


def test_evaluation_en_base(db: psycopg.Connection) -> None:
    inv.ajouter(db, "Free Mobile", ["Free"])
    confirmee = _fuite(db, "Fuite Free : 19 millions de comptes", [HIBP])
    revendiquee = _fuite(db, "Free Mobile revendiqué par un groupe", [CLAIM])
    ailleurs = _fuite(db, "Fuite Autre Service", [HIBP])
    deux = _fuite(db, "Free Mobile : fuite signalée", [CLAIM, MEDIA])
    assert evaluer(db, [], CONFIG).evalues == 4

    niveau, concerne, urgent, raisons, importance = _lire(db, confirmee)
    assert (niveau, concerne, urgent) == (None, True, True)
    assert raisons == [
        "Te concerne : Free Mobile (ton inventaire)",
        "Fuite confirmée (Have I Been Pwned)",
    ]
    assert importance == pytest.approx(0.3)  # 0,1 pour une source + 0,2 d urgence

    _, concerne, urgent, raisons, importance = _lire(db, revendiquee)
    assert (concerne, urgent) == (True, False)  # visible, marquée, pas urgente
    assert raisons[-1] == RAISON_REVENDICATION
    assert importance == pytest.approx(0.1)  # l'urgence LLM ne compte pas

    _, concerne, urgent, raisons, _ = _lire(db, ailleurs)
    assert (concerne, urgent) == (False, False)
    assert raisons == ["Fuite confirmée (Have I Been Pwned)"]

    assert _lire(db, deux)[2] is True  # 2 sources indépendantes


def test_inventaire_reevalue_les_fuites(db: psycopg.Connection) -> None:
    sid = _fuite(db, "Fuite Free Mobile", [HIBP])
    evaluer(db, [], CONFIG)
    assert _lire(db, sid)[1:3] == (False, False)
    inv.ajouter(db, "Free Mobile")
    assert evaluer(db, [], CONFIG).evalues == 1
    assert _lire(db, sid)[1:3] == (True, True)

from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import psycopg

from kalivigie_worker.config import Config
from kalivigie_worker.evolution import suivre
from kalivigie_worker.llm import LlmDesactive, LlmError

CONFIG = Config(database_url="postgresql://x/y", migrations_dir=Path("."))
DEBUT = datetime(2026, 12, 1, tzinfo=UTC)


class FauxClient:
    """Rejoue des réponses du tri ; une exception est levée telle quelle."""

    def __init__(self, *reponses: dict[str, Any] | Exception) -> None:
        self.reponses = list(reponses)
        self.messages: list[str] = []
        self.ferme = False

    def appeler_json(self, appel: Any, messages: list[dict[str, str]], valider: Any) -> Any:
        self.messages.append(messages[1]["content"])
        reponse = self.reponses.pop(0)
        if isinstance(reponse, Exception):
            raise reponse
        return valider(reponse)


def tri(apporte: bool, quoi: str = "un fait", urgent: bool = False) -> dict[str, Any]:
    return {"apporte": apporte, "quoi": quoi, "urgent": urgent}


def _source(
    db: psycopg.Connection, url: str, connecteur: str | None = None, niveau: str = "media"
) -> int:
    row = db.execute(
        "insert into sources (url, nom, niveau, type, connecteur)"
        " values (%s, %s, %s::niveau_source, %s::type_source, %s) returning id",
        (url, url, niveau, "connecteur" if connecteur else "rss", connecteur),
    ).fetchone()
    return row[0]


def _sujet(
    db: psycopg.Connection,
    articles: list[tuple[int, str]],
    decalage: int = 0,
    etat: str = "actif",
) -> tuple[int, list[int]]:
    """Sujet avec des articles (source, titre) rattachés, un jour d'écart, non jugés."""
    sid = db.execute(
        "insert into sujets (titre, etat) values ('Sujet', %s::etat_sujet) returning id", (etat,)
    ).fetchone()[0]
    ids = []
    for i, (source_id, titre) in enumerate(articles):
        aid = db.execute(
            "insert into articles (source_id, url, titre, contenu, empreinte, publie_le)"
            " values (%s, %s, %s, 'contenu', 'e', %s) returning id",
            (
                source_id,
                f"https://x.example/{sid}/{i}",
                titre,
                DEBUT + timedelta(days=decalage + i),
            ),
        ).fetchone()[0]
        db.execute("insert into sujet_articles (sujet_id, article_id) values (%s, %s)", (sid, aid))
        ids.append(aid)
    return sid, ids


def _etat(db: psycopg.Connection, sid: int) -> list[tuple[bool | None, str, bool]]:
    return db.execute(
        "select sa.apporte, sa.apport, sa.urgent from sujet_articles sa"
        " join articles a on a.id = sa.article_id where sa.sujet_id = %s order by a.publie_le",
        (sid,),
    ).fetchall()


def test_premier_article_sans_llm(db: psycopg.Connection) -> None:
    sid, _ = _sujet(db, [(_source(db, "https://a.example/f"), "T1")])
    client = FauxClient()
    rapport = suivre(db, client, CONFIG, 10)
    assert (rapport.nouveaux, rapport.tries) == (1, 0) and client.messages == []
    assert _etat(db, sid) == [(True, "nouveau sujet", False)]
    ev = db.execute("select type, description from evenements_sujet where sujet_id = %s", (sid,))
    assert ev.fetchall() == [("nouveau", "nouveau sujet")]
    date = db.execute("select dernier_nouveau_le from sujets where id = %s", (sid,)).fetchone()[0]
    assert date == DEBUT


def test_tri_nouveau_et_redite(db: psycopg.Connection) -> None:
    s = _source(db, "https://a.example/f")
    sid, ids = _sujet(db, [(s, "T1"), (s, "T2"), (s, "T3")])
    client = FauxClient(tri(True, "correctif publié"), tri(False, "", urgent=True))
    rapport = suivre(db, client, CONFIG, 10)
    assert (rapport.nouveaux, rapport.redites, rapport.tries, rapport.urgents) == (2, 1, 2, 0)
    assert _etat(db, sid) == [
        (True, "nouveau sujet", False),
        (True, "correctif publié", False),
        (False, "", False),  # urgent refusé sans apporte
    ]
    assert "Article du sujet : T1" in client.messages[0]
    assert "Article du sujet : T2" in client.messages[1]
    evenements = db.execute(
        "select description, article_id from evenements_sujet where sujet_id = %s order by id",
        (sid,),
    ).fetchall()
    assert evenements == [("nouveau sujet", ids[0]), ("correctif publié", ids[1])]
    date = db.execute("select dernier_nouveau_le from sujets where id = %s", (sid,)).fetchone()[0]
    assert date == DEBUT + timedelta(days=1)


def test_resume_du_sujet_prefere_aux_titres(db: psycopg.Connection) -> None:
    s = _source(db, "https://a.example/f")
    sid, _ = _sujet(db, [(s, "T1"), (s, "T2")])
    db.execute(
        'update sujets set resume = \'[{"phrase": "Le résumé existant."}]\' where id = %s', (sid,)
    )
    db.execute(
        "update sujet_articles set apporte = true where article_id = (select min(id) from articles)"
    )
    client = FauxClient(tri(False))
    suivre(db, client, CONFIG, 10)
    assert "Résumé : Le résumé existant." in client.messages[0]
    assert "Article du sujet" not in client.messages[0]


def test_cinq_titres_precedents_au_plus(db: psycopg.Connection) -> None:
    s = _source(db, "https://a.example/f")
    _sujet(db, [(s, f"T{i}") for i in range(8)])
    client = FauxClient(*[tri(False)] * 7)
    suivre(db, client, CONFIG, 10)
    dernier = client.messages[-1]
    assert "Article du sujet : T2" in dernier and "Article du sujet : T1" not in dernier


def test_kev_sans_tri_et_non_urgent_d_office(db: psycopg.Connection) -> None:
    kev = _source(db, "https://kev.example/k", "cisa_kev")
    sid, _ = _sujet(db, [(kev, "CVE-1 exploitée"), (kev, "CVE-1 ajoutée")])
    client = FauxClient()
    rapport = suivre(db, client, CONFIG, 10)
    assert (rapport.urgents, rapport.tries, client.messages) == (0, 0, [])
    assert _etat(db, sid) == [
        (True, "nouveau sujet", False),
        (True, "ajout au catalogue KEV", False),
    ]


def test_urgent_du_llm_non_corrobore_retire(db: psycopg.Connection) -> None:
    s = _source(db, "https://a.example/f")
    sid, _ = _sujet(db, [(s, "T1"), (s, "T2")])
    rapport = suivre(db, FauxClient(tri(True, "exploitée", urgent=True)), CONFIG, 10)
    assert _etat(db, sid)[1] == (True, "exploitée", False) and rapport.urgents == 0


def test_urgent_du_llm_corrobore_par_source_officielle(db: psycopg.Connection) -> None:
    officiel = _source(db, "https://cert.example/f", niveau="officiel")
    sid, _ = _sujet(db, [(officiel, "T1"), (officiel, "T2")])
    suivre(db, FauxClient(tri(True, "exploitée", urgent=True)), CONFIG, 10)
    assert _etat(db, sid)[1] == (True, "exploitée", True)


def test_urgent_du_llm_corrobore_par_deux_sources(db: psycopg.Connection) -> None:
    a, b = _source(db, "https://a.example/f"), _source(db, "https://b.example/f")
    sid, _ = _sujet(db, [(a, "T1"), (b, "T2")])
    suivre(db, FauxClient(tri(True, "exploitée", urgent=True)), CONFIG, 10)
    assert _etat(db, sid)[1][2] is True


def test_repli_sans_llm_puis_reprise(db: psycopg.Connection) -> None:
    s = _source(db, "https://a.example/f")
    sid, _ = _sujet(db, [(s, "T1"), (s, "T2"), (s, "T3")])
    rapport = suivre(db, FauxClient(LlmDesactive("pas de clé")), CONFIG, 10)
    assert (rapport.replis, rapport.nouveaux, rapport.erreurs) == (2, 1, 0)
    assert [e[0] for e in _etat(db, sid)] == [True, None, None]
    suivre(db, FauxClient(tri(True), tri(False)), CONFIG, 10)
    assert [e[0] for e in _etat(db, sid)] == [True, True, False]


def test_erreur_isolee_n_arrete_pas_le_sujet(db: psycopg.Connection) -> None:
    s = _source(db, "https://a.example/f")
    sid, _ = _sujet(db, [(s, "T1"), (s, "T2"), (s, "T3")])
    rapport = suivre(db, FauxClient(LlmError("json"), tri(True)), CONFIG, 10)
    assert rapport.replis == 1
    assert [e[0] for e in _etat(db, sid)] == [True, None, True]
    assert db.execute("select tri_echecs from sujet_articles order by article_id").fetchall() == [
        (0,),
        (1,),
        (0,),
    ]


def test_troisieme_echec_ecarte_l_article(db: psycopg.Connection) -> None:
    s = _source(db, "https://a.example/f")
    sid, _ = _sujet(db, [(s, "T1"), (s, "T2")])
    for _ in range(2):
        suivre(db, FauxClient(LlmError("json")), CONFIG, 10)
    assert _etat(db, sid)[1][0] is None
    rapport = suivre(db, FauxClient(LlmError("json")), CONFIG, 10)
    assert (rapport.abandons, rapport.replis, rapport.sortis) == (1, 0, 1)
    assert _etat(db, sid)[1] == (False, "tri impossible", False)
    assert suivre(db, FauxClient(), CONFIG, 10).sortis == 0


def test_llm_indisponible_ne_bloque_pas_le_reste(db: psycopg.Connection) -> None:
    s = _source(db, "https://a.example/f")
    kev = _source(db, "https://kev.example/k", "cisa_kev")
    premier, _ = _sujet(db, [(s, "A1"), (s, "A2")], decalage=10)
    autre, _ = _sujet(db, [(s, "B1"), (s, "B2")])
    urgent, _ = _sujet(db, [(kev, "K1"), (kev, "K2"), (s, "K3")], decalage=-5)
    rapport = suivre(db, FauxClient(LlmDesactive("pas de clé")), CONFIG, 10)
    assert [e[0] for e in _etat(db, premier)] == [True, None]
    assert [e[0] for e in _etat(db, autre)] == [True, None]
    assert [e[0] for e in _etat(db, urgent)] == [True, True, None]
    assert (rapport.replis, rapport.nouveaux, rapport.urgents) == (3, 4, 0)


def test_sujet_dormant_solde_sans_llm(db: psycopg.Connection) -> None:
    s = _source(db, "https://a.example/f")
    sid, _ = _sujet(db, [(s, "T1"), (s, "T2")], etat="dormant")
    client = FauxClient()
    rapport = suivre(db, client, CONFIG, 10)
    assert (rapport.dormants, client.messages) == (2, [])
    assert _etat(db, sid) == [(False, "sujet dormant", False)] * 2
    assert db.execute("select count(*) from evenements_sujet").fetchone()[0] == 0


def test_sujets_recents_d_abord_et_limite_en_articles(db: psycopg.Connection) -> None:
    s = _source(db, "https://a.example/f")
    ancien, _ = _sujet(db, [(s, "A1")])
    recent, _ = _sujet(db, [(s, "R1"), (s, "R2"), (s, "R3")], decalage=20)
    rapport = suivre(db, FauxClient(tri(False)), CONFIG, 2)
    assert (rapport.nouveaux, rapport.redites) == (1, 1)
    assert [e[0] for e in _etat(db, recent)] == [True, False, None]
    assert _etat(db, ancien) == [(None, "", False)]


def test_arret_teste_entre_deux_articles(db: psycopg.Connection) -> None:
    s = _source(db, "https://a.example/f")
    sid, _ = _sujet(db, [(s, "T1"), (s, "T2"), (s, "T3")])
    appels = iter([False, False, True])
    rapport = suivre(db, FauxClient(tri(True)), CONFIG, 10, lambda: next(appels, True))
    assert rapport.nouveaux == 1
    assert [e[0] for e in _etat(db, sid)] == [True, None, None]


def test_date_de_reference_bornee(db: psycopg.Connection) -> None:
    s = _source(db, "https://a.example/f")
    sid, ids = _sujet(db, [(s, "T1")])
    db.execute(
        "update articles set publie_le = now() + interval '30 days' where id = %s", (ids[0],)
    )
    suivre(db, FauxClient(), CONFIG, 10)
    date = db.execute("select dernier_nouveau_le from sujets where id = %s", (sid,)).fetchone()[0]
    assert date <= datetime.now(UTC)


def test_idempotence(db: psycopg.Connection) -> None:
    s = _source(db, "https://a.example/f")
    sid, _ = _sujet(db, [(s, "T1"), (s, "T2")])
    suivre(db, FauxClient(tri(True)), CONFIG, 10)
    avant = _etat(db, sid)
    client = FauxClient()
    rapport = suivre(db, client, CONFIG, 10)
    assert rapport == type(rapport)() and client.messages == []
    assert _etat(db, sid) == avant
    n = db.execute("select count(*) from evenements_sujet").fetchone()[0]
    assert n == 2

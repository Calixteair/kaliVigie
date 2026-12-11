import os
import threading
from pathlib import Path
from typing import Any

import psycopg
import pytest

from kalivigie_worker import intelligence
from kalivigie_worker.config import Config
from kalivigie_worker.db import connect
from kalivigie_worker.evolution import RapportEvolution
from kalivigie_worker.fiabilite import RapportEvaluation
from kalivigie_worker.intelligence import LOCK_INTELLIGENCE, passer
from kalivigie_worker.relecture import RapportRelecture
from kalivigie_worker.sujets import LOCK_ANALYSE
from kalivigie_worker.synthese import RapportSynthese

CONFIG = Config(database_url="x", migrations_dir=Path("."), openrouter_api_key="cle-" + "test")


class Trace:
    """Doublures des cinq étapes : trace l'ordre et rend un lot utile puis un lot vide."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self.appels: list[tuple[str, int]] = []
        self.clients: list[Any] = []
        self.sur_appel: dict[str, Any] = {}
        self.lots: dict[str, int] = {}
        for nom, attribut, rapport in (
            ("evolution", "suivre", lambda: RapportEvolution(nouveaux=1)),
            ("evaluation", "evaluer", lambda: RapportEvaluation(evalues=1)),
            ("synthese", "synthetiser", lambda: RapportSynthese(resumes=1)),
            ("relecture", "relire", lambda: RapportRelecture(relus=1)),
        ):
            monkeypatch.setattr(intelligence, attribut, self._faux(nom, rapport))

    def _faux(self, nom: str, rapport: Any) -> Any:
        def faux(*args: Any) -> Any:
            if nom in ("evolution", "synthese", "relecture"):
                self.clients.append(args[1] if nom != "evaluation" else None)
            limite = args[4 if nom in ("synthese", "relecture") else 3]
            numero = self.lots.get(nom, 0)
            self.lots[nom] = numero + 1
            self.appels.append((nom, limite))
            if rappel := self.sur_appel.get(nom):
                rappel()
            utile = numero % 2 == 0 if nom == "evaluation" else numero == 0
            return rapport() if utile else type(rapport())()

        return faux


def noms(trace: Trace) -> list[str]:
    return [nom for nom, _ in trace.appels]


def test_ordre_des_etapes_et_reevaluation(
    db: psycopg.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    trace = Trace(monkeypatch)
    rapport = passer(db, CONFIG, [], journal=db)
    ordre = [n for i, n in enumerate(noms(trace)) if i == 0 or n != noms(trace)[i - 1]]
    assert ordre == ["evolution", "evaluation", "synthese", "evaluation", "relecture"]
    assert rapport.evolution.nouveaux == 1 and rapport.synthese.resumes == 1
    assert rapport.evaluation.evalues == 1 and rapport.reevaluation.evalues == 1
    assert rapport.relecture.relus == 1
    assert not (rapport.ignore or rapport.interrompu or rapport.erreurs)


def test_un_seul_client_ferme_a_la_fin(
    db: psycopg.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    trace = Trace(monkeypatch)
    fermetures: list[bool] = []
    vrai_close = intelligence.LlmClient.close
    monkeypatch.setattr(
        intelligence.LlmClient, "close", lambda self: (fermetures.append(True), vrai_close(self))
    )
    passer(db, CONFIG, [], journal=db)
    clients = [c for c in trace.clients if c is not None]
    assert len({id(c) for c in clients}) == 1 and isinstance(clients[0], intelligence.LlmClient)
    assert fermetures == [True]


def test_limite_bornee_par_etape(db: psycopg.Connection, monkeypatch: pytest.MonkeyPatch) -> None:
    trace = Trace(monkeypatch)
    passer(db, CONFIG, [], journal=db, limite=1)
    assert all(limite == 1 for _, limite in trace.appels)


def test_verrou_distinct_de_l_analyse(
    db: psycopg.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert LOCK_INTELLIGENCE != LOCK_ANALYSE
    trace = Trace(monkeypatch)
    autre = connect(os.environ["DATABASE_URL"])
    try:
        autre.execute("select pg_advisory_lock(%s)", (LOCK_ANALYSE,))  # l'analyse tourne
        assert not passer(db, CONFIG, [], journal=db).ignore
        autre.execute("select pg_advisory_unlock(%s)", (LOCK_ANALYSE,))
        autre.execute("select pg_advisory_lock(%s)", (LOCK_INTELLIGENCE,))
        rapport = passer(db, CONFIG, [], journal=db)
        assert rapport.ignore
        n = len(trace.appels)
        assert n > 0 and passer(db, CONFIG, [], journal=db).ignore
        assert len(trace.appels) == n
        autre.execute("select pg_advisory_unlock(%s)", (LOCK_INTELLIGENCE,))
    finally:
        autre.close()
    assert not passer(db, CONFIG, [], journal=db).ignore  # verrou relâché


def test_verrou_relache_apres_erreur(
    db: psycopg.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    def casse(*_a: Any) -> None:
        raise RuntimeError("bug")

    monkeypatch.setattr(intelligence, "suivre", casse)
    with pytest.raises(RuntimeError):
        passer(db, CONFIG, [], journal=db)
    with intelligence.verrou(db) as obtenu:
        assert obtenu


def test_arret_entre_les_etapes(db: psycopg.Connection, monkeypatch: pytest.MonkeyPatch) -> None:
    trace = Trace(monkeypatch)
    arret = threading.Event()
    trace.sur_appel["evaluation"] = arret.set
    rapport = passer(db, CONFIG, [], arret.is_set, journal=db)
    assert set(noms(trace)) == {"evolution", "evaluation"}
    assert rapport.interrompu


def test_arret_avant_tout(db: psycopg.Connection, monkeypatch: pytest.MonkeyPatch) -> None:
    trace = Trace(monkeypatch)
    rapport = passer(db, CONFIG, [], lambda: True, journal=db)
    assert trace.appels == [] and rapport.interrompu


def test_budget_de_temps_epuise(db: psycopg.Connection, monkeypatch: pytest.MonkeyPatch) -> None:
    trace = Trace(monkeypatch)
    config = Config("x", Path("."), intelligence_budget_s=-1.0)
    rapport = passer(db, config, [], journal=db)
    assert trace.appels == [] and rapport.interrompu


def test_erreur_d_etape_n_arrete_pas_les_suivantes(
    db: psycopg.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    trace = Trace(monkeypatch)

    def casse(*_a: Any) -> None:
        raise psycopg.OperationalError("coupure")

    trace.sur_appel["synthese"] = casse
    rapport = passer(db, CONFIG, [], journal=db)
    assert rapport.erreurs == 1 and "relecture" in noms(trace)


def test_client_ferme_les_etapes_sans_llm_continuent(
    db: psycopg.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Sans clé, le vrai client est inactif : synthèse et relecture se replient, le reste passe."""
    monkeypatch.undo()
    config = Config("x", Path("."), openrouter_api_key=None)
    rapport = passer(db, config, [], journal=db)
    assert rapport.synthese == RapportSynthese() and rapport.relecture == RapportRelecture()
    assert not rapport.erreurs


def test_integration_reelle_de_bout_en_bout(db: psycopg.Connection) -> None:
    db.execute("insert into packs (id, nom, definition) values ('cyber', 'c', '{}')")
    db.execute("insert into sources (url, nom, niveau) values ('https://s/1', 'S', 'officiel')")
    sid = db.execute(
        "insert into sujets (titre, domaines) values ('T', '{cyber}') returning id"
    ).fetchone()[0]  # type: ignore[index]
    aid = db.execute(
        "insert into articles (source_id, url, titre, contenu, empreinte) "
        "values (1, 'https://x/1', 'T', 'texte', 'e') returning id"
    ).fetchone()[0]  # type: ignore[index]
    db.execute("insert into sujet_articles (sujet_id, article_id) values (%s, %s)", (sid, aid))
    config = Config("x", Path("."), openrouter_api_key=None)
    rapport = passer(db, config, [], journal=db)
    assert rapport.evolution.nouveaux == 1 and rapport.evaluation.evalues == 1
    row = db.execute("select fiabilite, evalue_le is not null from sujets").fetchone()
    assert row == ("orange", True)

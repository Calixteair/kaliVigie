import json
import logging
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import httpx
import psycopg
import pytest

from kalivigie_worker import migrations
from kalivigie_worker.llm import (
    MAX_CONTENU,
    MAX_CORPS,
    Appel,
    BudgetDepasse,
    JsonInvalide,
    LlmClient,
    LlmDesactive,
    LlmError,
)

MIGRATIONS = Path(__file__).resolve().parents[2] / "db" / "migrations"
CLE = "sk-or-secret-123"  # noqa: S105
APPEL = Appel("test", "m/modele", article_id=None)
MESSAGES = [{"role": "user", "content": "bonjour"}]


@pytest.fixture
def db(conn: psycopg.Connection) -> Iterator[psycopg.Connection]:
    schema = conn.execute("select current_schema()").fetchone()[0]  # type: ignore[index]
    conn.execute("create extension if not exists vector schema public")
    conn.execute(f"set search_path = {schema}, public")
    migrations.migrate(conn, MIGRATIONS)
    yield conn


def reponse(contenu: str, cout: float | None = 0.0002) -> dict[str, Any]:
    usage: dict[str, Any] = {"prompt_tokens": 100, "completion_tokens": 10}
    if cout is not None:
        usage["cost"] = cout
    return {"choices": [{"message": {"content": contenu}}], "usage": usage}


class Serveur:
    """Réponses successives (dict JSON, code HTTP, `httpx.Response` ou exception à lever)."""

    def __init__(self, *reponses: dict[str, Any] | int | httpx.Response | Exception) -> None:
        self.reponses = list(reponses)
        self.requetes: list[httpx.Request] = []

    def __call__(self, requete: httpx.Request) -> httpx.Response:
        self.requetes.append(requete)
        suivante = self.reponses.pop(0)
        if isinstance(suivante, Exception):
            raise suivante
        if isinstance(suivante, httpx.Response):
            return suivante
        if isinstance(suivante, int):
            return httpx.Response(suivante, json={"error": {"message": "pas content"}})
        return httpx.Response(200, json=suivante)


def client(
    db: psycopg.Connection,
    serveur: Serveur,
    cle: str | None = CLE,
    budget: float = 10.0,
    pauses: list[float] | None = None,
) -> LlmClient:
    http = httpx.Client(transport=httpx.MockTransport(serveur))
    attentes = [] if pauses is None else pauses
    return LlmClient(db, cle, budget, http, sleep=attentes.append)


def valider_ok(donnees: Any) -> int:
    if not isinstance(donnees, dict) or not isinstance(donnees.get("n"), int):
        raise ValueError("n attendu")
    return donnees["n"]


def appels(db: psycopg.Connection) -> list[tuple]:
    return db.execute(
        "select tache, modele, tokens_entree, tokens_sortie, cout_usd, statut, erreur "
        "from llm_calls order by id"
    ).fetchall()


def test_appel_valide_et_journalise(db: psycopg.Connection) -> None:
    art = db.execute(
        "insert into sources (url, nom, niveau) values ('https://s.example/f', 'S', 'media') "
        "returning id"
    ).fetchone()[0]  # type: ignore[index]
    aid = db.execute(
        "insert into articles (source_id, url, titre, contenu, empreinte) "
        "values (%s, 'https://x.example/a', 't', '', 'e') returning id",
        (art,),
    ).fetchone()[0]  # type: ignore[index]
    serveur = Serveur(reponse('{"n": 3}'))
    n = client(db, serveur).appeler_json(Appel("juge", "m/x", article_id=aid), MESSAGES, valider_ok)
    assert n == 3
    ligne = db.execute(
        "select tache, modele, tokens_entree, tokens_sortie, cout_usd, statut, article_id, "
        "latence_ms >= 0 from llm_calls"
    ).fetchone()
    assert float(ligne[4]) == pytest.approx(0.0002)
    assert ligne[:4] + ligne[5:] == ("juge", "m/x", 100, 10, "ok", aid, True)


def test_requete_openrouter(db: psycopg.Connection) -> None:
    serveur = Serveur(reponse('{"n": 1}'))
    client(db, serveur).appeler_json(APPEL, MESSAGES, valider_ok)
    requete = serveur.requetes[0]
    corps = json.loads(requete.content)
    assert corps["provider"] == {"data_collection": "deny"}
    assert corps["response_format"] == {"type": "json_object"}
    assert corps["model"] == "m/modele"
    assert requete.headers["authorization"] == f"Bearer {CLE}"


def test_max_tokens_par_appel(db: psycopg.Connection) -> None:
    serveur = Serveur(reponse('{"n": 1}'), reponse('{"n": 1}'))
    client(db, serveur).appeler_json(APPEL, MESSAGES, valider_ok)
    long = Appel("resume", "m/modele", max_tokens=1500)
    client(db, serveur).appeler_json(long, MESSAGES, valider_ok)
    assert [json.loads(r.content)["max_tokens"] for r in serveur.requetes] == [200, 1500]


def test_raisonnement_coupe_sauf_demande(db: psycopg.Connection) -> None:
    serveur = Serveur(reponse('{"n": 1}'), reponse('{"n": 1}'))
    client(db, serveur).appeler_json(APPEL, MESSAGES, valider_ok)
    pense = Appel("t", "m/modele", raisonnement=True)
    client(db, serveur).appeler_json(pense, MESSAGES, valider_ok)
    corps = [json.loads(r.content) for r in serveur.requetes]
    assert corps[0]["reasoning"] == {"enabled": False}
    assert "reasoning" not in corps[1]


def refus_raisonnement() -> httpx.Response:
    msg = "Reasoning is mandatory for this endpoint and cannot be disabled."
    return httpx.Response(400, json={"error": {"message": msg}})


def test_repli_sans_raisonnement_memorise(db: psycopg.Connection) -> None:
    serveur = Serveur(refus_raisonnement(), reponse('{"n": 1}'), reponse('{"n": 2}'))
    c = client(db, serveur)
    assert c.appeler_json(APPEL, MESSAGES, valider_ok) == 1
    assert c.appeler_json(APPEL, MESSAGES, valider_ok) == 2
    corps = [json.loads(r.content) for r in serveur.requetes]
    assert ["reasoning" in x for x in corps] == [True, False, False]
    assert [a[5] for a in appels(db)] == ["ok", "ok"]  # le 400 n'est pas un échec journalisé
    assert c._echecs == 0 and not c.ferme


def test_repli_ne_compte_pas_dans_le_coupe_circuit(db: psycopg.Connection) -> None:
    serveur = Serveur(refus_raisonnement(), 500, 500, 500)
    c = client(db, serveur)
    with pytest.raises(LlmError):
        c.appeler_json(APPEL, MESSAGES, valider_ok)
    assert c._echecs == 1 and not c.ferme


def test_pas_de_repli_si_raisonnement_impose_ou_coupe(db: psycopg.Connection) -> None:
    for valeur in (True, False):
        serveur = Serveur(refus_raisonnement())
        appel = Appel("t", "m/modele", raisonnement=valeur)
        with pytest.raises(LlmError, match="HTTP 400"):
            client(db, serveur).appeler_json(appel, MESSAGES, valider_ok)
        assert len(serveur.requetes) == 1


def test_400_sans_rapport_avec_le_raisonnement(db: psycopg.Connection) -> None:
    serveur = Serveur(400)
    with pytest.raises(LlmError, match="HTTP 400"):
        client(db, serveur).appeler_json(APPEL, MESSAGES, valider_ok)
    assert len(serveur.requetes) == 1


@pytest.mark.parametrize("n", [0, -1, 4001])
def test_max_tokens_hors_bornes(n: int) -> None:
    with pytest.raises(ValueError, match="max_tokens"):
        Appel("t", "m/modele", max_tokens=n)


def test_cout_par_appel_et_cumul(db: psycopg.Connection) -> None:
    serveur = Serveur(
        reponse("pas du json", 0.001), reponse('{"n": 1}', 0.002), reponse('{"n": 1}')
    )
    c = client(db, serveur)
    c.appeler_json(APPEL, MESSAGES, valider_ok)
    assert c.dernier_cout == pytest.approx(0.003)  # relance comprise
    c.appeler_json(APPEL, MESSAGES, valider_ok)
    assert c.dernier_cout == pytest.approx(0.0002)
    assert c.cumul_usd == pytest.approx(0.0032)


def test_cout_d_un_appel_en_echec(db: psycopg.Connection) -> None:
    serveur = Serveur(reponse("x", 0.001), reponse("y", 0.002))
    c = client(db, serveur)
    with pytest.raises(JsonInvalide):
        c.appeler_json(APPEL, MESSAGES, valider_ok)
    assert c.dernier_cout == pytest.approx(0.003)


def test_json_invalide_puis_relance(db: psycopg.Connection) -> None:
    serveur = Serveur(reponse("pas du json"), reponse('```json\n{"n": 7}\n```'))
    assert client(db, serveur).appeler_json(APPEL, MESSAGES, valider_ok) == 7
    assert [a[5] for a in appels(db)] == ["json_invalide", "ok"]
    assert len(serveur.requetes) == 2


def test_json_invalide_deux_fois(db: psycopg.Connection) -> None:
    serveur = Serveur(reponse('{"x": 1}'), reponse("[]"), reponse('{"n": 1}'))
    with pytest.raises(JsonInvalide):
        client(db, serveur).appeler_json(APPEL, MESSAGES, valider_ok)
    assert len(serveur.requetes) == 2  # une seule relance
    assert [a[5] for a in appels(db)] == ["json_invalide", "json_invalide"]


def test_cout_estime_sans_prix_annonce(db: psycopg.Connection) -> None:
    client(db, Serveur(reponse('{"n": 1}', cout=None))).appeler_json(APPEL, MESSAGES, valider_ok)
    cout = float(appels(db)[0][4])
    assert cout == pytest.approx((100 * 1.0 + 10 * 3.0) / 1_000_000)


def test_relance_sur_429_et_5xx(db: psycopg.Connection) -> None:
    pauses: list[float] = []
    serveur = Serveur(429, 503, reponse('{"n": 2}'))
    assert client(db, serveur, pauses=pauses).appeler_json(APPEL, MESSAGES, valider_ok) == 2
    assert pauses == [1.0, 2.0]
    assert [a[5] for a in appels(db)] == ["ok"]  # l'échec intermédiaire n'est pas journalisé


def test_echec_http_journalise(db: psycopg.Connection) -> None:
    serveur = Serveur(500, 500, 500)
    with pytest.raises(LlmError, match="HTTP 500"):
        client(db, serveur, pauses=[]).appeler_json(APPEL, MESSAGES, valider_ok)
    (ligne,) = appels(db)
    assert ligne[5] == "erreur"
    assert "HTTP 500" in ligne[6]


def test_erreur_400_sans_relance(db: psycopg.Connection) -> None:
    serveur = Serveur(400)
    with pytest.raises(LlmError):
        client(db, serveur).appeler_json(APPEL, MESSAGES, valider_ok)
    assert len(serveur.requetes) == 1


def test_cle_refusee_ferme_le_client(db: psycopg.Connection) -> None:
    c = client(db, Serveur(401))
    with pytest.raises(LlmError, match="401"):
        c.appeler_json(APPEL, MESSAGES, valider_ok)
    assert not c.actif
    with pytest.raises(LlmError, match="annulés"):
        c.appeler_json(APPEL, MESSAGES, valider_ok)


def echecs(c: LlmClient, db: psycopg.Connection, n: int) -> None:
    """`n` appels qui échouent tous (le serveur de `c` doit répondre par des erreurs)."""
    for _ in range(n):
        with pytest.raises(LlmError):
            c.appeler_json(APPEL, MESSAGES, valider_ok)


def test_trois_echecs_consecutifs_ferment(
    db: psycopg.Connection, caplog: pytest.LogCaptureFixture
) -> None:
    serveur = Serveur(404, 404, 404, reponse('{"n": 1}'))
    c = client(db, serveur)
    with caplog.at_level(logging.WARNING):
        echecs(c, db, 3)
    assert c.ferme
    assert not c.actif
    assert c.raison_fermeture is not None
    assert "3 échecs consécutifs" in c.raison_fermeture
    assert sum("désactivé" in r.message for r in caplog.records) == 1  # un seul log
    with pytest.raises(LlmError, match="annulés"):
        c.appeler_json(APPEL, MESSAGES, valider_ok)
    assert len(serveur.requetes) == 3  # le 4e appel n'est pas parti


def test_serie_d_echecs_remise_a_zero_par_un_succes(db: psycopg.Connection) -> None:
    c = client(db, Serveur(400, 400, reponse('{"n": 1}'), 400, 400), pauses=[])
    echecs(c, db, 2)
    assert c.appeler_json(APPEL, MESSAGES, valider_ok) == 1
    echecs(c, db, 2)
    assert not c.ferme


def test_delais_repetes_ferment(db: psycopg.Connection) -> None:
    lent = httpx.ReadTimeout("trop lent")
    c = client(db, Serveur(*[lent] * 9), pauses=[])
    echecs(c, db, 3)
    assert c.ferme


def test_403_de_moderation_ne_ferme_pas(db: psycopg.Connection) -> None:
    c = client(db, Serveur(403, reponse('{"n": 5}')))
    with pytest.raises(LlmError, match="403"):
        c.appeler_json(APPEL, MESSAGES, valider_ok)
    assert not c.ferme
    assert c.appeler_json(APPEL, MESSAGES, valider_ok) == 5


@pytest.mark.parametrize("statut", [401, 402])
def test_401_et_402_ferment_d_emblee(db: psycopg.Connection, statut: int) -> None:
    c = client(db, Serveur(statut))
    with pytest.raises(LlmError):
        c.appeler_json(APPEL, MESSAGES, valider_ok)
    assert c.ferme
    assert str(statut) in (c.raison_fermeture or "")


@pytest.mark.parametrize(
    ("entete", "attendu"),
    [
        ("5", 5.0),
        ("3600", 30.0),  # borné
        ("inf", 1.0),
        ("nan", 1.0),
        ("1e999", 1.0),
        ("Wed, 21 Oct 2026 07:28:00 GMT", 1.0),
        ("-4", 0.0),
    ],
)
def test_retry_after_borne_et_valide(db: psycopg.Connection, entete: str, attendu: float) -> None:
    pauses: list[float] = []
    limite = httpx.Response(429, headers={"Retry-After": entete}, json={})
    c = client(db, Serveur(limite, reponse('{"n": 1}')), pauses=pauses)
    c.appeler_json(APPEL, MESSAGES, valider_ok)
    assert pauses == [attendu]


@pytest.mark.parametrize("cout", [float("nan"), float("inf"), 5.0, -1.0, "cher", True])
def test_cout_aberrant_remplace_par_l_estimation(
    db: psycopg.Connection, cout: Any, caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level(logging.WARNING):
        brut = httpx.Response(200, content=json.dumps(reponse('{"n": 1}', cout=cout)).encode())
        client(db, Serveur(brut)).appeler_json(APPEL, MESSAGES, valider_ok)
    assert float(appels(db)[0][4]) == pytest.approx((100 * 1.0 + 10 * 3.0) / 1_000_000)
    assert any("coût annoncé" in r.message for r in caplog.records)


def test_cout_et_jetons_absents_estimes_sur_les_longueurs(db: psycopg.Connection) -> None:
    donnees = {"choices": [{"message": {"content": '{"n": 1}' + " " * 12}}]}  # 20 car. : 5 jetons
    messages = [{"role": "user", "content": "x" * 400}]  # 100 jetons
    client(db, Serveur(donnees)).appeler_json(APPEL, messages, valider_ok)
    (ligne,) = appels(db)
    assert ligne[2:4] == (100, 5)
    assert float(ligne[4]) == pytest.approx((100 * 1.0 + 5 * 3.0) / 1_000_000)


def test_budget_nan_ferme(db: psycopg.Connection) -> None:
    serveur = Serveur(reponse('{"n": 1}'))
    with pytest.raises(BudgetDepasse):
        client(db, serveur, budget=float("nan")).appeler_json(APPEL, MESSAGES, valider_ok)
    assert serveur.requetes == []


def test_depense_nan_ferme(db: psycopg.Connection) -> None:
    db.execute(
        "insert into llm_calls (tache, modele, cout_usd, statut) values ('t','m','NaN','ok')"
    )
    serveur = Serveur(reponse('{"n": 1}'))
    with pytest.raises(BudgetDepasse):
        client(db, serveur).appeler_json(APPEL, MESSAGES, valider_ok)
    assert serveur.requetes == []


def test_delai_relance_journalise_avec_cout_estime(db: psycopg.Connection) -> None:
    serveur = Serveur(httpx.ReadTimeout("lent"), reponse('{"n": 1}'))
    client(db, serveur, pauses=[]).appeler_json(APPEL, MESSAGES, valider_ok)
    delai, ok = appels(db)
    assert delai[5] == "delai"
    assert float(delai[4]) > 0  # prompt + sortie maximale
    assert ok[5] == "ok"


def test_reponse_200_illisible_journalisee_avec_cout_estime(db: psycopg.Connection) -> None:
    serveur = Serveur(httpx.Response(200, content=b"<html>pas du json</html>"))
    with pytest.raises(LlmError, match="illisible"):
        client(db, serveur).appeler_json(APPEL, MESSAGES, valider_ok)
    (ligne,) = appels(db)  # une seule ligne, pas de doublon « erreur »
    assert ligne[5] == "illisible"
    assert float(ligne[4]) > 0


def test_erreur_httpx_convertie_en_llmerror(db: psycopg.Connection) -> None:
    serveur = Serveur(*[httpx.DecodingError("gzip cassé")] * 3)
    with pytest.raises(LlmError, match="DecodingError"):
        client(db, serveur, pauses=[]).appeler_json(APPEL, MESSAGES, valider_ok)


def test_corps_trop_gros_refuse(db: psycopg.Connection) -> None:
    enorme = httpx.Response(200, content=b" " * (MAX_CORPS + 10))
    with pytest.raises(LlmError, match="illisible"):
        client(db, Serveur(enorme)).appeler_json(APPEL, MESSAGES, valider_ok)


def test_json_trop_imbrique_refuse(db: psycopg.Connection) -> None:
    profond = httpx.Response(200, content=b"[" * 100_000)
    with pytest.raises(LlmError, match="illisible"):
        client(db, Serveur(profond)).appeler_json(APPEL, MESSAGES, valider_ok)


def test_contenu_trop_long_refuse_avant_les_regex(db: psycopg.Connection) -> None:
    long = "```json\n" + " " * (MAX_CONTENU + 1) + "```"
    serveur = Serveur(reponse(long), reponse(long))
    with pytest.raises(JsonInvalide):
        client(db, serveur).appeler_json(APPEL, MESSAGES, valider_ok)
    assert "caractères" in appels(db)[0][6]


def test_client_http_ferme_proprement(db: psycopg.Connection) -> None:
    with LlmClient(db, CLE, 10.0) as c:
        http = c._http
        assert not http.is_closed
    assert http.is_closed
    fourni = httpx.Client(transport=httpx.MockTransport(Serveur()))
    LlmClient(db, CLE, 10.0, fourni).close()
    assert not fourni.is_closed  # un client fourni reste à son appelant


def test_cle_absente(db: psycopg.Connection) -> None:
    serveur = Serveur()
    c = client(db, serveur, cle=None)
    assert not c.actif
    with pytest.raises(LlmDesactive):
        c.appeler_json(APPEL, MESSAGES, valider_ok)
    assert serveur.requetes == []
    assert appels(db) == []


def test_budget_depasse(db: psycopg.Connection) -> None:
    db.execute(
        "insert into llm_calls (tache, modele, cout_usd, statut) values ('t', 'm', 0.60, 'ok')"
    )
    serveur = Serveur(reponse('{"n": 1}'))
    c = client(db, serveur, budget=0.50)
    with pytest.raises(BudgetDepasse):
        c.appeler_json(APPEL, MESSAGES, valider_ok)
    assert serveur.requetes == []


def test_budget_ignore_les_mois_precedents(db: psycopg.Connection) -> None:
    db.execute(
        "insert into llm_calls (tache, modele, cout_usd, statut, cree_le) "
        "values ('t', 'm', 99, 'ok', now() - interval '40 days')"
    )
    c = client(db, Serveur(reponse('{"n": 1}')), budget=0.50)
    assert c.appeler_json(APPEL, MESSAGES, valider_ok) == 1


def client_hostile(db: psycopg.Connection, message: str) -> LlmClient:
    http = httpx.Client(
        transport=httpx.MockTransport(
            lambda _r: httpx.Response(400, json={"error": {"message": message}})
        )
    )
    return LlmClient(db, CLE, 10.0, http, sleep=lambda _s: None)


@pytest.mark.parametrize(
    "message",
    [
        f"clé {CLE} refusée",
        "x" * 140 + CLE,  # la clé chevauche la troncature à 150 caractères
        "x" * 145 + "sk-or-v1-abcdef",  # clé coupée par la troncature
        "autre clé sk-or-v1-0123456789abcdef inconnue",  # préfixe reconnu par regex
        "Authorization: Bearer abcdef0123456789",
    ],
)
def test_la_cle_ne_fuit_pas_dans_l_exception_ni_le_journal(
    db: psycopg.Connection, message: str
) -> None:
    with pytest.raises(LlmError) as info:
        client_hostile(db, message).appeler_json(APPEL, MESSAGES, valider_ok)
    textes = [str(info.value), *(a[6] or "" for a in appels(db))]
    for texte in textes:
        assert "sk-" not in texte
        assert "abcdef01" not in texte


def test_la_cle_ne_fuit_pas_dans_repr(db: psycopg.Connection) -> None:
    assert CLE not in repr(client(db, Serveur()))


def test_dernier_objet_json_retenu_apres_un_brouillon() -> None:
    from kalivigie_worker.llm import _extraire_json

    brut = '{"choix": 1, "raison": "brouillon"}\n{"choix": 2, "raison": "final"}'
    assert _extraire_json(brut) == {"choix": 2, "raison": "final"}


def test_texte_sans_objet_json_reste_illisible() -> None:
    from kalivigie_worker.llm import _extraire_json

    with pytest.raises(ValueError):
        _extraire_json("pas de JSON ici { ni là")

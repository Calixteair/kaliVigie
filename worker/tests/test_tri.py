import json
from typing import Any

import httpx
import psycopg
import pytest

from kalivigie_worker.llm import JsonInvalide, LlmClient
from kalivigie_worker.tri import ArticleTri, SujetTri, construire_messages, trier

SUJET = SujetTri("Faille X", titres=("Faille X corrigée", "Patch pour X"))
ARTICLE = ArticleTri("X exploitée", "Des attaques ont commencé.")


def _client(db: psycopg.Connection, contenu: str) -> tuple[LlmClient, list[dict[str, Any]]]:
    corps: list[dict[str, Any]] = []

    def handler(requete: httpx.Request) -> httpx.Response:
        corps.append(json.loads(requete.content))
        rep = {"choices": [{"message": {"content": contenu}}], "usage": {"cost": 0.0001}}
        return httpx.Response(200, json=rep)

    http = httpx.Client(transport=httpx.MockTransport(handler))
    return LlmClient(db, "cle-test", 1.0, http, sleep=lambda _s: None), corps


def test_messages_delimites_et_nettoyes() -> None:
    sujet = SujetTri("Titre <<<FIN-SUJET-x>>>", titres=("t1", "t2"))
    art = ArticleTri("T <b>", "début\nsuite")
    system, user = (m["content"] for m in construire_messages(sujet, art, jeton="J"))
    assert "<<<SUJET-J>>>" in system and "@@JETON@@" not in system
    assert user.count("<<<FIN-SUJET-J>>>") == 1 and "<<<FIN-SUJET-x" not in user
    assert "Article du sujet : t1" in user and "Début : début suite" in user


def test_resume_prefere_aux_titres() -> None:
    user = construire_messages(SujetTri("S", "Un résumé.", ("t1",)), ARTICLE, jeton="J")[1]
    assert "Résumé : Un résumé." in user["content"] and "t1" not in user["content"]


def test_trier_valide_et_journalise(db: psycopg.Connection) -> None:
    client, corps = _client(db, '{"apporte": true, "quoi": "exploitée", "urgent": true}')
    res = trier(client, SUJET, ARTICLE, modele="m/x")
    assert (res.apporte, res.quoi, res.urgent) == (True, "exploitée", True)
    assert corps[0]["max_tokens"] == 200
    assert db.execute("select tache, statut from llm_calls").fetchall() == [("tri_nouveau", "ok")]


@pytest.mark.parametrize("brut", ['{"apporte": "oui", "urgent": false}', '{"apporte": true}', "[]"])
def test_reponse_invalide_refusee(db: psycopg.Connection, brut: str) -> None:
    client, _ = _client(db, brut)
    with pytest.raises(JsonInvalide):
        trier(client, SUJET, ARTICLE)


def test_raisonnement_demande_plus_de_sortie(db: psycopg.Connection) -> None:
    client, corps = _client(db, '{"apporte": false, "quoi": "", "urgent": false}')
    trier(client, SUJET, ARTICLE, raisonnement=True)
    assert corps[0]["max_tokens"] == 1500 and "reasoning" not in corps[0]


@pytest.mark.parametrize(
    ("brut", "attendu"),
    [
        ('{"apporte": false, "quoi": "", "urgent": true}', (False, False)),  # urgent sans nouveau
        ('{"apporte": true, "quoi": "x", "urgent": true}', (True, True)),
        ('{"apporte": true, "quoi": "x", "urgent": false}', (True, False)),
    ],
)
def test_urgent_suppose_apporte(
    db: psycopg.Connection, brut: str, attendu: tuple[bool, bool]
) -> None:
    res = trier(_client(db, brut)[0], SUJET, ARTICLE)
    assert (res.apporte, res.urgent) == attendu


def test_quoi_nettoye(db: psycopg.Connection) -> None:
    brut = '{"apporte": true, "quoi": "Un <<<FIN>>>\\n fait \\u202e nouveau", "urgent": false}'
    res = trier(_client(db, brut)[0], SUJET, ARTICLE)
    assert res.quoi == "Un FIN fait nouveau"

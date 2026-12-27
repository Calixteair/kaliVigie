import json
import logging
import os
from datetime import timedelta
from pathlib import Path
from typing import Any

import httpx
import psycopg
import pytest

from kalivigie_worker import __main__ as cli
from kalivigie_worker.config import Config, load_config
from kalivigie_worker.cve import (
    DELAI_AVEC_CLE,
    DELAI_SANS_CLE,
    cves_a_enrichir,
    enrichir,
    score_cvss,
)

FIXTURE = Path(__file__).parent / "fixtures" / "nvd_cve_2021_44228.json"


def cfg(**kw: Any) -> Config:
    return Config(database_url="postgresql://x/y", migrations_dir=Path("."), **kw)


def reponse(cve: str, metrics: dict[str, Any] | None) -> dict[str, Any]:
    fiche: dict[str, Any] = {"id": cve}
    if metrics is not None:
        fiche["metrics"] = metrics
    return {"totalResults": 1, "vulnerabilities": [{"cve": fiche}]}


def v(version: str, score: Any, type_: str = "Primary") -> dict[str, Any]:
    return {
        "type": type_,
        "cvssData": {"version": version, "baseScore": score, "vectorString": version},
    }


def test_score_de_l_echantillon_reel() -> None:
    cve = json.loads(FIXTURE.read_text())["vulnerabilities"][0]["cve"]
    info = score_cvss(cve)
    assert info.cvss == 10.0 and info.vecteur.startswith("CVSS:3.1/")


def test_version_la_plus_recente_puis_primaire() -> None:
    m = {
        "cvssMetricV30": [v("3.0", 5.0)],
        "cvssMetricV31": [v("3.1", 6.0, "Secondary"), v("3.1", 7.0)],
        "cvssMetricV2": [v("2.0", 9.0)],
    }
    assert score_cvss({"metrics": m}).cvss == 7.0
    m["cvssMetricV40"] = [v("4.0", 8.5)]
    assert score_cvss({"metrics": m}).cvss == 8.5
    del m["cvssMetricV40"], m["cvssMetricV31"]
    assert score_cvss({"metrics": m}).cvss == 5.0  # la v2 n'est jamais retenue


@pytest.mark.parametrize(
    "cve",
    [{}, {"metrics": {}}, {"metrics": {"cvssMetricV2": [v("2.0", 9.0)]}}]
    + [{"metrics": {"cvssMetricV31": [v("3.1", s)]}} for s in (None, "9.8", True, 11, -1)]
    + [{"metrics": {"cvssMetricV31": ["x", {"cvssData": 3}]}}, {"metrics": []}],
)
def test_pas_de_score_valide(cve: dict[str, Any]) -> None:
    assert score_cvss(cve).cvss is None


def _sujet(db: psycopg.Connection, cves: list[str], etat: str = "actif") -> int:
    sid = db.execute(
        "insert into sujets (titre, etat) values ('S', %s::etat_sujet) returning id", (etat,)
    ).fetchone()[0]
    for cve in cves:
        db.execute("insert into sujet_entites values (%s, 'cve', %s)", (sid, cve))
    return sid


class Serveur:
    """Faux NVD : enregistre les requêtes et sert une réponse par CVE."""

    def __init__(self, reponses: dict[str, httpx.Response | dict[str, Any]]) -> None:
        self.reponses = reponses
        self.vues: list[httpx.Request] = []

    def __call__(self, requete: httpx.Request) -> httpx.Response:
        self.vues.append(requete)
        r = self.reponses[requete.url.params["cveId"]]
        return r if isinstance(r, httpx.Response) else httpx.Response(200, json=r)

    def client(self) -> httpx.Client:
        return httpx.Client(transport=httpx.MockTransport(self))


def _lire(db: psycopg.Connection, cve: str):
    return db.execute(
        "select cvss, vecteur, kev, nvd_le is not null from cve_infos where cve = %s", (cve,)
    ).fetchone()


def test_enrichir_ecrit_le_score_et_respecte_le_debit(db: psycopg.Connection) -> None:
    _sujet(db, ["CVE-2021-44228", "CVE-2026-0001", "CVE-2026-0002"])
    db.execute("insert into cve_infos (cve, kev) values ('CVE-2026-0002', true)")
    serveur = Serveur(
        {
            "CVE-2021-44228": json.loads(FIXTURE.read_text()),
            "CVE-2026-0001": reponse("CVE-2026-0001", {}),  # NVD n'a pas encore noté
            "CVE-2026-0002": reponse("CVE-2026-0002", {"cvssMetricV31": [v("3.1", 6.5)]}),
        }
    )
    pauses: list[float] = []
    rapport = enrichir(db, cfg(), client=serveur.client(), dormir=pauses.append)
    assert (rapport.interroges, rapport.avec_score, rapport.sans_score, rapport.echecs) == (
        3,
        2,
        1,
        0,
    )
    assert pauses == [DELAI_SANS_CLE] * 2
    assert all("apiKey" not in r.headers for r in serveur.vues)
    assert _lire(db, "CVE-2021-44228")[0] == 10.0
    assert _lire(db, "CVE-2026-0001") == (None, None, False, True)
    assert _lire(db, "CVE-2026-0002")[0::2] == (pytest.approx(6.5), True)  # KEV conservé
    assert DELAI_SANS_CLE >= 30 / 5  # au plus 5 requêtes par 30 s


def test_cle_api_envoyee_et_debit_plus_rapide(db: psycopg.Connection) -> None:
    _sujet(db, ["CVE-2026-0001", "CVE-2026-0002"])
    serveur = Serveur({c: reponse(c, {}) for c in ("CVE-2026-0001", "CVE-2026-0002")})
    pauses: list[float] = []
    enrichir(db, cfg(nvd_api_key="secret"), client=serveur.client(), dormir=pauses.append)
    assert {r.headers["apiKey"] for r in serveur.vues} == {"secret"}
    assert pauses == [DELAI_AVEC_CLE] and DELAI_AVEC_CLE >= 30 / 50


def test_selection_sujets_actifs_sept_jours_et_plafond(db: psycopg.Connection) -> None:
    _sujet(db, ["CVE-2026-0001", "CVE-2026-0002", "CVE-2026-0003", "CVE-2026-0004"])
    _sujet(db, ["CVE-2026-0005"], etat="dormant")
    db.execute("insert into cve_infos (cve, nvd_le) values ('CVE-2026-0001', now())")
    db.execute(
        "insert into cve_infos (cve, nvd_le) values ('CVE-2026-0002', now() - %s)",
        (timedelta(days=8),),
    )
    # sans score depuis plus de 12 h : relue ; lue il y a peu : attend
    assert cves_a_enrichir(db, 10) == ["CVE-2026-0002", "CVE-2026-0003", "CVE-2026-0004"]
    assert cves_a_enrichir(db, 2) == ["CVE-2026-0002", "CVE-2026-0003"]


def test_erreur_journalisee_sans_bloquer_les_autres(
    db: psycopg.Connection, caplog: pytest.LogCaptureFixture
) -> None:
    _sujet(db, ["CVE-2026-0001", "CVE-2026-0002", "CVE-2026-0003"])
    serveur = Serveur(
        {
            "CVE-2026-0001": httpx.Response(500, text="secret du serveur"),
            "CVE-2026-0002": httpx.Response(200, text="pas du json"),
            "CVE-2026-0003": reponse("CVE-2026-0003", {"cvssMetricV31": [v("3.1", 9.1)]}),
        }
    )
    with caplog.at_level(logging.WARNING):
        rapport = enrichir(db, cfg(), client=serveur.client(), dormir=lambda _s: None)
    assert (rapport.echecs, rapport.avec_score) == (2, 1)
    assert _lire(db, "CVE-2026-0001") == (
        None,
        None,
        False,
        False,
    )  # échec mémorisé, pas de lecture
    assert _lire(db, "CVE-2026-0003")[0] == pytest.approx(9.1)
    assert "secret du serveur" not in caplog.text


def test_limite_de_debit_arrete_le_passage(db: psycopg.Connection) -> None:
    _sujet(db, ["CVE-2026-0001", "CVE-2026-0002"])
    serveur = Serveur({"CVE-2026-0001": httpx.Response(429), "CVE-2026-0002": {}})
    rapport = enrichir(db, cfg(), client=serveur.client(), dormir=lambda _s: None)
    assert (rapport.limite_debit, rapport.echecs, len(serveur.vues)) == (True, 1, 1)


def test_budget_de_temps_et_arret(db: psycopg.Connection) -> None:
    _sujet(db, ["CVE-2026-0001", "CVE-2026-0002", "CVE-2026-0003"])
    serveur = Serveur({f"CVE-2026-000{i}": reponse(f"CVE-2026-000{i}", {}) for i in (1, 2, 3)})
    # Budget plus court que le délai entre deux requêtes : une seule lecture.
    assert (
        enrichir(
            db, cfg(nvd_budget_s=1), client=serveur.client(), dormir=lambda _s: None
        ).interroges
        == 1
    )
    arrets = iter([False, True])
    rapport = enrichir(
        db, cfg(), client=serveur.client(), dormir=lambda _s: None, arret=lambda: next(arrets)
    )
    assert rapport.interroges == 1


def test_reponse_pour_une_autre_cve_ignoree(db: psycopg.Connection) -> None:
    _sujet(db, ["CVE-2026-0001"])
    serveur = Serveur(
        {"CVE-2026-0001": reponse("CVE-2026-9999", {"cvssMetricV31": [v("3.1", 9.9)]})}
    )
    rapport = enrichir(db, cfg(), client=serveur.client(), dormir=lambda _s: None)
    assert rapport.sans_score == 1 and _lire(db, "CVE-2026-0001")[0] is None


def test_config_cle_et_budget() -> None:
    env = {"DATABASE_URL": "postgresql://u:p@h/db"}
    assert load_config(env).nvd_api_key is None
    c = load_config({**env, "NVD_API_KEY": " k ", "NVD_BUDGET_SECONDES": "60"})
    assert (c.nvd_api_key, c.nvd_budget_s) == ("k", 60.0)
    assert "k" not in repr(c).replace("kalivigie", "")


def test_commande_cve_code_retour(monkeypatch: pytest.MonkeyPatch) -> None:
    from kalivigie_worker.cve import RapportCve

    class Conn:
        def __enter__(self) -> "Conn":
            return self

        def __exit__(self, *_a: object) -> None:
            return None

    rapports = iter([RapportCve(interroges=1), RapportCve(interroges=1, echecs=1)])
    monkeypatch.setattr(cli, "connect", lambda _url: Conn())
    monkeypatch.setattr(cli, "enrichir", lambda _c, _cfg: next(rapports))
    assert cli.cmd_cve(cfg()) == 0
    assert cli.cmd_cve(cfg()) == 1


def _echecs(db: psycopg.Connection, cve: str) -> int:
    return db.execute("select nvd_echecs from cve_infos where cve = %s", (cve,)).fetchone()[0]


def test_echec_memorise_avec_delai_croissant(db: psycopg.Connection) -> None:
    _sujet(db, ["CVE-2026-0001"])
    serveur = Serveur({"CVE-2026-0001": httpx.Response(500)})
    for attendu, delai_h in ((1, 1), (2, 6), (3, 24), (4, 168), (5, 168)):
        enrichir(db, cfg(), client=serveur.client(), dormir=lambda _s: None)
        assert _echecs(db, "CVE-2026-0001") == attendu
        assert cves_a_enrichir(db, 5) == []  # délai en cours
        db.execute(
            "update cve_infos set nvd_tente_le = now() - %s", (timedelta(hours=delai_h - 1),)
        )
        assert cves_a_enrichir(db, 5) == []
        db.execute("update cve_infos set nvd_tente_le = now() - %s", (timedelta(hours=delai_h),))
        assert cves_a_enrichir(db, 5) == ["CVE-2026-0001"]
    serveur.reponses["CVE-2026-0001"] = reponse("CVE-2026-0001", {"cvssMetricV31": [v("3.1", 5.0)]})
    enrichir(db, cfg(), client=serveur.client(), dormir=lambda _s: None)
    assert _echecs(db, "CVE-2026-0001") == 0 and _lire(db, "CVE-2026-0001")[0] == 5.0


def test_limite_de_debit_ne_memorise_pas_d_echec(db: psycopg.Connection) -> None:
    _sujet(db, ["CVE-2026-0001"])
    enrichir(db, cfg(), client=Serveur({"CVE-2026-0001": httpx.Response(429)}).client())
    assert _lire(db, "CVE-2026-0001") is None


def test_sans_score_relue_apres_12h_avec_score_apres_7_jours(db: psycopg.Connection) -> None:
    _sujet(db, ["CVE-2026-0001", "CVE-2026-0002"])
    db.execute(
        "insert into cve_infos (cve, nvd_le) values ('CVE-2026-0001', now() - interval '11 h')"
    )
    db.execute(
        "insert into cve_infos (cve, cvss, nvd_le)"
        " values ('CVE-2026-0002', 5, now() - interval '3 d')"
    )
    assert cves_a_enrichir(db, 5) == []
    db.execute("update cve_infos set nvd_le = now() - interval '13 h' where cve = 'CVE-2026-0001'")
    assert cves_a_enrichir(db, 5) == ["CVE-2026-0001"]


def test_filtre_sql_avant_la_limite_et_chiffres_unicode(db: psycopg.Connection) -> None:
    _sujet(db, ["CVE-2026-٠٠٠١", "CVE-2026-1", "cve-2026-0001", "CVE-2026-0007"])
    assert cves_a_enrichir(db, 1) == ["CVE-2026-0007"]  # les invalides ne prennent pas la place


def test_ordre_kev_puis_sujet_le_plus_actif(db: psycopg.Connection) -> None:
    ancien = _sujet(db, ["CVE-2026-0001"])
    recent = _sujet(db, ["CVE-2026-0002"])
    kev = _sujet(db, ["CVE-2026-0003"])
    db.execute("update sujets set maj_le = now() - interval '5 d' where id = %s", (ancien,))
    db.execute("update sujets set maj_le = now() - interval '9 d' where id = %s", (kev,))
    db.execute("insert into cve_infos (cve, kev) values ('CVE-2026-0003', true)")
    assert cves_a_enrichir(db, 5) == ["CVE-2026-0003", "CVE-2026-0002", "CVE-2026-0001"]
    assert recent


def test_reponse_vide_n_ecrase_pas_un_score_connu(db: psycopg.Connection) -> None:
    _sujet(db, ["CVE-2026-0001"])
    db.execute(
        "insert into cve_infos (cve, cvss, vecteur, nvd_le, maj_le)"
        " values ('CVE-2026-0001', 8.1, 'CVSS:3.1/X', now() - interval '8 d', '2020-01-01')"
    )
    serveur = Serveur({"CVE-2026-0001": reponse("CVE-2026-0001", {})})
    enrichir(db, cfg(), client=serveur.client(), dormir=lambda _s: None)
    ligne = db.execute("select cvss, vecteur, maj_le from cve_infos").fetchone()
    assert (ligne[0], ligne[1]) == (pytest.approx(8.1), "CVSS:3.1/X")
    assert ligne[2].year == 2020  # rien n'a changé : pas de réévaluation


def test_vecteur_non_imprimable_refuse_score_garde() -> None:
    info = score_cvss({"metrics": {"cvssMetricV31": [v("3.1", 7.5)]}})
    assert info.vecteur == "3.1"
    mauvais = {"cvssMetricV31": [{"cvssData": {"baseScore": 7.5, "vectorString": "CVSS\x00:3.1"}}]}
    assert score_cvss({"metrics": mauvais}).vecteur is None
    assert score_cvss({"metrics": mauvais}).cvss == 7.5


def test_json_trop_profond_isole_par_cve(db: psycopg.Connection) -> None:
    _sujet(db, ["CVE-2026-0001", "CVE-2026-0002"])
    profond = httpx.Response(200, content=b"[" * 200_000)
    serveur = Serveur(
        {
            "CVE-2026-0001": profond,
            "CVE-2026-0002": reponse("CVE-2026-0002", {"cvssMetricV31": [v("3.1", 6.0)]}),
        }
    )
    rapport = enrichir(db, cfg(), client=serveur.client(), dormir=lambda _s: None)
    assert (rapport.echecs, rapport.avec_score) == (1, 1)


def test_verrou_empeche_un_second_enrichissement(db: psycopg.Connection) -> None:
    from kalivigie_worker.cve import LOCK_NVD
    from kalivigie_worker.db import connect

    _sujet(db, ["CVE-2026-0001"])
    autre = connect(os.environ["DATABASE_URL"])
    autre.execute("select pg_advisory_lock(%s)", (LOCK_NVD,))
    try:
        serveur = Serveur({"CVE-2026-0001": reponse("CVE-2026-0001", {})})
        assert enrichir(db, cfg(), client=serveur.client()).interroges == 0
        assert serveur.vues == []
    finally:
        # Libération explicite (synchrone) : close() seul laisse le serveur terminer la session
        # en différé, et le verrou peut encore être tenu à l'appel suivant (test instable en CI).
        autre.execute("select pg_advisory_unlock(%s)", (LOCK_NVD,))
        autre.close()
    assert enrichir(db, cfg(), client=serveur.client()).interroges == 1

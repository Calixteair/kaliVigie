import io
import tarfile
from datetime import UTC, date, datetime
from pathlib import Path

import httpx
import pytest

from kalivigie_worker.connectors import CONNECTEURS, base, cisa_kev, eurlex, jorf
from kalivigie_worker.packs import SourceDef, load_packs

FIX = Path(__file__).parent / "fixtures"
CONNECTEURS_MODULES = {"cisa_kev": cisa_kev, "eurlex": eurlex, "jorf": jorf}
PACKS = Path(__file__).resolve().parents[2] / "packs"
MAINTENANT = datetime(2026, 12, 6, 12, tzinfo=UTC)


def source(connecteur: str, **parametres: object) -> SourceDef:
    return SourceDef(
        nom="S", url="https://x.example/s", niveau="officiel", connecteur=connecteur,
        parametres=dict(parametres),
    )  # fmt: skip


def client(handler) -> httpx.Client:
    return httpx.Client(transport=httpx.MockTransport(handler))


@pytest.fixture(autouse=True)
def horloge(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(base, "maintenant", lambda: MAINTENANT)


def lancer(
    module, src: SourceDef, depuis: datetime | None, c: httpx.Client, memoire=None, duree=300.0
):
    etat = base.Etat(depuis, memoire or {})
    return module.fetch(src, etat, c, base.Echeance(duree))


def test_registre() -> None:
    assert set(CONNECTEURS) == {"cisa_kev", "eurlex", "jorf"}


def test_xml_refuse_dtd_et_entites_meme_en_utf16() -> None:
    piege = '<!DOCTYPE a [<!ENTITY x "y">]><a>&x;</a>'
    with pytest.raises(ValueError, match="DTD|entit"):
        base.parse_xml_sur(piege.encode())
    with pytest.raises(ValueError, match="DTD|entit"):
        base.parse_xml_sur(piege.encode("utf-16"))
    assert base.parse_xml_sur(b"<a>ok</a>").text == "ok"


def test_parametre_liste() -> None:
    with pytest.raises(ValueError, match="liste"):
        base.parametre_liste(source("jorf", mots_cles="x"), "mots_cles", [])
    with pytest.raises(ValueError, match="liste"):
        base.parametre_liste(source("jorf", mots_cles=[True]), "mots_cles", [])
    assert base.parametre_liste(source("eurlex", eurovoc=[3030, "5181"]), "eurovoc", []) == [
        "3030",
        "5181",
    ]


def test_date_utc() -> None:
    assert base.date_utc("2026-12-04") == datetime(2026, 12, 4, tzinfo=UTC)
    assert base.date_utc("2026-12-04+01:00") == datetime(2026, 12, 4, tzinfo=UTC)
    with pytest.raises(ValueError):
        base.date_utc("hier")


def test_packs_reels_acceptes_par_les_connecteurs() -> None:
    """Les vrais packs (paramètres YAML typés) passent dans chaque connecteur sans exception."""

    def handler(r: httpx.Request) -> httpx.Response:
        if r.method == "POST":
            return httpx.Response(200, content=(FIX / "eurlex_sparql.json").read_bytes())
        if r.url.path.endswith("/JORF/"):
            return httpx.Response(200, text=(FIX / "jorf_index.html").read_text())
        if r.url.path.endswith(".tar.gz"):
            return httpx.Response(200, content=jorf_archive())
        return httpx.Response(200, content=(FIX / "cisa_kev.json").read_bytes())

    vues = set()
    for pack in load_packs(PACKS):
        for src in pack.sources:
            if src.connecteur:
                resultat = lancer(CONNECTEURS_MODULES[src.connecteur], src, None, client(handler))
                assert resultat.articles is not None
                vues.add(src.connecteur)
    assert vues == set(CONNECTEURS)


# --- CISA KEV ---


def kev_client(vulns: list | None = None) -> httpx.Client:
    if vulns is not None:
        return client(lambda r: httpx.Response(200, json={"vulnerabilities": vulns}))
    return client(lambda r: httpx.Response(200, content=(FIX / "cisa_kev.json").read_bytes()))


def vuln(cve: str, ajout: object) -> dict:
    return {"cveID": cve, "dateAdded": ajout, "vendorProject": "V", "product": "P"}


def test_kev_premier_passage_30_jours() -> None:
    res = lancer(cisa_kev, source("cisa_kev"), None, kev_client())
    assert [a.url for a in res.articles] == [
        "https://nvd.nist.gov/vuln/detail/CVE-2026-139934",
        "https://nvd.nist.gov/vuln/detail/CVE-2026-80325",
    ]
    assert res.depuis is None and res.ignores == 0


def test_kev_depuis_et_format() -> None:
    depuis = datetime(2026, 12, 6, tzinfo=UTC)
    (a,) = lancer(cisa_kev, source("cisa_kev"), depuis, kev_client()).articles
    assert a.titre.startswith("CVE-2026-139934 : Microsoft Azure API Management (APIM), ")
    assert "—" not in a.titre
    assert a.html is False and a.source_id == 0 and a.langue == "en"
    assert a.publie_le == datetime(2026, 12, 4, tzinfo=UTC)
    assert "Action requise :" in a.contenu and "Échéance : 2026-12-07" in a.contenu
    assert "rançongiciels : inconnu" in a.contenu


def test_kev_marge_de_trois_jours() -> None:
    """Un ajout daté de 3 jours avant le curseur (heure US) reste vu ; 4 jours : écarté."""
    c = kev_client([vuln("CVE-1", "2026-12-03"), vuln("CVE-2", "2026-12-02")])
    res = lancer(cisa_kev, source("cisa_kev"), datetime(2026, 12, 6, 1, tzinfo=UTC), c)
    assert [a.url[-5:] for a in res.articles] == ["CVE-1"]


def test_kev_rancongiciel_connu() -> None:
    arts = lancer(cisa_kev, source("cisa_kev"), None, kev_client()).articles
    assert "rançongiciels : oui" in arts[1].contenu


def test_kev_infos_pour_tout_le_catalogue_pas_seulement_la_fenetre() -> None:
    res = lancer(cisa_kev, source("cisa_kev"), None, kev_client())
    assert len(res.articles) == 2  # la fenêtre ne garde que deux ajouts
    infos = {k.cve: k.rancongiciel for k in res.kev}
    assert set(infos) == {
        "CVE-2026-139934",
        "CVE-2026-80325",
        "CVE-2020-29583",
    }  # ajout de 2021 aussi
    assert infos["CVE-2026-80325"] is True and infos["CVE-2026-139934"] is False


def test_kev_element_fautif_ignore_sans_bloquer() -> None:
    c = kev_client(
        [
            vuln("CVE-OK", "2026-12-05"),
            vuln("CVE-DATE", "pas une date"),
            vuln("CVE-TYPE", 20261205),
            vuln("CVE-NUL", "2026-12-05") | {"vendorProject": "a\x00b"},
            {"dateAdded": "2026-12-05"},
            "texte",
        ]
    )
    res = lancer(cisa_kev, source("cisa_kev"), None, c)
    assert [a.url[-6:] for a in res.articles] == ["CVE-OK"]
    assert res.ignores == 5


def test_kev_format_inattendu() -> None:
    for corps in ({"autre": 1}, [1]):
        with pytest.raises(base.ConnecteurIndisponible):
            lancer(
                cisa_kev,
                source("cisa_kev"),
                None,
                client(lambda r, c=corps: httpx.Response(200, json=c)),
            )
    with pytest.raises(base.ConnecteurIndisponible, match="illisible"):
        lancer(
            cisa_kev, source("cisa_kev"), None, client(lambda r: httpx.Response(200, text="<html>"))
        )


def test_kev_erreur_http() -> None:
    with pytest.raises(httpx.HTTPStatusError):
        lancer(cisa_kev, source("cisa_kev"), None, client(lambda r: httpx.Response(503)))


# --- EUR-Lex ---


def sparql(*lignes: dict) -> httpx.Client:
    return client(lambda r: httpx.Response(200, json={"results": {"bindings": list(lignes)}}))


def ligne(celex: str, date: str = "2026-11-19", titre: str = "Titre") -> dict:
    return {
        "celex": {"value": celex},
        "date": {"value": date},
        "title": {"value": titre},
    }


def test_eurlex_filtre_celex_et_requete() -> None:
    vues: list[httpx.Request] = []

    def handler(r: httpx.Request) -> httpx.Response:
        vues.append(r)
        return httpx.Response(200, content=(FIX / "eurlex_sparql.json").read_bytes())

    arts = lancer(eurlex, source("eurlex"), None, client(handler)).articles
    assert len(arts) == 1  # les actes 5… sont écartés par défaut
    a = arts[0]
    assert a.url == "https://eur-lex.europa.eu/legal-content/FR/TXT/?uri=CELEX:32026D0569"
    assert a.publie_le == datetime(2026, 11, 19, tzinfo=UTC) and a.html is False
    corps = vues[0].content.decode()
    assert "eurovoc.europa.eu%2F3030" in corps and "2026-10-30" in corps  # 30 j - 7 j de recul
    assert vues[0].headers["accept"] == "application/sparql-results+json"


def test_eurlex_parametres_entiers_yaml() -> None:
    """Le pack YAML donne des entiers : acceptés et normalisés en texte."""
    vues: list[httpx.Request] = []

    def handler(r: httpx.Request) -> httpx.Response:
        vues.append(r)
        return httpx.Response(200, content=(FIX / "eurlex_sparql.json").read_bytes())

    src = source("eurlex", celex_prefixes=["3", "5"], eurovoc=[3030, 5181])
    assert len(lancer(eurlex, src, None, client(handler)).articles) == 3
    assert "eurovoc.europa.eu%2F5181" in vues[0].content.decode()
    with pytest.raises(ValueError, match="identifiants"):
        lancer(eurlex, source("eurlex", eurovoc=["3030> } #"]), None, client(handler))


def test_eurlex_ligne_fautive_ignoree() -> None:
    c = sparql(ligne("32026R1"), ligne("32026R2", date="n'importe quoi"), {"celex": "x"},
               ligne("32026R3", titre="a\x00b"))  # fmt: skip
    res = lancer(eurlex, source("eurlex"), None, c)
    assert [a.url.rsplit(":", 1)[1] for a in res.articles] == ["32026R1"]
    assert res.ignores == 3


def test_eurlex_reponse_inattendue() -> None:
    c = client(lambda r: httpx.Response(200, json={"x": 1}))
    with pytest.raises(base.ConnecteurIndisponible):
        lancer(eurlex, source("eurlex"), None, c)


# --- JORF ---


def archive_tar(*fichiers: tuple[str, bytes]) -> bytes:
    tampon = io.BytesIO()
    with tarfile.open(fileobj=tampon, mode="w:gz") as tar:
        for nom, data in fichiers:
            info = tarfile.TarInfo(nom)
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
    return tampon.getvalue()


FILTRE = jorf.Filtre([m.lower() for m in jorf.MOTS_DEFAUT], [])
CHEMIN = "20261206-002039/jorf/global/texte/version/JORF/TEXT/00/00/55/19/55/"
CYBER = (FIX / "jorf_texte_cyber.xml").read_bytes()
HORS_SUJET = (FIX / "jorf_texte_hors_sujet.xml").read_bytes()


def jorf_archive(*extra: tuple[str, bytes]) -> bytes:
    return archive_tar(
        (CHEMIN + "JORFTEXT000055195999.xml", CYBER),
        (CHEMIN + "JORFTEXT000055195529.xml", HORS_SUJET),
        ("../../evil/JORFTEXT000000000001.xml", b"<x/>"),
        *extra,
    )


def lire_archive(contenu: bytes, filtre=FILTRE, depuis=date(2026, 12, 1)) -> tuple[list, int]:
    rejets = base.Rejets("t")
    return jorf.articles_archive(contenu, filtre, depuis, rejets), rejets.compte


def index(*noms: str) -> str:
    return "\n".join(f'<a href="{n}">{n}</a>' for n in noms)


def serveur_jorf(noms: list[str], vus: list[str], contenu: bytes | None = None, echec=None):
    def handler(r: httpx.Request) -> httpx.Response:
        if r.url.path.endswith("/JORF/"):
            return httpx.Response(200, text=index(*noms))
        vus.append(r.url.path.rsplit("/", 1)[1])
        if echec and echec(vus[-1]):
            return httpx.Response(503)
        return httpx.Response(200, content=contenu or jorf_archive())

    return client(handler)


def test_jorf_archives_depuis() -> None:
    html = (FIX / "jorf_index.html").read_text()
    assert jorf.archives_depuis(html, datetime(2026, 12, 5, tzinfo=UTC)) == [
        "JORF_20261205-014401.tar.gz",
        "JORF_20261206-002039.tar.gz",
    ]
    assert jorf.archives_depuis(
        html, datetime(2026, 12, 5, tzinfo=UTC), {"JORF_20261205-014401.tar.gz"}
    ) == ["JORF_20261206-002039.tar.gz"]


def test_jorf_filtre_titre() -> None:
    (a,), ignores = lire_archive(jorf_archive())
    assert a.url == "https://www.legifrance.gouv.fr/jorf/id/JORFTEXT000055195999"
    assert "cybersécurité" in a.titre and "Nature : arrete" in a.contenu
    assert a.publie_le == datetime(2026, 12, 6, tzinfo=UTC) and a.html is False
    assert ignores == 0  # le chemin « .. » est écarté sans compter comme fautif


def test_jorf_fetch_et_mots_cles() -> None:
    depuis = datetime(2026, 12, 6, tzinfo=UTC)
    noms = ["JORF_20261206-002039.tar.gz"]
    assert len(lancer(jorf, source("jorf"), depuis, serveur_jorf(noms, [])).articles) == 1
    res = lancer(jorf, source("jorf", mots_cles=["Mérite"]), depuis, serveur_jorf(noms, []))
    assert [a.url[-12:] for a in res.articles] == ["000055195529"]


def test_jorf_ignore_les_versions_de_textes_anciens() -> None:
    assert lire_archive(jorf_archive(), depuis=date(2026, 12, 7))[0] == []


def test_jorf_filtre_nature() -> None:
    f = jorf.Filtre(["cybersécurité"], ["DECRET"])
    assert lire_archive(jorf_archive(), f)[0] == []
    f = jorf.Filtre(["cybersécurité"], ["ARRETE"])
    assert len(lire_archive(jorf_archive(), f)[0]) == 1


def test_jorf_deux_archives_par_jour_toutes_traitees_dans_l_ordre(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Plus de 45 archives : les plus anciennes d'abord, l'état s'arrête à la dernière traitée."""
    monkeypatch.setattr(jorf, "MAX_ARCHIVES", 3)
    noms = [f"JORF_202612{j:02d}-{h}.tar.gz" for j in (3, 4, 5) for h in ("003000", "213000")]
    vus: list[str] = []
    depuis = datetime(2026, 12, 3, tzinfo=UTC)
    res = lancer(jorf, source("jorf"), depuis, serveur_jorf(noms, vus))
    assert vus == noms[:3]
    assert res.depuis == datetime(2026, 12, 4, 0, 30, tzinfo=UTC)
    assert res.memoire == {"archives": noms[:3]}
    vus.clear()
    res = lancer(jorf, source("jorf"), res.depuis, serveur_jorf(noms, vus), res.memoire)
    assert vus == noms[3:]  # les 3 premières ne sont pas retéléchargées
    assert res.depuis == datetime(2026, 12, 5, 21, 30, tzinfo=UTC)


def test_jorf_passage_horaire_sans_nouveaute_ne_telecharge_rien() -> None:
    noms = ["JORF_20261206-002039.tar.gz"]
    vus: list[str] = []
    memoire = {"archives": noms}
    depuis = datetime(2026, 12, 6, 0, 20, 39, tzinfo=UTC)
    res = lancer(jorf, source("jorf"), depuis, serveur_jorf(noms, vus), memoire)
    assert vus == [] and res.articles == [] and res.depuis == depuis and res.memoire == memoire


def test_jorf_memoire_bornee_aux_derniers_jours() -> None:
    vieux = "JORF_20261101-003000.tar.gz"
    nouveau = "JORF_20261206-003000.tar.gz"
    res = lancer(
        jorf, source("jorf"), datetime(2026, 12, 5, tzinfo=UTC),
        serveur_jorf([nouveau], []), {"archives": [vieux, 42]},
    )  # fmt: skip
    assert res.memoire == {"archives": [nouveau]}


def test_jorf_echec_reseau_apres_une_archive_garde_la_progression() -> None:
    noms = ["JORF_20261205-003000.tar.gz", "JORF_20261205-213000.tar.gz"]
    vus: list[str] = []
    c = serveur_jorf(noms, vus, echec=lambda n: n == noms[1])
    res = lancer(jorf, source("jorf"), datetime(2026, 12, 5, tzinfo=UTC), c)
    assert res.depuis == datetime(2026, 12, 5, 0, 30, tzinfo=UTC)
    assert res.memoire == {"archives": [noms[0]]}
    with pytest.raises(httpx.HTTPStatusError):  # aucune progression possible : la source échoue
        lancer(jorf, source("jorf"), datetime(2026, 12, 5, tzinfo=UTC),
               serveur_jorf(noms, [], echec=lambda n: True))  # fmt: skip


def test_jorf_archive_introuvable_ne_bloque_pas_les_suivantes() -> None:
    def handler(r: httpx.Request) -> httpx.Response:
        if r.url.path.endswith("/JORF/"):
            return httpx.Response(
                200, text=index("JORF_20261206-003000.tar.gz", "JORF_20261206-213000.tar.gz")
            )
        if "003000" in r.url.path:
            return httpx.Response(404)
        return httpx.Response(200, content=jorf_archive())

    res = lancer(jorf, source("jorf"), datetime(2026, 12, 6, tzinfo=UTC), client(handler))
    assert len(res.articles) == 1 and res.ignores == 1
    assert res.depuis == datetime(2026, 12, 6, 21, 30, tzinfo=UTC)


def test_jorf_marge_sur_la_date_des_textes() -> None:
    """Le texte du 6 est vu même si le curseur est au 8 (marge de 3 jours) ; au 10, non."""
    noms = ["JORF_20261210-003000.tar.gz"]
    for jour, attendu in ((8, 1), (10, 0)):
        depuis = datetime(2026, 12, jour, 1, tzinfo=UTC)
        res = lancer(jorf, source("jorf"), depuis, serveur_jorf(noms, []))
        assert len(res.articles) == attendu


def test_jorf_elements_fautifs_ignores_sans_bloquer() -> None:
    nul = CYBER.replace(b"</TITREFULL>", b"\x00</TITREFULL>")
    contenu = archive_tar(
        (CHEMIN + "JORFTEXT000000000001.xml", b"<TEXTE_VERSION><META>"),  # mal formé
        (
            CHEMIN + "JORFTEXT000000000002.xml",
            CYBER.replace(b"2026-12-06</DATE_PUBLI>", b"demain</DATE_PUBLI>"),
        ),
        (CHEMIN + "JORFTEXT000000000003.xml", nul),
        (
            CHEMIN + "JORFTEXT000000000004.xml",
            '<!DOCTYPE a [<!ENTITY x "y">]><a/>'.encode("utf-16"),
        ),
        (CHEMIN + "JORFTEXT000055195999.xml", CYBER),
    )
    arts, ignores = lire_archive(contenu)
    assert [a.url[-12:] for a in arts] == ["000055195999"]
    assert ignores == 4


def test_jorf_archive_corrompue_comptee_et_source_continue() -> None:
    res = lancer(
        jorf, source("jorf"), datetime(2026, 12, 6, tzinfo=UTC),
        serveur_jorf(["JORF_20261206-003000.tar.gz"], [], contenu=b"pas du gzip"),
    )  # fmt: skip
    assert res.articles == [] and res.ignores == 1
    assert res.depuis == datetime(2026, 12, 6, 0, 30, tzinfo=UTC)

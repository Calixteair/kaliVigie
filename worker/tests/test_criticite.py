from pathlib import Path

import psycopg
import pytest

from kalivigie_worker import inventaire as inv
from kalivigie_worker.config import Config
from kalivigie_worker.criticite import concerne, criticite, produits_concernes, urgent
from kalivigie_worker.fiabilite import evaluer
from kalivigie_worker.inventaire import Produit

MIGRATIONS = Path(__file__).resolve().parents[2] / "db" / "migrations"
CONFIG = Config(database_url="postgresql://x/y", migrations_dir=Path("."))


@pytest.mark.parametrize(
    ("cvss", "exploitee", "attendu"),
    [
        (None, False, None),
        (None, True, "elevee"),
        (10.0, True, "critique"),
        (9.0, True, "critique"),
        (8.99, True, "elevee"),
        (9.8, False, "elevee"),
        (7.0, False, "elevee"),
        (6.99, False, "moyenne"),
        (6.99, True, "moyenne"),
        (4.0, False, "moyenne"),
        (3.99, False, "faible"),
        (3.99, True, "faible"),
        (0.0, True, "faible"),
    ],
)
def test_niveaux_et_bornes(cvss: float | None, exploitee: bool, attendu: str | None) -> None:
    assert criticite(cvss, exploitee) == attendu


@pytest.mark.parametrize(
    ("cvss", "exploitee", "concerne_", "attendu"),
    [
        (9.8, True, False, False),  # critique mais non concernée : visible, pas d'alerte
        (9.8, True, True, True),  # critique et concernée
        (9.8, False, False, False),  # élevée mais non concernée
        (9.8, False, True, True),  # 2. élevée et concernée
        (None, True, True, True),  # élevée (exploitée, CVSS inconnu) et concernée
        (None, True, False, False),  # ajout KEV seul : pas urgent
        (5.0, True, True, True),  # 3. CVSS >= 4, exploitée, concernée
        (5.0, True, False, False),
        (5.0, False, True, False),  # concernée mais ni élevée ni exploitée
        (3.0, True, True, False),  # CVSS < 4
        (None, False, True, False),  # pas de criticité
    ],
)
def test_regles_d_urgence(
    cvss: float | None, exploitee: bool, concerne_: bool, attendu: bool
) -> None:
    assert urgent(criticite(cvss, exploitee), cvss, exploitee, concerne_) is attendu


INVENTAIRE = [Produit("Fortinet", ("FortiOS", "FortiGate")), Produit("Café Serveur")]


def test_concerne_alias_accents_et_casse() -> None:
    assert concerne([], ["Faille dans FORTIOS 7.x"], INVENTAIRE)
    assert concerne(["fortigate"], [], INVENTAIRE)
    assert concerne([], ["Correctif pour le cafe serveur"], INVENTAIRE)
    assert produits_concernes(["Fortinet"], ["Café Serveur"], INVENTAIRE) == [
        "Fortinet",
        "Café Serveur",
    ]


def test_concerne_mots_entiers_seulement() -> None:
    assert not concerne([], ["Fortinetique", "superfortios", "FortiOS2"], INVENTAIRE)
    assert concerne([], ["(FortiOS)", "FortiOS-7"], INVENTAIRE)
    assert not concerne([], ["Fortinet"], [])
    assert not concerne([], ["Fortinet"], [Produit(" ")])


def _sujet(db: psycopg.Connection, titres: list[str], cves: list[str]) -> int:
    source = db.execute(
        "insert into sources (url, nom, niveau, primaire)"
        " values ('https://s.example/f', 's', 'officiel', true)"
        " on conflict (url) do update set nom = 's' returning id"
    ).fetchone()[0]
    sid = db.execute("insert into sujets (titre) values ('S') returning id").fetchone()[0]
    for i, titre in enumerate(titres):
        aid = db.execute(
            "insert into articles (source_id, url, titre, empreinte)"
            " values (%s, %s, %s, 'e') returning id",
            (source, f"https://s.example/{sid}/{i}", titre),
        ).fetchone()[0]
        db.execute(
            "insert into sujet_articles (sujet_id, article_id, apporte) values (%s, %s, true)",
            (sid, aid),
        )
    for cve in cves:
        db.execute("insert into sujet_entites values (%s, 'cve', %s)", (sid, cve))
    return sid


def _info(db: psycopg.Connection, cve: str, cvss: float | None, kev: bool, rancon: bool = False):
    db.execute(
        "insert into cve_infos (cve, cvss, kev, rancongiciel, maj_le)"
        " values (%s, %s, %s, %s, now())",
        (cve, cvss, kev, rancon),
    )


def _lire(db: psycopg.Connection, sid: int):
    return db.execute(
        "select criticite, concerne, urgent_criticite, importance, criticite_raisons,"
        " fiabilite_raisons"
        " from sujets where id = %s",
        (sid,),
    ).fetchone()


def test_evaluation_de_bout_en_bout(db: psycopg.Connection) -> None:
    db.execute("insert into inventaire (produit, alias) values ('Fortinet', '{FortiOS}')")
    ext = _sujet(db, ["FortiOS : faille"], ["CVE-2026-1", "CVE-2026-2"])
    _info(db, "CVE-2026-1", 6.1, False)
    _info(db, "CVE-2026-2", 9.8, True, rancon=True)
    kev_seul = _sujet(db, ["Autre produit"], ["CVE-2026-3"])
    _info(db, "CVE-2026-3", None, True)
    sans_info = _sujet(db, ["Rien"], ["CVE-2026-4"])
    assert evaluer(db, [], CONFIG).evalues == 3

    crit, concerne_, urg, imp, raisons, fiab = _lire(db, ext)
    assert not any("Critique" in r or "concerne" in r for r in fiab)  # raisons séparées
    assert (crit, concerne_, urg) == ("critique", True, True)
    assert imp == pytest.approx(0.1 + 0.2 + 0.2)  # une source, primaire, urgence
    assert (
        "Critique : CVE-2026-2, CVSS 9,8, exploitée activement, utilisée par des rançongiciels"
        in raisons
    )
    assert "Te concerne : Fortinet (ton inventaire)" in raisons

    crit, concerne_, urg, imp, raisons, _ = _lire(db, kev_seul)
    assert (crit, concerne_, urg) == ("elevee", False, False)
    assert imp == pytest.approx(0.3)  # bonus source primaire seulement : ni urgent ni concerné
    assert "Élevée : CVE-2026-3, CVSS inconnu, exploitée activement" in raisons

    assert _lire(db, sans_info)[:3] == (None, False, False)


def test_changement_d_inventaire_reevalue_et_info_nvd_aussi(db: psycopg.Connection) -> None:
    sid = _sujet(db, ["FortiOS : faille"], ["CVE-2026-1"])
    _info(db, "CVE-2026-1", 7.5, False)
    evaluer(db, [], CONFIG)
    assert _lire(db, sid)[:3] == ("elevee", False, False)
    db.execute("insert into inventaire (produit) values ('FortiOS')")  # le trigger pose le marqueur
    evaluer(db, [], CONFIG)
    assert _lire(db, sid)[:3] == ("elevee", True, True)
    db.execute("update cve_infos set cvss = 3.0, maj_le = now() + interval '1 second'")
    assert evaluer(db, [], CONFIG).evalues == 1
    assert _lire(db, sid)[:3] == ("faible", True, False)


def test_une_cve_forte_non_exploitee_et_une_exploitee_faible_ne_se_melangent_pas(
    db: psycopg.Connection,
) -> None:
    sid = _sujet(db, ["Faille"], ["CVE-2026-1", "CVE-2026-2"])
    _info(db, "CVE-2026-1", 9.8, False)
    _info(db, "CVE-2026-2", 5.0, True)
    evaluer(db, [], CONFIG)
    crit, _, urg, _, raisons, _ = _lire(db, sid)
    assert (crit, urg) == ("elevee", False)  # et non « critique » (9,8 + exploitée)
    assert raisons == ["Élevée : CVE-2026-1, CVSS 9,8"]


def test_urgence_par_cve_ou_des_urgences(db: psycopg.Connection) -> None:
    db.execute("insert into inventaire (produit) values ('Fortinet')")
    sid = _sujet(db, ["Fortinet : faille"], ["CVE-2026-1", "CVE-2026-2"])
    _info(db, "CVE-2026-1", 3.0, False)
    _info(db, "CVE-2026-2", 5.0, True)  # CVSS >= 4, exploitée, concernée
    evaluer(db, [], CONFIG)
    crit, concerne_, urg, _, raisons, _ = _lire(db, sid)
    assert (crit, concerne_, urg) == ("moyenne", True, True)
    assert raisons[0] == "Moyenne : CVE-2026-2, CVSS 5,0, exploitée activement"


def test_sujet_sans_cve_pas_de_concerne_ni_de_criticite(db: psycopg.Connection) -> None:
    db.execute("insert into inventaire (produit) values ('Fortinet')")
    sid = _sujet(db, ["Fortinet annonce un produit"], [])
    evaluer(db, [], CONFIG)
    assert _lire(db, sid)[:3] == (None, False, False)


def test_urgence_llm_ignoree_pour_un_sujet_a_criticite(db: psycopg.Connection) -> None:
    sid = _sujet(db, ["Faille"], ["CVE-2026-1"])
    _info(db, "CVE-2026-1", 7.5, False)  # élevée, non concernée : pas urgent
    db.execute("update sujet_articles set urgent = true")
    evaluer(db, [], CONFIG)
    assert _lire(db, sid)[3] == pytest.approx(0.3)  # sans bonus d'urgence
    sans = _sujet(db, ["Autre"], [])
    db.execute("update sujet_articles set urgent = true where sujet_id = %s", (sans,))
    evaluer(db, [], CONFIG)
    assert _lire(db, sans)[3] == pytest.approx(0.5)  # hors CVE, l'urgence LLM compte


def _marqueur(db: psycopg.Connection):
    row = db.execute("select maj_le from worker_state where cle = 'inventaire_maj_le'").fetchone()
    return row and row[0]


def test_marqueur_pose_seulement_quand_une_ligne_change(db: psycopg.Connection) -> None:
    assert _marqueur(db) is None
    inv.retirer(db, "absent")
    assert _marqueur(db) is None
    inv.ajouter(db, "Fortinet", ["FortiOS"])
    premier = _marqueur(db)
    assert premier is not None
    inv.ajouter(db, "fortinet", ["FortiOS"])  # identique
    inv.ajouter(db, "Fortinet")  # alias conservés
    assert _marqueur(db) == premier
    inv.ajouter(db, "Fortinet", ["FortiGate"])
    assert _marqueur(db) > premier
    changé = _marqueur(db)
    inv.retirer(db, "Fortinet")
    assert _marqueur(db) > changé


def test_inventaire_reevalue_les_sujets_a_cve_seulement(db: psycopg.Connection) -> None:
    avec = _sujet(db, ["FortiOS : faille"], ["CVE-2026-1"])
    sans = _sujet(db, ["FortiOS : nouveau produit"], [])
    _info(db, "CVE-2026-1", 7.5, False)
    assert evaluer(db, [], CONFIG).evalues == 2
    assert evaluer(db, [], CONFIG).evalues == 0
    inv.ajouter(db, "FortiOS")
    assert evaluer(db, [], CONFIG).evalues == 1  # le sujet à CVE seul
    assert _lire(db, avec)[:3] == ("elevee", True, True)
    assert _lire(db, sans)[1] is False
    assert evaluer(db, [], CONFIG).evalues == 0


def test_migration_efface_l_urgence_kev_heritee() -> None:
    sql = (MIGRATIONS / "0005_criticite.sql").read_text()
    assert "connecteur = 'cisa_kev'" in sql and "set evalue_le = null" in sql


@pytest.mark.parametrize(
    ("titre", "attendu"),
    [
        ("Attackers go after exposed servers", False),
        ("Edge devices under attack", False),
        ("Red teams find the flaw", False),
        ("Crypto exchange hacked", False),
        ("Go developers urged to patch", False),  # casse respectée, mais aucun autre indice
        ("Microsoft patches Exchange zero-day", True),  # éditeur dans le même titre
        ("Microsoft\u00a0Exchange zero-day", True),  # alias long, espace insécable
        ("microsoft  exchange\u202fserver", True),
        ("golang 1.25 corrige une faille", True),
    ],
)
def test_noms_courants_exigent_casse_et_indice(titre: str, attendu: bool) -> None:
    inventaire = [
        Produit("Exchange", ("Microsoft Exchange",)),
        Produit("Edge", ("Microsoft Edge",)),
        Produit("Teams", ("Microsoft Teams",)),
        Produit("Go", ("golang",)),
    ]
    assert bool(produits_concernes([], [titre], inventaire)) is attendu


def test_terme_d_entite_ne_suffit_pas_pour_un_nom_courant() -> None:
    """Les termes viennent d'un repérage sans casse : « Red teams » donne le terme Teams."""
    assert not concerne(["Teams"], ["Red teams"], [Produit("Teams", ("Microsoft Teams",))])
    assert concerne(["Microsoft Teams"], [], [Produit("Teams", ("Microsoft Teams",))])


def test_espaces_normalises_des_deux_cotes() -> None:
    assert concerne([], ["Faille Microsoft\u00a0 Exchange"], [Produit("Microsoft  Exchange")])
    assert concerne([], ["Faille Microsoft Exchange"], [Produit("Microsoft\u00a0Exchange")])

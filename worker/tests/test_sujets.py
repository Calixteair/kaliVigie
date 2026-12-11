import json
import math
import os
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import psycopg
import pytest

from kalivigie_worker import migrations
from kalivigie_worker.db import connect
from kalivigie_worker.juge import ArticleJuge, CandidatJuge
from kalivigie_worker.llm import BudgetDepasse, LlmError
from kalivigie_worker.packs import Pack
from kalivigie_worker.sujets import (
    LOCK_ANALYSE,
    LOCK_INTELLIGENCE,
    MAX_FORTS,
    Arbitrage,
    ReinitialisationRefusee,
    mettre_en_sommeil,
    moyenne_glissante,
    regrouper,
    reinitialiser,
    verrou,
    verrou_analyse,
)

MIGRATIONS = Path(__file__).resolve().parents[2] / "db" / "migrations"
DIM = 384
MODELE = "modele-test"


def vec(angle: float) -> list[float]:
    """Vecteur unitaire dans le plan des deux premiers axes : cosinus = cos(écart d'angle)."""
    v = [0.0] * DIM
    v[0], v[1] = math.cos(angle), math.sin(angle)
    return v


class VecEmbedder:
    """Vecteur choisi par titre (le texte encodé commence par le titre)."""

    def __init__(self, vecteurs: dict[str, list[float]]) -> None:
        self.vecteurs = vecteurs
        self.appels: list[int] = []

    def encode_passages(self, textes: list[str]) -> list[list[float]]:
        self.appels.append(len(textes))
        return [next(v for k, v in self.vecteurs.items() if t.startswith(k)) for t in textes]


@dataclass(frozen=True)
class Ent:
    forts: dict[str, tuple[str, ...]] = field(default_factory=dict)

    def to_json(self) -> str:
        return json.dumps({"forts": self.forts, "termes": []})


class VecExtracteur:
    def __init__(self, forts: dict[str, dict[str, tuple[str, ...]]]) -> None:
        self.forts = forts
        self.vus: list[set[str]] = []

    def extraire(self, titre: str, texte: str, pack_ids: set[str]) -> Ent:
        self.vus.append(pack_ids)
        return Ent(self.forts.get(titre, {}))


def pack(pack_id: str, fenetre: int, seuil: float | None = None) -> Pack:
    return Pack(pack_id, pack_id, 1, "", fenetre, False, (), {}, (), None, {"id": pack_id}, seuil)


PACKS = [pack("a", 14), pack("b", 60)]


@pytest.fixture
def db(conn: psycopg.Connection) -> psycopg.Connection:
    schema = conn.execute("select current_schema()").fetchone()[0]  # type: ignore[index]
    conn.execute("create extension if not exists vector schema public")
    conn.execute(f"set search_path = {schema}, public")
    migrations.migrate(conn, MIGRATIONS)
    for p in PACKS:
        conn.execute("insert into packs (id, nom, definition) values (%s, %s, '{}')", (p.id, p.id))
    # source 1 : pack a ; source 2 : pack b ; source 3 : packs a et b
    for i, packs in enumerate((["a"], ["b"], ["a", "b"]), start=1):
        conn.execute(
            "insert into sources (url, nom, niveau) values (%s, 'S', 'media')",
            (f"https://s{i}.example/f",),
        )
        for pk in packs:
            conn.execute(
                "insert into pack_sources (pack_id, source_id) "
                "select %s, id from sources where url = %s",
                (pk, f"https://s{i}.example/f"),
            )
    return conn


def article(db: psycopg.Connection, titre: str, source: int = 1, statut: str = "nouveau") -> int:
    row = db.execute(
        "insert into articles (source_id, url, titre, contenu, empreinte, statut) "
        "select id, %s, %s, '', %s, %s from sources where url = %s returning id",
        (f"https://x.example/{titre}", titre, titre, statut, f"https://s{source}.example/f"),
    ).fetchone()
    return row[0]  # type: ignore[index]


def passer(
    db: psycopg.Connection,
    vecteurs: dict[str, list[float]],
    forts: dict[str, dict[str, tuple[str, ...]]] | None = None,
    seuil: float = 0.8,
    limite: int = 200,
    arbitrage: Arbitrage | None = None,
    **options: Any,
):
    return regrouper(
        db,
        VecEmbedder(vecteurs),
        VecExtracteur(forts or {}),
        PACKS,
        seuil,
        limite,
        arbitrage=arbitrage,
        modele=MODELE,
        **options,
    )


def sujets(db: psycopg.Connection) -> list[tuple]:
    return db.execute("select id, titre, nb_articles, domaines from sujets order by id").fetchall()


def liens(db: psycopg.Connection) -> list[tuple[int, int]]:
    return db.execute("select sujet_id, article_id from sujet_articles order by 1, 2").fetchall()


def test_nouvel_article_cree_un_sujet(db: psycopg.Connection) -> None:
    a = article(db, "t1")
    report = passer(db, {"t1": vec(0)})
    assert (report.analyses, report.nouveaux_sujets, report.rattaches) == (1, 1, 1)
    assert sujets(db) == [(1, "t1", 1, ["a"])]
    assert liens(db) == [(1, a)]
    row = db.execute("select statut, analyse_le is not null, embedding is not null from articles")
    assert row.fetchone() == ("rattache", True, True)


def test_article_proche_rattache_et_centroide_mis_a_jour(db: psycopg.Connection) -> None:
    article(db, "t1")
    article(db, "t2")
    report = passer(db, {"t1": vec(0), "t2": vec(0.3)})  # cos(0.3) = 0.955 > 0.8
    assert (report.nouveaux_sujets, report.rattaches) == (1, 2)
    assert [(s[1], s[2]) for s in sujets(db)] == [("t1", 2)]
    centroide = db.execute("select centroide::text from sujets").fetchone()[0]  # type: ignore[index]
    x, y = (float(c) for c in centroide.strip("[]").split(",")[:2])
    assert math.atan2(y, x) == pytest.approx(0.15, abs=1e-3)
    assert math.hypot(x, y) == pytest.approx(1.0, abs=1e-4)


def test_seuil_non_atteint(db: psycopg.Connection) -> None:
    article(db, "t1")
    article(db, "t2")
    passer(db, {"t1": vec(0), "t2": vec(1.2)})  # cos(1.2) = 0.36
    assert len(sujets(db)) == 2


def test_entite_forte_partagee_sans_similarite(db: psycopg.Connection) -> None:
    article(db, "t1")
    article(db, "t2")
    cve = {"cve": ("CVE-2026-0001",)}
    passer(db, {"t1": vec(0), "t2": vec(2.0)}, {"t1": cve, "t2": cve})
    assert len(sujets(db)) == 1
    assert db.execute("select type, valeur from sujet_entites").fetchall() == [
        ("cve", "CVE-2026-0001")
    ]


def test_trop_d_entites_fortes_pas_de_rattachement(db: psycopg.Connection) -> None:
    article(db, "t1")
    article(db, "t2")
    cves = {"cve": tuple(f"CVE-2026-{i:04d}" for i in range(1, MAX_FORTS + 2))}
    passer(db, {"t1": vec(0), "t2": vec(2.0)}, {"t1": {"cve": cves["cve"][:1]}, "t2": cves})
    assert len(sujets(db)) == 2
    assert db.execute("select count(*) from sujet_entites").fetchone() == (1,)


def test_plafond_de_trois_sujets(db: psycopg.Connection) -> None:
    cves = [f"CVE-2026-{i:04d}" for i in range(MAX_FORTS)]
    vecteurs = {f"s{i}": vec(i * 1.3) for i in range(MAX_FORTS)}
    for i in range(MAX_FORTS):
        article(db, f"s{i}")
    passer(db, vecteurs, {f"s{i}": {"cve": (cves[i],)} for i in range(MAX_FORTS)})
    assert len(sujets(db)) == MAX_FORTS
    multi = article(db, "multi")
    passer(db, {"multi": vec(0.7)}, {"multi": {"cve": tuple(cves)}})
    assert len(sujets(db)) == MAX_FORTS
    assert len([a for _, a in liens(db) if a == multi]) == MAX_FORTS


def test_domaines_disjoints(db: psycopg.Connection) -> None:
    article(db, "t1", source=1)
    article(db, "t2", source=2)
    passer(db, {"t1": vec(0), "t2": vec(0)})
    assert len(sujets(db)) == 2


def test_domaines_unis_au_rattachement(db: psycopg.Connection) -> None:
    article(db, "t1", source=1)
    article(db, "t2", source=3)  # a et b
    passer(db, {"t1": vec(0), "t2": vec(0.1)})
    assert [(s[2], s[3]) for s in sujets(db)] == [(2, ["a", "b"])]


def test_hors_fenetre(db: psycopg.Connection) -> None:
    article(db, "t1")
    passer(db, {"t1": vec(0)})
    db.execute("update sujets set derniere_activite_le = now() - interval '15 days'")  # a : 14 j
    article(db, "t2")
    passer(db, {"t2": vec(0)})
    assert len(sujets(db)) == 2


def test_dans_la_fenetre_du_plus_grand_pack(db: psycopg.Connection) -> None:
    article(db, "t1", source=3)
    passer(db, {"t1": vec(0)})
    db.execute("update sujets set derniere_activite_le = now() - interval '40 days'")  # b : 60 j
    article(db, "t2", source=3)
    passer(db, {"t2": vec(0)})
    assert len(sujets(db)) == 1


def test_article_ecarte_analyse_sans_rattachement(db: psycopg.Connection) -> None:
    article(db, "t1", statut="ecarte")
    report = passer(db, {"t1": vec(0)})
    assert (report.analyses, report.ecartes, report.rattaches) == (1, 1, 0)
    assert sujets(db) == []
    row = db.execute("select statut, analyse_le is not null, embedding is not null from articles")
    assert row.fetchone() == ("ecarte", True, True)


def test_une_erreur_ne_bloque_pas_les_autres(db: psycopg.Connection) -> None:
    article(db, "t1")
    article(db, "t2")
    article(db, "t3")
    mauvais = vec(0)[:10]  # dimension invalide : l'écriture échoue
    report = passer(db, {"t1": vec(0), "t2": mauvais, "t3": vec(2.0)})
    assert (report.analyses, report.erreurs) == (2, 1)
    assert [s[1] for s in sujets(db)] == ["t1", "t3"]
    attente = db.execute("select titre from articles where analyse_le is null").fetchall()
    assert attente == [("t2",)]


def test_limite_et_ordre(db: psycopg.Connection) -> None:
    for i in range(3):
        article(db, f"t{i}")
    embedder = VecEmbedder({f"t{i}": vec(i * 2.0) for i in range(3)})
    report = regrouper(db, embedder, VecExtracteur({}), PACKS, 0.8, limite=2)
    assert report.analyses == 2
    assert embedder.appels == [2]  # un seul lot d'embeddings
    assert db.execute("select titre from articles where analyse_le is null").fetchall() == [("t2",)]


def test_idempotence(db: psycopg.Connection) -> None:
    article(db, "t1")
    article(db, "t2")
    vecteurs = {"t1": vec(0), "t2": vec(0.2)}
    passer(db, vecteurs)
    avant = (sujets(db), liens(db))
    report = passer(db, vecteurs)
    assert (report.analyses, report.erreurs) == (0, 0)
    assert (sujets(db), liens(db)) == avant


def test_mise_en_sommeil(db: psycopg.Connection) -> None:
    article(db, "ancien_a", source=1)
    article(db, "vieux_ab", source=3)
    article(db, "recent", source=1)
    passer(db, {"ancien_a": vec(0), "vieux_ab": vec(2.0), "recent": vec(4.0)})
    db.execute("update sujets set derniere_activite_le = now() - interval '20 days' where id < 3")
    assert mettre_en_sommeil(db, PACKS) == 1  # a : 14 j dépassés ; a+b : 60 j non dépassés
    etats = db.execute("select titre, etat from sujets order by id").fetchall()
    assert etats == [("ancien_a", "dormant"), ("vieux_ab", "actif"), ("recent", "actif")]
    assert mettre_en_sommeil(db, PACKS) == 0


def test_sommeil_exclut_les_dormants_du_regroupement(db: psycopg.Connection) -> None:
    article(db, "t1")
    passer(db, {"t1": vec(0)})
    db.execute("update sujets set etat = 'dormant'")
    article(db, "t2")
    passer(db, {"t2": vec(0)})
    assert len(sujets(db)) == 2


def test_moyenne_glissante_renormalisee() -> None:
    res = moyenne_glissante([1.0, 0.0], 3, [0.0, 1.0])
    assert math.hypot(*res) == pytest.approx(1.0)
    assert res[0] > res[1]


def test_embedding_existant_reutilise(db: psycopg.Connection) -> None:
    a1 = article(db, "t1")
    article(db, "t2")
    stocke = f"[{','.join(repr(x) for x in vec(0.5))}]"
    db.execute(
        "update articles set embedding = %s::vector, embedding_modele = %s where id = %s",
        (stocke, MODELE, a1),
    )
    embedder = VecEmbedder({"t1": vec(2.0), "t2": vec(2.0)})
    regrouper(db, embedder, VecExtracteur({}), PACKS, 0.8, modele=MODELE)
    assert embedder.appels == [1]  # seul t2 est encodé
    x, y = (
        float(c)
        for c in db.execute("select embedding::text from articles where id = %s", (a1,))
        .fetchone()[0]  # type: ignore[index]
        .strip("[]")
        .split(",")[:2]
    )
    assert math.atan2(y, x) == pytest.approx(0.5, abs=1e-3)


def test_reinitialiser_garde_embeddings_et_entites(db: psycopg.Connection) -> None:
    article(db, "t1")
    article(db, "t2", statut="ecarte")
    cve = {"cve": ("CVE-2026-0001",)}
    passer(db, {"t1": vec(0), "t2": vec(0)}, {"t1": cve})
    assert reinitialiser(db) == 2
    assert sujets(db) == [] and liens(db) == []
    assert db.execute("select count(*) from sujet_entites").fetchone() == (0,)
    rows = db.execute(
        "select statut, analyse_le is null, embedding is not null, entites is not null "
        "from articles order by id"
    ).fetchall()
    assert rows == [("nouveau", True, True, True), ("ecarte", True, True, True)]
    embedder = VecEmbedder({})
    report = regrouper(db, embedder, VecExtracteur({"t1": cve}), PACKS, 0.8, modele=MODELE)
    assert (report.analyses, embedder.appels) == (2, [])


def test_seuil_propre_au_pack(db: psycopg.Connection) -> None:
    article(db, "t1")
    article(db, "t2")
    stricts = [pack("a", 14, 0.99), pack("b", 60)]
    regrouper(db, VecEmbedder({"t1": vec(0), "t2": vec(0.3)}), VecExtracteur({}), stricts, 0.8)
    assert len(sujets(db)) == 2  # cos 0,955 < 0,99 du pack a


def test_motif_de_pack_ne_rattache_pas_seul(db: psycopg.Connection) -> None:
    article(db, "t1")
    article(db, "t2")
    produit = {"motif:a": ("Claude Opus",)}
    passer(db, {"t1": vec(0), "t2": vec(2.0)}, {"t1": produit, "t2": produit})
    assert len(sujets(db)) == 2


def test_date_de_publication_fixe_la_fenetre(db: psycopg.Connection) -> None:
    for titre, jours in (("t1", 40), ("t2", 0)):
        a = article(db, titre)
        db.execute(
            "update articles set publie_le = now() - make_interval(days => %s) where id = %s",
            (jours, a),
        )
    passer(db, {"t1": vec(0), "t2": vec(0)})  # même vecteur, 40 jours d'écart, fenêtre de 14
    assert len(sujets(db)) == 2


def test_centrage_ignore_la_similarite_sur_petit_corpus(db: psycopg.Connection) -> None:
    article(db, "t1")
    article(db, "t2")
    embedder = VecEmbedder({"t1": vec(0), "t2": vec(0.1)})
    regrouper(db, embedder, VecExtracteur({}), PACKS, 0.0, centrer=True)
    assert len(sujets(db)) == 2  # moins de MIN_CENTRAGE embeddings : entités seules


def test_centrage_sur_grand_corpus(db: psycopg.Connection, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("kalivigie_worker.sujets.MIN_CENTRAGE", 4)
    titres = ["t1", "t2", "t3", "t4"]
    for t in titres:
        article(db, t)
    angles = {"t1": 0.0, "t2": 0.05, "t3": 1.5, "t4": 1.55}
    regrouper(
        db,
        VecEmbedder({t: vec(a) for t, a in angles.items()}),
        VecExtracteur({}),
        PACKS,
        0.5,
        centrer=True,
    )
    assert [s[2] for s in sujets(db)] == [2, 2]


class FauxJuge:
    """Juge scripté : renvoie `choix` (ou lève `erreur`) et garde ce qu'on lui a montré."""

    def __init__(self, choix: int | None = None, erreur: Exception | None = None) -> None:
        self.choix = choix
        self.erreur = erreur
        self.vus: list[tuple[ArticleJuge, list[CandidatJuge]]] = []

    def __call__(self, article: ArticleJuge, candidats: list[CandidatJuge]) -> int | None:
        self.vus.append((article, candidats))
        if self.erreur:
            raise self.erreur
        return self.choix


def hybride(juge: FauxJuge | None, candidat: float = 0.5, auto: float = 1.0) -> Arbitrage:
    return Arbitrage(juge, candidat, auto)


def deux_sujets(db: psycopg.Connection) -> dict[str, list[float]]:
    """Deux sujets existants (angles 0 et 1,0 rad) ; renvoie les vecteurs des articles."""
    vecteurs = {"p0": vec(0.0), "p1": vec(1.0)}
    article(db, "p0")
    article(db, "p1")
    passer(db, vecteurs, seuil=0.9)
    assert len(sujets(db)) == 2
    return vecteurs


def test_juge_rattache_au_candidat_choisi(db: psycopg.Connection) -> None:
    vecteurs = deux_sujets(db)
    a = article(db, "n")
    juge = FauxJuge(choix=1)
    report = passer(db, {**vecteurs, "n": vec(0.6)}, seuil=0.99, arbitrage=hybride(juge))
    assert (report.juges, report.replis, report.nouveaux_sujets) == (1, 0, 0)
    (vu, proposes) = juge.vus[0]
    assert vu.titre == "n" and vu.id == a
    assert [c.titre for c in proposes] == [
        "p1",
        "p0",
    ]  # triés par similarité, 0,6 est plus près de 1,0
    assert proposes[0].recents == ("p1",)
    assert (proposes[1].sujet_id, a) in liens(db)  # choix 1 = deuxième candidat


def test_juge_null_cree_un_nouveau_sujet(db: psycopg.Connection) -> None:
    vecteurs = deux_sujets(db)
    article(db, "n")
    report = passer(db, {**vecteurs, "n": vec(0.6)}, seuil=0.0, arbitrage=hybride(FauxJuge(None)))
    assert (report.juges, report.nouveaux_sujets) == (1, 1)
    assert len(sujets(db)) == 3


def test_entites_fortes_sans_juge(db: psycopg.Connection) -> None:
    article(db, "a")
    article(db, "b")
    juge = FauxJuge(choix=None)
    forts = {"a": {"cve": ("CVE-2026-1",)}, "b": {"cve": ("CVE-2026-1",)}}
    report = passer(db, {"a": vec(0), "b": vec(2)}, forts, arbitrage=hybride(juge))
    assert juge.vus == []
    assert (report.nouveaux_sujets, report.juges) == (1, 0)
    assert len(sujets(db)) == 1


def test_sous_le_seuil_candidat_pas_de_juge(db: psycopg.Connection) -> None:
    vecteurs = deux_sujets(db)
    article(db, "n")
    juge = FauxJuge(choix=0)
    passer(db, {**vecteurs, "n": vec(3.0)}, arbitrage=hybride(juge, candidat=0.9))
    assert juge.vus == []
    assert len(sujets(db)) == 3


def test_seuil_auto_rattache_sans_juge(db: psycopg.Connection) -> None:
    vecteurs = deux_sujets(db)
    a = article(db, "n")
    juge = FauxJuge(choix=None)
    report = passer(db, {**vecteurs, "n": vec(0.05)}, arbitrage=hybride(juge, auto=0.95))
    assert (report.auto, report.juges, juge.vus) == (1, 0, [])
    assert a in [art for _s, art in liens(db)]
    assert len(sujets(db)) == 2


def test_candidat_compare_a_l_article_le_plus_proche(db: psycopg.Connection) -> None:
    """Sujet étalé : centroïde à 0,94 (sous le seuil), article proche à 1,0 (au-dessus)."""
    article(db, "a")
    article(db, "b")
    passer(db, {"a": vec(0.0), "b": vec(0.7)}, seuil=0.7)
    assert len(sujets(db)) == 1
    article(db, "n")
    juge = FauxJuge(choix=0)
    passer(db, {"n": vec(0.7)}, seuil=1.0, arbitrage=hybride(juge, candidat=0.97))
    assert len(juge.vus) == 1
    assert len(sujets(db)) == 1


def test_repli_local_si_le_budget_est_depasse(db: psycopg.Connection) -> None:
    vecteurs = deux_sujets(db)
    article(db, "proche")
    article(db, "loin")
    juge = FauxJuge(erreur=BudgetDepasse("plafond"))
    nouveaux = {"proche": vec(0.05), "loin": vec(2.0)}
    report = passer(db, {**vecteurs, **nouveaux}, seuil=0.9, arbitrage=hybride(juge, candidat=0.0))
    assert report.replis == 2 and report.juges == 0
    assert (report.rattaches, report.nouveaux_sujets) == (2, 1)  # proche rattaché, loin nouveau
    assert len(sujets(db)) == 3


def test_sans_juge_repli_local_compte(db: psycopg.Connection) -> None:
    vecteurs = deux_sujets(db)
    article(db, "proche")
    article(db, "moyen")
    nouveaux = {"proche": vec(0.05), "moyen": vec(2.2)}
    report = passer(db, {**vecteurs, **nouveaux}, seuil=0.9, arbitrage=hybride(None, candidat=0.0))
    assert report.replis == 2
    assert len(sujets(db)) == 3


def sujet_a_deux_cve(db: psycopg.Connection) -> None:
    article(db, "a")
    passer(db, {"a": vec(0)}, {"a": {"cve": ("CVE-2026-1", "CVE-2026-2")}})


def test_entite_non_nette_passe_par_le_juge(db: psycopg.Connection) -> None:
    sujet_a_deux_cve(db)
    article(db, "b")
    juge = FauxJuge(choix=None)
    report = passer(db, {"b": vec(2)}, {"b": {"cve": ("CVE-2026-1",)}}, arbitrage=hybride(juge))
    assert len(juge.vus) == 1 and [c.titre for c in juge.vus[0][1]] == ["a"]
    assert (report.juges, report.nouveaux_sujets) == (1, 1)
    assert len(sujets(db)) == 2


def test_entite_non_nette_juge_d_accord(db: psycopg.Connection) -> None:
    sujet_a_deux_cve(db)
    article(db, "b")
    report = passer(
        db, {"b": vec(2)}, {"b": {"cve": ("CVE-2026-1",)}}, arbitrage=hybride(FauxJuge(choix=0))
    )
    assert (report.juges, report.nouveaux_sujets) == (1, 0)
    assert len(sujets(db)) == 1


def test_entite_non_nette_repli_sans_juge_ou_erreur(db: psycopg.Connection) -> None:
    sujet_a_deux_cve(db)
    article(db, "b")
    article(db, "c")
    forts = {"b": {"cve": ("CVE-2026-1",)}, "c": {"cve": ("CVE-2026-2",)}}
    erreur = FauxJuge(erreur=BudgetDepasse("plafond"))
    report = passer(db, {"b": vec(2), "c": vec(3)}, forts, arbitrage=hybride(erreur))
    assert (report.replis, report.nouveaux_sujets) == (2, 0)  # rattachement direct, comme avant
    article(db, "d")
    passer(db, {"d": vec(4)}, {"d": {"cve": ("CVE-2026-1",)}}, arbitrage=hybride(None))
    assert len(sujets(db)) == 1


# --- Juge hors transaction, concurrence, articles empoisonnés, arrêt ---


def test_juge_appele_hors_transaction(db: psycopg.Connection) -> None:
    vecteurs = deux_sujets(db)
    article(db, "n")
    etats: list[object] = []

    def juge(_a: ArticleJuge, _c: list[CandidatJuge]) -> int | None:
        etats.append(db.info.transaction_status)
        return None

    passer(db, {**vecteurs, "n": vec(0.6)}, seuil=0.99, arbitrage=hybride(juge))  # type: ignore[arg-type]
    assert etats == [psycopg.pq.TransactionStatus.IDLE]


class ExtracteurPiege(VecExtracteur):
    """Extracteur qui exécute une action (autre processus, panne) pendant l'extraction."""

    def __init__(self, action: Any, titres: set[str]) -> None:
        super().__init__({})
        self.action, self.titres = action, titres

    def extraire(self, titre: str, texte: str, pack_ids: set[str]) -> Ent:
        if titre in self.titres:
            self.action(titre)
        return super().extraire(titre, texte, pack_ids)


def test_article_pris_par_un_autre_processus_est_abandonne(db: psycopg.Connection) -> None:
    article(db, "t1")
    article(db, "t2")

    def concurrent(titre: str) -> None:
        db.execute("update articles set analyse_le = now() where titre = %s", (titre,))

    report = regrouper(
        db,
        VecEmbedder({"t1": vec(0), "t2": vec(2.0)}),
        ExtracteurPiege(concurrent, {"t1"}),
        PACKS,
        0.8,
        modele=MODELE,
    )
    assert (report.analyses, report.abandonnes, report.erreurs) == (1, 1, 0)
    assert [s[1] for s in sujets(db)] == ["t2"]
    row = db.execute("select embedding is null, statut from articles where titre = 't1'")
    assert row.fetchone() == (True, "nouveau")  # rien écrit pour l'article perdu


def test_verrou_analyse_exclusif(db: psycopg.Connection) -> None:
    autre = connect(os.environ["DATABASE_URL"])
    try:
        with verrou_analyse(db) as premier, verrou_analyse(autre) as second:
            assert (premier, second) == (True, False)
        with verrou_analyse(autre) as apres:
            assert apres  # relâché à la sortie
    finally:
        autre.close()


def echecs(db: psycopg.Connection, titre: str) -> tuple:
    return db.execute(
        "select analyse_echecs, statut, analyse_le is not null from articles where titre = %s",
        (titre,),
    ).fetchone()  # type: ignore[return-value]


def passer_en_panne(db: psycopg.Connection, vecteurs: dict[str, list[float]]):
    def panne(_titre: str) -> None:
        raise RuntimeError("extraction impossible")

    return regrouper(
        db,
        VecEmbedder(vecteurs),
        ExtracteurPiege(panne, {"poison"}),
        PACKS,
        0.8,
        modele=MODELE,
    )


def test_article_empoisonne_finit_en_erreur(db: psycopg.Connection) -> None:
    article(db, "poison")
    article(db, "sain")
    vecteurs = {"poison": vec(0), "sain": vec(2.0)}
    for essai in (1, 2):
        report = passer_en_panne(db, vecteurs)
        assert echecs(db, "poison") == (essai, "nouveau", False)
        assert report.erreurs == 1
    passer_en_panne(db, vecteurs)
    assert echecs(db, "poison") == (3, "erreur", True)
    report = passer_en_panne(db, vecteurs)  # plus rien en attente : la file n'est plus bloquée
    assert (report.analyses, report.erreurs) == (0, 0)
    assert [s[1] for s in sujets(db)] == ["sain"]


def test_echec_d_ecriture_ne_laisse_rien(db: psycopg.Connection) -> None:
    article(db, "t1")
    passer(db, {"t1": vec(0)[:10]})
    assert echecs(db, "t1") == (1, "nouveau", False)
    assert sujets(db) == [] and liens(db) == []


def test_arret_entre_les_articles(db: psycopg.Connection) -> None:
    for i in range(4):
        article(db, f"t{i}")
    restants = iter([False, False, True])
    report = passer(db, {f"t{i}": vec(i * 2.0) for i in range(4)}, arret=lambda: next(restants))
    assert report.analyses == 2
    assert db.execute("select count(*) from articles where analyse_le is null").fetchone() == (2,)


def test_juge_qui_echoue_toujours_passage_borne(db: psycopg.Connection) -> None:
    vecteurs = deux_sujets(db)
    for i in range(6):
        article(db, f"n{i}")
    juge = FauxJuge(erreur=LlmError("hors service"))
    appels = iter(range(100))
    report = passer(
        db,
        {**vecteurs, **{f"n{i}": vec(0.5) for i in range(6)}},
        seuil=0.99,
        arbitrage=hybride(juge),
        arret=lambda: next(appels) >= 3,
    )
    assert (report.analyses, report.erreurs, len(juge.vus)) == (3, 0, 3)
    assert report.replis == 3


def test_client_ferme_repli_local_sans_appel_ni_journal(
    db: psycopg.Connection, caplog: pytest.LogCaptureFixture
) -> None:
    vecteurs = deux_sujets(db)
    for i in range(3):
        article(db, f"n{i}")
    juge = FauxJuge(choix=0)
    arbitrage = Arbitrage(juge, 0.5, 1.0, ferme=lambda: True)
    with caplog.at_level("WARNING"):
        report = passer(
            db,
            {**vecteurs, **{f"n{i}": vec(0.6) for i in range(3)}},
            seuil=0.99,
            arbitrage=arbitrage,
        )
    assert (juge.vus, report.juges, report.replis) == ([], 0, 3)
    assert not [r for r in caplog.records if r.levelname != "INFO"]


def test_client_ferme_entites_rattachement_direct(db: psycopg.Connection) -> None:
    sujet_a_deux_cve(db)
    article(db, "n")
    juge = FauxJuge(choix=0)
    report = passer(
        db,
        {"n": vec(3.0)},
        {"n": {"cve": ("CVE-2026-1",)}},
        arbitrage=Arbitrage(juge, ferme=lambda: True),
    )
    assert (juge.vus, report.replis) == ([], 1)
    assert [s[2] for s in sujets(db)] == [2]


# --- Réinitialisation protégée ---


def test_reinitialiser_refuse_avec_donnees_utilisateur(db: psycopg.Connection) -> None:
    article(db, "t1")
    passer(db, {"t1": vec(0)})
    db.execute("insert into users (oidc_sub) values ('u')")
    db.execute("insert into votes (user_id, sujet_id, valeur) select 1, id, 1 from sujets")
    with pytest.raises(ReinitialisationRefusee, match="votes"):
        reinitialiser(db)
    assert len(sujets(db)) == 1


@pytest.mark.parametrize("table", ["feedback", "notifications"])
def test_reinitialiser_refuse_feedback_et_notifications(db: psycopg.Connection, table: str) -> None:
    article(db, "t1")
    passer(db, {"t1": vec(0)})
    db.execute("insert into users (oidc_sub) values ('u')")
    if table == "feedback":
        db.execute("insert into feedback (user_id, sujet_id, type) select 1, id, 'lu' from sujets")
    else:
        db.execute(
            "insert into notifications (user_id, sujet_id, canal, type) "
            "select 1, id, 'ntfy', 'digest' from sujets"
        )
    with pytest.raises(ReinitialisationRefusee, match=table):
        reinitialiser(db)


def test_reinitialiser_refuse_pendant_une_analyse(db: psycopg.Connection) -> None:
    article(db, "t1")
    passer(db, {"t1": vec(0)})
    autre = connect(os.environ["DATABASE_URL"])
    try:
        with verrou_analyse(autre), pytest.raises(ReinitialisationRefusee, match="analyse"):
            reinitialiser(db)
    finally:
        autre.close()
    assert len(sujets(db)) == 1


def test_reinitialiser_refuse_pendant_un_passage_d_intelligence(db: psycopg.Connection) -> None:
    article(db, "t1")
    passer(db, {"t1": vec(0)})
    autre = connect(os.environ["DATABASE_URL"])
    try:
        with (
            verrou(autre, LOCK_INTELLIGENCE),
            pytest.raises(ReinitialisationRefusee, match="intelligence"),
        ):
            reinitialiser(db)
    finally:
        autre.close()
    assert len(sujets(db)) == 1
    with verrou(db, LOCK_ANALYSE) as obtenu:  # les deux verrous ont été relâchés
        assert obtenu


def test_reinitialiser_remet_les_articles_en_erreur_a_zero(db: psycopg.Connection) -> None:
    article(db, "poison")
    for _ in range(3):
        passer_en_panne(db, {"poison": vec(0)})
    assert reinitialiser(db) == 1
    assert echecs(db, "poison") == (0, "nouveau", False)


# --- Fenêtre bornée, dates aberrantes, sommeil, centre du corpus ---


def test_fenetre_bornee_avant_le_premier_article(db: psycopg.Connection) -> None:
    for titre, jours in (("recent", 0), ("vieux", 40)):
        a = article(db, titre)
        db.execute(
            "update articles set publie_le = now() - make_interval(days => %s) where id = %s",
            (jours, a),
        )
    # le plus ancien est traité d'abord : on simule un rattrapage dans le désordre
    passer(db, {"recent": vec(0), "vieux": vec(0)}, limite=1)
    article(db, "avant")
    db.execute("update articles set publie_le = now() - interval '40 days' where titre = 'avant'")
    passer(db, {"recent": vec(0), "vieux": vec(0), "avant": vec(0)})
    assert len(sujets(db)) == 2  # 40 jours avant la première activité, fenêtre de 14 : à part


def test_article_plus_ancien_dans_la_fenetre_rattache(db: psycopg.Connection) -> None:
    for titre, jours in (("t1", 0), ("t2", 5)):
        a = article(db, titre)
        db.execute(
            "update articles set publie_le = now() - make_interval(days => %s) where id = %s",
            (jours, a),
        )
    passer(db, {"t1": vec(0), "t2": vec(0.1)}, limite=1)  # t2 (le plus ancien) d'abord
    assert [s[2] for s in sujets(db)] == [1]
    article(db, "t3")
    db.execute("update articles set publie_le = now() - interval '12 days' where titre = 't3'")
    passer(db, {"t1": vec(0), "t2": vec(0.1), "t3": vec(0.05)})
    assert [s[2] for s in sujets(db)] == [3]
    dates = db.execute("select premiere_activite_le < derniere_activite_le from sujets")
    assert dates.fetchone() == (True,)


@pytest.mark.parametrize(
    "publie_le",
    [None, datetime.now(UTC) + timedelta(days=10), datetime(1999, 12, 31, tzinfo=UTC)],
    ids=["absente", "future", "avant_2000"],
)
def test_date_aberrante_remplacee_par_la_collecte(
    db: psycopg.Connection, publie_le: datetime | None
) -> None:
    a = article(db, "t1")
    db.execute(
        "update articles set collecte_le = now() - interval '5 days', publie_le = %s where id = %s",
        (publie_le, a),
    )
    passer(db, {"t1": vec(0)})
    ecart = db.execute("select now() - derniere_activite_le from sujets").fetchone()[0]  # type: ignore[index]
    assert 4.9 < ecart.total_seconds() / 86400 < 5.1


def test_pas_de_sommeil_pendant_un_rattrapage(db: psycopg.Connection) -> None:
    article(db, "t1")
    passer(db, {"t1": vec(0)})
    db.execute("update sujets set derniere_activite_le = now() - interval '90 days'")
    article(db, "en_attente")
    assert mettre_en_sommeil(db, PACKS) == 0
    assert db.execute("select etat from sujets").fetchone() == ("actif",)
    db.execute("update articles set analyse_le = now() where analyse_le is null")
    assert mettre_en_sommeil(db, PACKS) == 1


def centre(db: psycopg.Connection) -> dict:
    return db.execute("select valeur from worker_state where cle = 'centre_corpus'").fetchone()[0]  # type: ignore[index]


def test_centre_du_corpus_stocke_et_reutilise(
    db: psycopg.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("kalivigie_worker.sujets.MIN_CENTRAGE", 4)
    for i in range(4):
        article(db, f"t{i}")
    article(db, "doublon", statut="ecarte")
    vecteurs = {f"t{i}": vec(i * 0.5) for i in range(4)} | {"doublon": vec(3.0)}
    passer(db, vecteurs, centrer=True)
    etat = centre(db)
    assert (etat["nb"], etat["modele"], len(etat["vecteur"])) == (4, MODELE, DIM)  # sans l'écarté
    article(db, "t4")
    passer(db, {**vecteurs, "t4": vec(2.0)}, centrer=True)
    assert centre(db)["nb"] == 4  # moins d'une heure : pas de nouveau calcul
    db.execute("update worker_state set maj_le = now() - interval '2 hours'")
    article(db, "t5")
    passer(db, {**vecteurs, "t4": vec(2.0), "t5": vec(2.5)}, centrer=True)
    assert centre(db)["nb"] == 6


def test_centre_et_embeddings_ne_melangent_pas_les_modeles(
    db: psycopg.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("kalivigie_worker.sujets.MIN_CENTRAGE", 2)
    for i in range(2):
        article(db, f"t{i}")
    vecteurs = {f"t{i}": vec(i * 0.5) for i in range(2)}
    passer(db, vecteurs, centrer=True)
    assert centre(db)["modele"] == MODELE
    reinitialiser(db)
    embedder = VecEmbedder(vecteurs)
    regrouper(db, embedder, VecExtracteur({}), PACKS, 0.8, centrer=True, modele="autre")
    assert embedder.appels == [2]  # embeddings d'un autre modèle : recalculés
    etat = centre(db)
    assert (etat["modele"], etat["nb"]) == ("autre", 2)
    models = db.execute("select distinct embedding_modele from articles").fetchall()
    assert models == [("autre",)]

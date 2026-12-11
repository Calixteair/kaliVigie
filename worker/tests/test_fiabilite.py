import logging
from pathlib import Path

import psycopg
import pytest

from kalivigie_worker.config import Config
from kalivigie_worker.fiabilite import (
    SourceInfo,
    camp,
    cle_independance,
    evaluer,
    fiabilite,
    importance,
)
from kalivigie_worker.packs import Pack


def src(
    cle: str = "a.example",
    niveau: str = "media",
    *,
    primaire: bool = False,
    origine: str | None = None,
    nom: str = "S",
) -> SourceInfo:
    return SourceInfo(nom, niveau, primaire, origine, cle)


def test_source_unique_media_rouge() -> None:
    couleur, raisons = fiabilite([src()])
    assert couleur == "rouge"
    assert "une seule source" in raisons and "ni officielle ni de référence" in raisons


def test_source_unique_de_reference_orange() -> None:
    assert fiabilite([src(niveau="reference")])[0] == "orange"


def test_primaire_officielle_verte() -> None:
    couleur, raisons = fiabilite([src(niveau="officiel", primaire=True, nom="CERT-FR")])
    assert couleur == "verte"
    assert "source primaire officielle (CERT-FR)" in raisons


def test_primaire_de_reference_verte() -> None:
    couleur, raisons = fiabilite([src(niveau="reference", primaire=True, nom="Have I Been Pwned")])
    assert couleur == "verte"
    assert "source primaire de référence (Have I Been Pwned)" in raisons
    assert not any("officielle" in r for r in raisons)


def test_primaire_de_reference_contradiction_rouge() -> None:
    sources = [src(niveau="reference", primaire=True)]
    assert fiabilite(sources, contradiction=True)[0] == "rouge"


def test_primaire_de_reference_geopolitique_une_seule_partie_plafonnee() -> None:
    sources = [src("a", "reference", primaire=True, origine="média privé UA")]
    couleur, raisons = fiabilite(sources, domaines=["geopolitique"])
    assert couleur == "orange"
    assert any("une seule partie" in r for r in raisons)


def test_officiel_non_primaire_seul_orange() -> None:
    assert fiabilite([src(niveau="officiel")])[0] == "orange"


def test_trois_sources_independantes_dont_une_de_reference_verte() -> None:
    sources = [src("a"), src("b", "reference"), src("c")]
    couleur, raisons = fiabilite(sources)
    assert couleur == "verte" and "3 sources indépendantes" in raisons


def test_trois_sources_sans_reference_orange() -> None:
    assert fiabilite([src("a"), src("b"), src("c")])[0] == "orange"


def test_groupe_partage_compte_une_fois() -> None:
    sources = [src("fmm", "reference"), src("fmm"), src("autre")]
    couleur, raisons = fiabilite(sources)
    assert couleur == "orange" and "2 sources indépendantes" in raisons


def test_deux_sources_d_un_meme_groupe_non_fiable_rouge() -> None:
    assert fiabilite([src("fmm"), src("fmm")])[0] == "rouge"


def test_contradiction_rouge_meme_avec_source_officielle() -> None:
    couleur, raisons = fiabilite([src(niveau="officiel", primaire=True)], contradiction=True)
    assert couleur == "rouge" and raisons[0] == "sources contradictoires"


def test_aucune_source() -> None:
    assert fiabilite([]) == ("orange", ["aucune source"])


@pytest.mark.parametrize(
    ("origine", "attendu"),
    [
        ("officiel RU", "RU"),
        ("agence d'État RU", "RU"),
        ("agence d’État UA", "UA"),
        ("média d'État CN", "CN"),
        ("média public FR", "FR"),
        ("média privé UA", "UA"),
        ("ONU", None),
        ("OSINT", None),
        ("think tank US", None),
        (None, None),
    ],
)
def test_camp(origine: str | None, attendu: str | None) -> None:
    assert camp(origine) == attendu


def test_geopolitique_une_seule_partie_plafonne() -> None:
    sources = [
        src("kremlin", "officiel", primaire=True, origine="officiel RU", nom="Kremlin"),
        src("tass", "media", origine="agence d'État RU"),
        src("ria", "media", origine="média d'État RU"),
    ]
    couleur, raisons = fiabilite(sources, domaines=["geopolitique"])
    assert couleur == "orange" and any(r.startswith("une seule partie s'exprime") for r in raisons)
    assert fiabilite(sources, domaines=["cyber"])[0] == "verte"


def test_geopolitique_deux_camps_ou_source_neutre_ne_plafonne_pas() -> None:
    deux_camps = [
        src("a", "officiel", primaire=True, origine="officiel RU"),
        src("b", "officiel", origine="officiel US"),
    ]
    assert fiabilite(deux_camps, domaines=["geopolitique"])[0] == "verte"
    avec_neutre = [
        src("a", "officiel", primaire=True, origine="officiel RU"),
        src("b", "reference", origine="OSINT"),
    ]
    assert fiabilite(avec_neutre, domaines=["geopolitique"])[0] == "verte"


def test_geopolitique_primaire_seule_ou_confirmee_par_un_neutre_non_fiable() -> None:
    primaire = src("a", "officiel", primaire=True, origine="officiel RU", nom="Kremlin")
    media = src("b", "media", origine="média privé FR")
    couleur, raisons = fiabilite([primaire, media], domaines=["geopolitique"])
    assert couleur == "orange"
    assert "affirmé par une partie, non confirmé de façon indépendante" in raisons
    assert not any(r.startswith("une seule partie s'exprime") for r in raisons)


def test_geopolitique_onu_ou_reference_confirme() -> None:
    primaire = src("a", "officiel", primaire=True, origine="officiel RU")
    onu = src("b", "officiel", origine="ONU")
    assert fiabilite([primaire, onu], domaines=["geopolitique"])[0] == "verte"
    ref = src("c", "reference", origine="média privé FR")
    assert fiabilite([primaire, ref], domaines=["geopolitique"])[0] == "verte"


def test_geopolitique_une_seule_partie_aussi_sur_orange() -> None:
    sources = [
        src("a", "media", origine="agence d'État RU"),
        src("b", "media", origine="officiel RU"),
    ]
    couleur, raisons = fiabilite(sources, domaines=["geopolitique"])
    assert couleur == "orange" and any(r.startswith("une seule partie s'exprime") for r in raisons)


def test_origine_hors_vocabulaire_journalisee(caplog: pytest.LogCaptureFixture) -> None:
    sources = [src("a", "officiel", primaire=True, origine="gouvernement russe")]
    with caplog.at_level(logging.WARNING):
        fiabilite(sources, domaines=["geopolitique"])
    assert "origine hors vocabulaire" in caplog.text
    caplog.clear()
    with caplog.at_level(logging.WARNING):
        fiabilite(
            [src("a", origine="think tank INT"), src("b", origine="ONU")], domaines=["geopolitique"]
        )
    assert caplog.text == ""


@pytest.mark.parametrize(
    ("groupe", "url", "attendu"),
    [
        (None, "https://www.exemple.org/feed", "exemple.org"),
        ("Groupe", "https://feeds.feedburner.com/TheHackersNews", "Groupe"),
        (
            None,
            "https://feeds.feedburner.com/TheHackersNews?fmt=xml",
            "feeds.feedburner.com/thehackersnews",
        ),
        (
            None,
            "https://raw.githubusercontent.com/Olshansk/rss-feeds/main/x.xml",
            "raw.githubusercontent.com/olshansk",
        ),
        (None, "https://importai.substack.com/feed", "importai.substack.com/feed"),
        (None, "https://news.google.com/", "news.google.com"),
    ],
)
def test_cle_independance(groupe: str | None, url: str, attendu: str) -> None:
    assert cle_independance(groupe, url) == attendu


def test_geopolitique_ne_releve_pas_un_rouge() -> None:
    sources = [src("a", "officiel", origine="officiel RU")]
    assert fiabilite(sources, contradiction=True, domaines=["geopolitique"])[0] == "rouge"


@pytest.mark.parametrize(
    ("n", "attendu"), [(0, 0.0), (1, 0.1), (2, 0.4), (3, 0.55), (4, 0.55), (5, 0.7), (9, 0.7)]
)
def test_importance_base(n: int, attendu: float) -> None:
    assert importance([src(f"s{i}") for i in range(n)]) == attendu


def test_importance_bonus_et_plafond() -> None:
    assert importance([src("a", primaire=True)]) == 0.3  # pas important (seuil 0,4)
    assert importance([src("a")], urgent=True) == 0.3
    assert importance([src("a", primaire=True)], urgent=True) == 0.5  # KEV : important
    assert importance([src("a"), src("b")]) == 0.4  # deux sources : important
    cinq = [src(f"s{i}", primaire=i == 0) for i in range(5)]
    assert importance(cinq) == 0.9
    assert importance(cinq, urgent=True) == 1.0


CONFIG = Config(database_url="postgresql://x/y", migrations_dir=Path("."))


def _pack(pack_id: str, *, exige_origine: bool) -> Pack:
    return Pack(pack_id, pack_id, 1, "", 14, exige_origine, (), {}, (), None, {})


def _source(db: psycopg.Connection, url: str, niveau: str, **kw: object) -> int:
    row = db.execute(
        "insert into sources (url, nom, niveau, primaire, origine, groupe)"
        " values (%s, %s, %s::niveau_source, %s, %s, %s) returning id",
        (url, url, niveau, kw.get("primaire", False), kw.get("origine"), kw.get("groupe")),
    ).fetchone()
    return row[0]


def _sujet(db: psycopg.Connection, sources: list[int], domaines: list[str], urgent: bool = False):
    sid = db.execute(
        "insert into sujets (titre, domaines) values ('S', %s) returning id", (domaines,)
    ).fetchone()[0]
    for i, source_id in enumerate(sources):
        aid = db.execute(
            "insert into articles (source_id, url, titre, empreinte) values (%s, %s, 't', 'e')"
            " returning id",
            (source_id, f"https://x.example/{sid}/{i}"),
        ).fetchone()[0]
        db.execute(
            "insert into sujet_articles (sujet_id, article_id, apporte, urgent)"
            " values (%s, %s, true, %s)",
            (sid, aid, urgent and i == 0),
        )
    return sid


def _lire(db: psycopg.Connection, sid: int):
    return db.execute(
        "select fiabilite::text, fiabilite_raisons, importance, nb_sources_independantes,"
        " evalue_le from sujets where id = %s",
        (sid,),
    ).fetchone()


def test_evaluer_ecrit_et_est_idempotent(db: psycopg.Connection) -> None:
    cert = _source(db, "https://cert.example/feed", "officiel", primaire=True)
    m1 = _source(db, "https://www.media.example/feed", "media")
    m2 = _source(db, "https://media.example/autre", "media")  # même hôte : une seule source
    sid = _sujet(db, [cert, m1, m2], ["cyber"], urgent=True)
    assert evaluer(db, [], CONFIG).evalues == 1
    fiab, raisons, imp, nb, evalue = _lire(db, sid)
    assert (fiab, nb) == ("verte", 2) and evalue is not None
    assert "2 sources indépendantes" in raisons
    assert imp == pytest.approx(0.8)  # 0,4 + primaire 0,2 + urgent 0,2
    assert evaluer(db, [], CONFIG).evalues == 0
    assert _lire(db, sid)[4] == evalue


def test_evaluer_regroupe_par_groupe_et_plafonne_geopolitique(db: psycopg.Connection) -> None:
    a = _source(db, "https://a.example/f", "officiel", primaire=True, origine="officiel RU")
    b = _source(db, "https://b.example/f", "media", origine="agence d'État RU", groupe="G")
    c = _source(db, "https://c.example/f", "media", origine="média d'État RU", groupe="G")
    sid = _sujet(db, [a, b, c], ["geopolitique"])
    pack = _pack("geopolitique", exige_origine=True)
    evaluer(db, [pack], CONFIG)
    fiab, raisons, _imp, nb, _ = _lire(db, sid)
    assert (fiab, nb) == ("orange", 2)
    assert any(r.startswith("une seule partie s'exprime") for r in raisons)


def test_evaluer_reprend_un_sujet_touche_et_la_contradiction(db: psycopg.Connection) -> None:
    cert = _source(db, "https://cert.example/feed", "officiel", primaire=True)
    sid = _sujet(db, [cert], ["cyber"])
    evaluer(db, [], CONFIG)
    assert _lire(db, sid)[0] == "verte"
    db.execute("update sujets set contradiction = true, resume_le = now() where id = %s", (sid,))
    assert evaluer(db, [], CONFIG).evalues == 1
    assert _lire(db, sid)[0] == "rouge"


def test_evaluer_distingue_les_flux_d_un_hote_d_agregation(db: psycopg.Connection) -> None:
    a = _source(db, "https://feeds.feedburner.com/Un", "media")
    b = _source(db, "https://feeds.feedburner.com/Deux", "media")
    c = _source(db, "https://feeds.feedburner.com/Deux?x=1", "media")
    sid = _sujet(db, [a, b, c], ["cyber"])
    evaluer(db, [], CONFIG)
    assert _lire(db, sid)[3] == 2


def test_sources_d_un_seul_pays_plafonnees_a_orange() -> None:
    # Kyiv Independent (privé UA) + Ukrinform (agence d'État UA) + une source de référence UA :
    # une seule partie s'exprime, même avec assez de sources pour viser le vert.
    sources = [
        SourceInfo("Kyiv Independent", "media", False, "média privé UA", "kyivindependent.com"),
        SourceInfo("Ukrinform", "media", False, "agence d'État UA", "ukrinform.net"),
        SourceInfo("Centre UA", "reference", False, "média privé UA", "centre.ua"),
    ]
    couleur, raisons = fiabilite(sources, domaines=("geopolitique",))
    assert couleur == "orange"
    assert "une seule partie s'exprime (sources UA)" in raisons

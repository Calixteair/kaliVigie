import re
import time
from pathlib import Path

import pytest

from kalivigie_worker import connectors
from kalivigie_worker.packs import CONNECTEURS, PackError, SourceDef, load_packs, normaliser_niveau

VALIDE = """\
id: cyber
nom: Cybersécurité
version: 2
description: Une phrase.
fenetre_jours: 7
sources:
  - nom: CERT-FR
    url: https://www.cert.ssi.gouv.fr/alerte/feed/
    niveau: officiel
    primaire: true
    langue: fr
  - nom: CISA KEV
    connecteur: cisa_kev
    url: https://www.cisa.gov/kev.json
    niveau: Référence
    langue: en
    parametres: {mots: [a]}
entites:
  regex: ['CVE-\\d{4}-\\d{4,7}']
nouveau_si: [correctif publié]
urgent_si: "texte"
"""


def ecrire(d: Path, nom: str, contenu: str) -> Path:
    p = d / nom
    p.write_text(contenu, encoding="utf-8")
    return p


def source(url: str = "https://a.example/feed", extra: str = "") -> str:
    return f"  - nom: S\n    url: {url}\n    niveau: blog\n{extra}"


def pack(pack_id: str = "p", entete: str = "", sources: str | None = None) -> str:
    return f"id: {pack_id}\nnom: P\n{entete}sources:\n{sources or source()}"


def test_pack_valide(tmp_path: Path) -> None:
    ecrire(tmp_path, "cyber.yaml", VALIDE)
    (p,) = load_packs(tmp_path)
    assert (p.id, p.version, p.fenetre_jours, p.exige_origine) == ("cyber", 2, 7, False)
    assert p.sources[0].primaire is True
    assert p.sources[1].niveau == "reference"
    assert p.sources[1].connecteur == "cisa_kev"
    assert p.sources[1].parametres == {"mots": ["a"]}
    assert p.entites["regex"] == [r"CVE-\d{4}-\d{4,7}"]
    assert p.nouveau_si == ("correctif publié",)
    assert p.brut["nom"] == "Cybersécurité"


def test_defauts(tmp_path: Path) -> None:
    ecrire(tmp_path, "p.yaml", pack())
    (p,) = load_packs(tmp_path)
    assert (p.version, p.fenetre_jours, p.description) == (1, 14, "")
    assert p.sources[0].primaire is False


@pytest.mark.parametrize(
    ("brut", "attendu"),
    [("Référence", "reference"), ("média", "media"), ("COMMUNAUTÉ", "communaute")],
)
def test_accents_normalises(brut: str, attendu: str) -> None:
    assert normaliser_niveau(brut) == attendu


def test_dossier_vide_ou_absent(tmp_path: Path) -> None:
    assert load_packs(tmp_path) == []
    with pytest.raises(PackError, match="introuvable"):
        load_packs(tmp_path / "absent")


@pytest.mark.parametrize(
    ("contenu", "motif"),
    [
        (pack("autre"), "égal au nom du fichier"),
        (pack("P-1"), "égal au nom du fichier"),
        (pack(sources=source("http://a.example/feed")), "https://"),
        (pack(sources=source().replace("blog", "inconnu")), "niveau inconnu"),
        (pack(sources=source(extra="    connecteur: nimporte\n")), "connecteur inconnu"),
        (pack(entete="exige_origine: true\n"), "origine"),
        (pack(sources=source(extra="    langue: francais\n")), "ISO 639-1"),
        (pack(entete="version: zero\n"), "version"),
        (pack(entete="exige_origine: oui\n"), "exige_origine"),
        (pack(sources=source() + source()), "déjà présente"),
        (pack(entete="descripton: x\n"), "clé inconnue « descripton »"),
        (pack(sources=source(extra="    primaires: true\n")), "clé inconnue « primaires »"),
        (pack(entete="entites: {regex: ['(']}\n"), "entites.regex invalide"),
        (pack(entete="entites: {regex: 3}\n"), "regex"),
        (pack(entete="description: 2026-01-31\n"), "date non citée"),
        (pack(sources=source(extra="    origine: 2026-01-31\n")), "date non citée"),
        (pack(sources=source(extra="    parametres: {depuis: 2026-01-31}\n")), "date non citée"),
        (pack(sources=source(extra="    groupe: 3\n")), "groupe"),
        ("id: p\nnom: P\nsources: []\n", "sources"),
        ("- liste\n", "objet YAML"),
        ("id: [p\n", "lecture impossible"),
    ],
)
def test_regles_violees(tmp_path: Path, contenu: str, motif: str) -> None:
    ecrire(tmp_path, "p.yaml", contenu)
    with pytest.raises(PackError, match=motif) as exc:
        load_packs(tmp_path)
    assert "p.yaml" in str(exc.value)


def test_erreur_cite_la_source(tmp_path: Path) -> None:
    ecrire(tmp_path, "p.yaml", pack(sources=source("http://x.example")))
    with pytest.raises(PackError, match="source « S »"):
        load_packs(tmp_path)


def test_origine_acceptee_si_exigee(tmp_path: Path) -> None:
    ecrire(
        tmp_path,
        "p.yaml",
        pack(entete="exige_origine: true\n", sources=source(extra="    origine: agence\n")),
    )
    assert load_packs(tmp_path)[0].sources[0].origine == "agence"


def test_url_partagee_coherente(tmp_path: Path) -> None:
    ecrire(tmp_path, "a.yaml", pack("a"))
    ecrire(tmp_path, "b.yaml", pack("b"))
    assert [p.id for p in load_packs(tmp_path)] == ["a", "b"]


@pytest.mark.parametrize(
    "extra",
    [
        "    primaire: true\n",
        "    origine: x\n",
        "    connecteur: jorf\n",
        "    langue: fr\n",
        "    groupe: G\n",
        "    parametres: {a: 1}\n",
    ],
)
def test_url_partagee_incoherente(tmp_path: Path, extra: str) -> None:
    ecrire(tmp_path, "a.yaml", pack("a"))
    ecrire(tmp_path, "b.yaml", pack("b", sources=source(extra=extra)))
    with pytest.raises(PackError, match="diffère"):
        load_packs(tmp_path)


def test_nom_different_pour_une_meme_url(tmp_path: Path) -> None:
    ecrire(tmp_path, "a.yaml", pack("a"))
    ecrire(tmp_path, "b.yaml", pack("b", sources=source().replace("nom: S", "nom: Autre")))
    with pytest.raises(PackError, match="« nom » diffère"):
        load_packs(tmp_path)


def test_niveau_incoherent_entre_packs(tmp_path: Path) -> None:
    ecrire(tmp_path, "a.yaml", pack("a"))
    ecrire(tmp_path, "b.yaml", pack("b", sources=source().replace("blog", "media")))
    with pytest.raises(PackError, match="niveau"):
        load_packs(tmp_path)


def test_packs_du_depot() -> None:
    dossier = Path(__file__).resolve().parents[2] / "packs"
    if not list(dossier.glob("*.yaml")):
        pytest.skip("aucun pack dans packs/")
    assert load_packs(dossier)


def test_groupe_et_date_citee(tmp_path: Path) -> None:
    extra = "    groupe: France Médias Monde\n    parametres: {depuis: '2026-01-31'}\n"
    ecrire(tmp_path, "p.yaml", pack(sources=source(extra=extra)))
    (s,) = load_packs(tmp_path)[0].sources
    assert s.groupe == "France Médias Monde"
    assert s.parametres == {"depuis": "2026-01-31"}
    assert SourceDef("n", "https://a", "blog").groupe is None


def test_connecteurs_alignes_sur_le_registre() -> None:
    """`packs` ne peut pas importer le registre (import circulaire) : les deux restent égaux."""
    assert frozenset(connectors.CONNECTEURS) == CONNECTEURS


def test_http_refuse_sauf_autorisation(tmp_path: Path) -> None:
    url = "http://en.kremlin.ru/feed"
    ecrire(tmp_path, "p.yaml", pack(sources=source(url)))
    with pytest.raises(PackError, match="https://"):
        load_packs(tmp_path)
    ecrire(tmp_path, "p.yaml", pack(sources=source(url, "    http_autorise: true\n")))
    (s,) = load_packs(tmp_path)[0].sources
    assert s.http_autorise is True
    assert SourceDef("n", "https://a", "blog").http_autorise is False


def test_http_autorise_ne_permet_pas_autre_schema(tmp_path: Path) -> None:
    ecrire(
        tmp_path, "p.yaml", pack(sources=source("ftp://a.example/f", "    http_autorise: true\n"))
    )
    with pytest.raises(PackError, match="http_autorise"):
        load_packs(tmp_path)


def test_http_autorise_compare_entre_packs(tmp_path: Path) -> None:
    url = "https://a.example/feed"
    ecrire(tmp_path, "a.yaml", pack("a", sources=source(url, "    http_autorise: true\n")))
    ecrire(tmp_path, "b.yaml", pack("b", sources=source(url, "    http_autorise: false\n")))
    with pytest.raises(PackError, match="http_autorise"):
        load_packs(tmp_path)


def test_seuil_similarite_du_pack(tmp_path: Path) -> None:
    ecrire(tmp_path, "p.yaml", pack(entete="seuil_similarite: 0.8\n"))
    assert load_packs(tmp_path)[0].seuil_similarite == 0.8
    ecrire(tmp_path, "p.yaml", pack())
    assert load_packs(tmp_path)[0].seuil_similarite is None


@pytest.mark.parametrize("valeur", ["1.5", "-0.1", "oui", "true"])
def test_seuil_similarite_invalide(tmp_path: Path, valeur: str) -> None:
    ecrire(tmp_path, "p.yaml", pack(entete=f"seuil_similarite: {valeur}\n"))
    with pytest.raises(PackError, match="seuil_similarite"):
        load_packs(tmp_path)


# Une regex de pack s'exécute sur du texte venu du web : elle ne doit pas pouvoir bloquer le worker.
ADVERSAIRES = (
    "a" * 25_000,
    "Claude Opus" + "x" * 25_000,
    "CVE-2026-" + "1" * 25_000,
    "GPT-" + "1" * 25_000 + "!",
    "1." * 12_500,
    " " * 25_000,
    "A" * 25_000 + "!",
    "(" * 25_000,
)


def test_regex_des_packs_sans_explosion():
    packs = load_packs(Path(__file__).resolve().parents[2] / "packs")
    motifs = [m for p in packs for m in p.entites.get("regex") or ()]
    assert motifs
    for motif in motifs:
        compile_ = re.compile(motif)
        for texte in ADVERSAIRES:
            debut = time.perf_counter()
            list(compile_.finditer(texte))
            # Marge x5 : on détecte un backtracking catastrophique, pas la charge machine.
            duree = time.perf_counter() - debut
            assert duree < 0.5, f"regex trop lente : {motif}"

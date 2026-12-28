from datetime import date

from kalivigie_worker.diffusion.gabarits import construire, construire_alertes
from kalivigie_worker.diffusion.selection import Selection, SujetRetenu
from kalivigie_worker.diffusion.textes import une_ligne

ORIGINE = "https://vigie.test"
HOSTILE = '<script>alert(1)</script> & "x"'


def sujet(i: int = 1, **kw: object) -> SujetRetenu:
    base = {
        "id": i,
        "titre": f"Titre {i}",
        "domaine": "cyber",
        "domaine_nom": "Cybersécurité",
        "fiabilite": "verte",
        "importance": 0.5,
        "nb_sources": 3,
        "urgent": False,
        "concerne": False,
        "criticite": None,
        "extrait": "Une phrase.",
    }
    return SujetRetenu(**{**base, **kw})  # type: ignore[arg-type]


def test_tout_texte_du_web_est_echappe() -> None:
    hostile = sujet(
        1,
        titre=HOSTILE,
        extrait="<img src=x onerror=alert(2)>",
        domaine_nom="<b>Domaine</b>",
    )
    d = construire(ORIGINE, date(2026, 12, 12), Selection((hostile,)))
    assert "<script" not in d.html and "<img" not in d.html and "<b>Domaine" not in d.html
    assert "&lt;script&gt;alert(1)&lt;/script&gt; &amp; &quot;x&quot;" in d.html
    assert "&lt;img src=x onerror=alert(2)&gt;" in d.html
    assert "script" not in d.sujet


def test_fiabilite_en_forme_et_en_libelle_jamais_la_couleur_seule() -> None:
    sel = Selection(
        (
            sujet(1, fiabilite="verte"),
            sujet(2, fiabilite="orange"),
            sujet(3, fiabilite="rouge"),
            sujet(4, fiabilite=None),
        )
    )
    d = construire(ORIGINE, date(2026, 12, 12), sel)
    for forme, libelle in (
        ("●", "Fiable"),
        ("◆", "À confirmer"),
        ("▲", "Fragile"),
        ("○", "Non évaluée"),
    ):
        assert f"{forme}</b> {libelle}" in d.html
        assert f"{forme} {libelle}" in d.texte


def test_contenu_liens_etiquettes_et_sections_dans_l_ordre() -> None:
    sel = Selection(
        (
            sujet(1, urgent=True, concerne=True),
            sujet(2, criticite="elevee"),
            sujet(3, domaine="ia", domaine_nom="IA"),
        )
    )
    d = construire(ORIGINE, date(2026, 12, 12), sel)
    assert "samedi 12 décembre 2026" in d.html
    assert "3 nouveaux sujets, 1 te concerne" in d.html
    assert 'href="https://vigie.test/?s=2"' in d.html
    assert "Te concerne" in d.html and "Criticité élevée" in d.html and "Urgent" in d.html
    assert d.html.index("À retenir") < d.html.index("Cybersécurité") < d.html.index(">IA<")
    assert "https://vigie.test/?s=3" in d.texte
    assert "https://vigie.test/reglages" in d.html


def test_ntfy_court_avec_les_trois_titres() -> None:
    sujets = tuple(sujet(i, importance=i / 10, concerne=i == 1) for i in range(1, 6))
    d = construire(ORIGINE, date(2026, 12, 12), Selection(sujets))
    assert d.ntfy_message.startswith("5 nouveaux sujets, 1 te concerne\n")
    assert d.ntfy_message.count("\n- ") == 3
    assert "Titre 5" in d.ntfy_message and "Titre 2" not in d.ntfy_message


def test_pas_de_bandeau_rouge_ni_alerte_dans_le_gabarit() -> None:
    d = construire(ORIGINE, date(2026, 12, 12), Selection((sujet(1, urgent=True),)))
    assert "ALERTE" not in d.html and "background:red" not in d.html


def test_les_suivants_d_un_domaine_trop_long_sont_comptes() -> None:
    sel = Selection(tuple(sujet(i) for i in range(1, 15)))
    d = construire(ORIGINE, date(2026, 12, 12), sel)
    assert d.html.count('class="t"') == 3 + 10
    assert "4 autres sujets dans l'app" in d.html


def test_alerte_echappee_et_sujet_d_une_ligne() -> None:
    a = construire_alertes(
        ORIGINE, date(2026, 12, 12), [sujet(7, titre="Faille\r\nBcc: x\n" + HOSTILE)]
    )
    assert "<script" not in a.html
    assert "\n" not in a.sujet and "\r" not in a.sujet
    assert "\n" not in a.ntfy_titre and "\r" not in a.ntfy_titre
    assert "https://vigie.test/?s=7" in a.texte


def test_alerte_au_singulier_garde_le_rendu_detaille() -> None:
    a = construire_alertes(ORIGINE, date(2026, 12, 12), [sujet(7, titre="Faille Fortinet")])
    assert a.sujet == a.ntfy_titre == "kaliVigie : sujet urgent, Faille Fortinet" and a.nb == 1
    assert "Faille Fortinet" in a.ntfy_message
    assert "Une phrase." in a.texte and "https://vigie.test/?s=7" in a.texte


def test_alertes_groupees_au_pluriel() -> None:
    sujets = [sujet(i, titre=f"Faille {i}") for i in (1, 2, 3)]
    a = construire_alertes(ORIGINE, date(2026, 12, 12), sujets)
    assert a.sujet == a.ntfy_titre == "kaliVigie : 3 alertes urgentes" and a.nb == 3
    for i in (1, 2, 3):
        assert f"Faille {i}" in a.texte and f"https://vigie.test/?s={i}" in a.texte
        assert f"Faille {i}" in a.html and f"Faille {i}" in a.ntfy_message
        assert f'href="https://vigie.test/?s={i}"' in a.html
    assert "Cybersécurité" in a.texte and "/reglages" in a.html


def test_alertes_groupees_echappees_et_sujet_d_une_ligne() -> None:
    sujets = [sujet(1, titre="A\r\nBcc: x\n" + HOSTILE), sujet(2, domaine_nom=HOSTILE)]
    a = construire_alertes(ORIGINE, date(2026, 12, 12), sujets)
    assert "<script" not in a.html
    assert "\n" not in a.sujet and "\r" not in a.sujet
    assert "\r" not in a.ntfy_message


def test_une_ligne_retire_controles_et_borne() -> None:
    assert une_ligne("a\r\nb\x00c‮d", 50) == "a b c d"
    assert len(une_ligne("x" * 500, 20)) == 20

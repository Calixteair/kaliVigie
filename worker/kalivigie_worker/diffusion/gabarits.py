"""Gabarits du digest : HTML sobre (fidèle à DESIGN.md), version texte et message ntfy.

Tout texte venu du web est échappé (`html.escape`) dans le HTML ; les liens ne contiennent que
l'origine de l'app et un identifiant entier.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from html import escape

from .selection import MAX_PAR_DOMAINE, Selection, SujetRetenu
from .textes import (
    date_fr,
    etiquette,
    fiabilite,
    lien_sujet,
    pluriel,
    resume_comptes,
    une_ligne,
)

TITRE_MAX = 160
NTFY_TITRES = 3

# Valeurs hexadécimales de DESIGN.md (les clients mail ne lisent pas OKLCH) : neutres réchauffés,
# ocre rare (le trait de l'en-tête et les liens), couleurs de fiabilité seulement sur la pastille.
_STYLE = """
body{margin:0;padding:0;background:#f8f5ef;}
.c{max-width:600px;margin:0 auto;padding:24px 20px;color:#25211b;font-size:15px;line-height:1.5;
font-family:system-ui,-apple-system,'Segoe UI',Roboto,sans-serif;}
.m{color:#5a544d;font-size:13px;line-height:1.4;}
.h{border-top:3px solid #ca9d2a;padding-top:12px;margin:0 0 20px;}
h1{font-size:20px;line-height:1.25;margin:4px 0 0;font-weight:650;}
h2{font-size:13px;letter-spacing:.04em;text-transform:uppercase;color:#5a544d;
margin:28px 0 4px;font-weight:600;}
a{color:#7a5b01;}
.t{color:#25211b;font-weight:620;text-decoration:none;font-size:16px;}
.s{padding:12px 0;border-bottom:1px solid #ddd8d0;}
.r{background:#f0ece5;border-radius:10px;padding:12px 16px;margin:0 0 8px;}
.r .s{border-bottom:0;padding:8px 0;}
.f-verte{color:#28633c;}.f-orange{color:#9e441d;}.f-rouge{color:#973246;}.f-nd{color:#5a544d;}
@media (prefers-color-scheme:dark){
body{background:#16120e!important;}
.c{color:#ece9e4!important;}
.m,h2{color:#b2ada6!important;}
.r{background:#2c2721!important;}
.s{border-bottom-color:#38332e!important;}
.t{color:#ece9e4!important;}a{color:#e6bf5d!important;}
.f-verte{color:#89cd9b!important;}.f-orange{color:#f7a97c!important;}.f-rouge{color:#f4959e!important;}
.h{border-top-color:#e6bf5d!important;}}
"""
_CLASSES = {"verte": "f-verte", "orange": "f-orange", "rouge": "f-rouge"}


@dataclass(frozen=True)
class Gabarit:
    origine: str
    jour: date

    def lien(self, sujet_id: int) -> str:
        return lien_sujet(self.origine, sujet_id)


@dataclass(frozen=True)
class Digest:
    sujet: str
    html: str
    texte: str
    ntfy_titre: str
    ntfy_message: str
    nb: int


def _marques(s: SujetRetenu) -> str:
    """Fiabilité (forme + libellé), puis urgence, « Te concerne » ou criticité."""
    forme, libelle = fiabilite(s)
    classe = _CLASSES.get(s.fiabilite or "", "f-nd")
    parts = [f'<span class="{classe}"><b>{forme}</b> {escape(libelle)}</span>']
    if s.urgent:
        parts.append("Urgent")
    if tag := etiquette(s):
        parts.append(escape(tag))
    return " · ".join(parts)


def _item(g: Gabarit, s: SujetRetenu) -> str:
    titre = escape(une_ligne(s.titre, TITRE_MAX))
    extrait = (
        f'<div class="m" style="margin-top:4px;">{escape(s.extrait)}</div>' if s.extrait else ""
    )
    return (
        f'<div class="s"><div class="m">{_marques(s)}</div>'
        f'<a class="t" href="{escape(g.lien(s.id))}">{titre}</a>{extrait}</div>'
    )


def _section(g: Gabarit, nom: str, sujets: list[SujetRetenu]) -> str:
    items = "".join(_item(g, s) for s in sujets[:MAX_PAR_DOMAINE])
    reste = len(sujets) - MAX_PAR_DOMAINE
    suite = (
        f'<div class="m" style="padding:8px 0;"><a href="{escape(g.origine)}/">'
        f"{escape(pluriel(reste, 'autre sujet', 'autres sujets'))} dans l'app</a></div>"
        if reste > 0
        else ""
    )
    return f"<h2>{escape(une_ligne(nom, 60))}</h2>{items}{suite}"


def _document(corps: str) -> str:
    """Page HTML complète : en-tête, styles et conteneur autour de `corps`."""
    return (
        '<!doctype html><html lang="fr"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        '<meta name="color-scheme" content="light dark">'
        f'<title>kaliVigie</title><style>{_STYLE}</style></head><body><div class="c">'
        f"{corps}</div></body></html>"
    )


def _html(g: Gabarit, sel: Selection) -> str:
    retenus = "".join(_item(g, s) for s in sel.retenus)
    sections = "".join(_section(g, nom, sujets) for nom, sujets in sel.par_domaine())
    comptes = escape(resume_comptes(len(sel.sujets), sel.nb_concernes))
    reglages = escape(f"{g.origine}/reglages")
    return _document(
        f'<div class="h"><div class="m">kaliVigie · {escape(date_fr(g.jour))}</div>'
        f"<h1>{comptes}</h1></div>"
        f'<h2>À retenir</h2><div class="r">{retenus}</div>{sections}'
        '<p class="m" style="margin-top:32px;">Tu reçois ce digest chaque matin. '
        f'<a href="{reglages}">Régler ou arrêter le digest</a></p>'
    )


def _texte_item(g: Gabarit, s: SujetRetenu) -> str:
    forme, libelle = fiabilite(s)
    marques = [f"{forme} {libelle}"]
    if s.urgent:
        marques.append("Urgent")
    if tag := etiquette(s):
        marques.append(tag)
    lignes = [" · ".join(marques), une_ligne(s.titre, TITRE_MAX)]
    if s.extrait:
        lignes.append(s.extrait)
    return "\n".join(lignes + [g.lien(s.id)])


def _texte(g: Gabarit, sel: Selection) -> str:
    blocs = [f"kaliVigie · {date_fr(g.jour)}", resume_comptes(len(sel.sujets), sel.nb_concernes)]
    blocs.append("À RETENIR\n\n" + "\n\n".join(_texte_item(g, s) for s in sel.retenus))
    for nom, sujets in sel.par_domaine():
        corps = "\n\n".join(_texte_item(g, s) for s in sujets[:MAX_PAR_DOMAINE])
        reste = len(sujets) - MAX_PAR_DOMAINE
        suite = (
            f"\n\n+ {pluriel(reste, 'autre sujet', 'autres sujets')} : {g.origine}/"
            if reste > 0
            else ""
        )
        blocs.append(f"{une_ligne(nom, 60).upper()}\n\n{corps}{suite}")
    blocs.append(f"Régler ou arrêter le digest : {g.origine}/reglages")
    return "\n\n".join(blocs) + "\n"


def _ntfy(sel: Selection) -> tuple[str, str]:
    comptes = resume_comptes(len(sel.sujets), sel.nb_concernes)
    titres = [f"- {une_ligne(s.titre, 90)}" for s in sel.retenus[:NTFY_TITRES]]
    return "kaliVigie : digest", "\n".join([comptes, "", "À retenir :", *titres])


def construire(origine: str, jour: date, sel: Selection) -> Digest:
    """Digest d'une sélection non vide : mail (HTML et texte) et message ntfy."""
    g = Gabarit(origine, jour)
    titre, message = _ntfy(sel)
    nb = len(sel.sujets)
    return Digest(
        sujet=f"kaliVigie : {pluriel(nb, 'nouveau sujet', 'nouveaux sujets')}",
        html=_html(g, sel),
        texte=_texte(g, sel),
        ntfy_titre=titre,
        ntfy_message=message,
        nb=nb,
    )


def _detail(s: SujetRetenu) -> str:
    forme, libelle = fiabilite(s)
    return " · ".join(p for p in (f"{forme} {libelle}", etiquette(s)) if p)


def _alerte_seule(g: Gabarit, s: SujetRetenu) -> Digest:
    titre = une_ligne(s.titre, TITRE_MAX)
    detail = _detail(s)
    objet = f"kaliVigie : sujet urgent, {une_ligne(s.titre, 80)}"
    html = _document(
        '<div class="h"><div class="m">kaliVigie · sujet urgent</div>'
        f'<h1><a class="t" href="{escape(g.lien(s.id))}" style="font-size:20px;">'
        f'{escape(titre)}</a></h1></div><div class="m">{escape(detail)}</div>'
        f'<p>{escape(s.extrait)}</p><p class="m"><a href="{escape(g.origine)}/reglages">'
        "Régler les alertes</a></p>"
    )
    texte = "\n".join(
        [f"kaliVigie · sujet urgent\n\n{titre}", detail, s.extrait, g.lien(s.id)]
        + ["", f"Régler les alertes : {g.origine}/reglages"]
    )
    return Digest(
        sujet=objet,
        html=html,
        texte=texte + "\n",
        ntfy_titre=objet,
        ntfy_message=f"{une_ligne(s.titre, 120)}\n{detail}",
        nb=1,
    )


def _alerte_item(g: Gabarit, s: SujetRetenu) -> str:
    return (
        f'<div class="s"><div class="m">{escape(s.domaine_nom)} · {escape(_detail(s))}</div>'
        f'<a class="t" href="{escape(g.lien(s.id))}">{escape(une_ligne(s.titre, TITRE_MAX))}</a>'
        "</div>"
    )


def _alertes_groupees(g: Gabarit, sujets: Sequence[SujetRetenu]) -> Digest:
    nb = len(sujets)
    titre = f"kaliVigie : {pluriel(nb, 'alerte urgente', 'alertes urgentes')}"
    items = "".join(_alerte_item(g, s) for s in sujets)
    html = _document(
        f'<div class="h"><div class="m">kaliVigie · {escape(date_fr(g.jour))}</div>'
        f"<h1>{escape(pluriel(nb, 'alerte urgente', 'alertes urgentes'))}</h1></div>{items}"
        f'<p class="m"><a href="{escape(g.origine)}/reglages">Régler les alertes</a></p>'
    )
    blocs = [
        "\n".join(
            [f"{une_ligne(s.titre, TITRE_MAX)}", f"{s.domaine_nom} · {_detail(s)}", g.lien(s.id)]
        )
        for s in sujets
    ]
    texte = "\n\n".join([titre, *blocs, f"Régler les alertes : {g.origine}/reglages"])
    lignes = [f"- {une_ligne(s.titre, 90)}" for s in sujets]
    return Digest(
        sujet=titre,
        html=html,
        texte=texte + "\n",
        ntfy_titre=titre,
        ntfy_message="\n".join(lignes),
        nb=nb,
    )


def construire_alertes(origine: str, jour: date, sujets: Sequence[SujetRetenu]) -> Digest:
    """Alerte d'une liste non vide de sujets urgents : mail (HTML et texte) et ntfy.

    Un seul sujet garde le rendu détaillé d'une alerte seule, avec son titre en objet ; plusieurs
    sont groupés sous « N alertes urgentes ».
    """
    g = Gabarit(origine, jour)
    if len(sujets) == 1:
        return _alerte_seule(g, sujets[0])
    return _alertes_groupees(g, sujets)

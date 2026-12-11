"""Chargeur et validation des packs de domaine (`packs/<id>.yaml`), voir docs/p1-contrat.md."""

from __future__ import annotations

import datetime as dt
import re
import unicodedata
from dataclasses import dataclass, field, fields
from pathlib import Path
from typing import Any

import yaml

NIVEAUX = frozenset({"officiel", "reference", "media", "blog", "communaute"})
# Gardée ici : `connectors` importe `packs`, l'inverse serait circulaire. Un test la compare au
# registre `connectors.CONNECTEURS`.
CONNECTEURS = frozenset({"cisa_kev", "eurlex", "hibp", "jorf"})
CLES_SOURCE = frozenset(
    {
        "nom",
        "url",
        "niveau",
        "primaire",
        "origine",
        "langue",
        "connecteur",
        "parametres",
        "groupe",
        "http_autorise",
    }
)
CLES_PACK = frozenset(
    {
        "id",
        "nom",
        "version",
        "description",
        "fenetre_jours",
        "seuil_similarite",
        "exige_origine",
        "sources",
        "entites",
        "nouveau_si",
        "urgent_si",
    }
)
_ID = re.compile(r"[a-z0-9_]+")
_LANGUE = re.compile(r"[a-z]{2}")


class PackError(ValueError):
    """Pack illisible ou invalide ; le message cite le fichier et, le cas échéant, la source."""


@dataclass(frozen=True)
class SourceDef:
    nom: str
    url: str
    niveau: str
    primaire: bool = False
    origine: str | None = None
    langue: str | None = None
    connecteur: str | None = None
    parametres: dict[str, Any] = field(default_factory=dict)
    groupe: str | None = None  # propriétaire ou groupe de média (indépendance des sources, P2)
    http_autorise: bool = False  # accepte une URL http:// (flux sans https)


@dataclass(frozen=True)
class Pack:
    id: str
    nom: str
    version: int
    description: str
    fenetre_jours: int
    exige_origine: bool
    sources: tuple[SourceDef, ...]
    entites: dict[str, Any]
    nouveau_si: tuple[str, ...]
    urgent_si: str | None
    brut: dict[str, Any]
    seuil_similarite: float | None = None  # surcharge de SEUIL_SIMILARITE pour ce pack


def normaliser_niveau(valeur: str) -> str:
    """`Référence` -> `reference` : minuscules, sans accents."""
    decomposed = unicodedata.normalize("NFD", valeur.strip().lower())
    return "".join(c for c in decomposed if not unicodedata.combining(c))


def _texte(brut: dict[str, Any], cle: str, ou: str, *, requis: bool = True) -> str | None:
    valeur = brut.get(cle)
    if valeur is None and not requis:
        return None
    if not isinstance(valeur, str) or not valeur.strip():
        raise PackError(f"{ou} : « {cle} » doit être un texte non vide")
    return valeur.strip()


def _booleen(brut: dict[str, Any], cle: str, ou: str) -> bool:
    valeur = brut.get(cle, False)
    if not isinstance(valeur, bool):
        raise PackError(f"{ou} : « {cle} » doit être un booléen")
    return valeur


def _entier(brut: dict[str, Any], cle: str, ou: str, defaut: int) -> int:
    valeur = brut.get(cle, defaut)
    if isinstance(valeur, bool) or not isinstance(valeur, int) or valeur < 1:
        raise PackError(f"{ou} : « {cle} » doit être un entier positif")
    return valeur


def _seuil(brut: dict[str, Any], ou: str) -> float | None:
    valeur = brut.get("seuil_similarite")
    if valeur is None:
        return None
    if isinstance(valeur, bool) or not isinstance(valeur, (int, float)) or not 0 <= valeur <= 1:
        raise PackError(f"{ou} : « seuil_similarite » doit être un nombre entre 0 et 1")
    return float(valeur)


def _cles_connues(brut: dict[str, Any], autorisees: frozenset[str], ou: str) -> None:
    inconnues = sorted(str(c) for c in brut if c not in autorisees)
    if inconnues:
        raise PackError(f"{ou} : clé inconnue « {', '.join(inconnues)} » (faute de frappe ?)")


def _sans_date(valeur: Any, ou: str) -> None:
    """YAML convertit `2026-01-31` en date, que JSON ne sait pas écrire : à citer."""
    if isinstance(valeur, dt.date):  # couvre aussi datetime
        raise PackError(f"{ou} : date non citée ({valeur}), l'écrire entre guillemets")
    if isinstance(valeur, dict):
        for cle, sous in valeur.items():
            _sans_date(cle, ou)
            _sans_date(sous, ou)
    elif isinstance(valeur, list):
        for sous in valeur:
            _sans_date(sous, ou)


def _verifier_schema(url: str, http_autorise: bool, ou: str) -> None:
    schemas = ("https://", "http://") if http_autorise else ("https://",)
    if not url.startswith(schemas) or url.split("://", 1)[1] == "":
        regle = "https:// (ou http:// avec http_autorise: true)" if http_autorise else "https://"
        raise PackError(f"{ou} : l'URL doit commencer par {regle} ({url})")


def _source(brut: Any, fichier: str, index: int, exige_origine: bool) -> SourceDef:
    if not isinstance(brut, dict):
        raise PackError(f"{fichier}, source n°{index} : un objet est attendu")
    nom = brut.get("nom")
    ou = f"{fichier}, source « {nom if isinstance(nom, str) else f'n°{index}'} »"
    _cles_connues(brut, CLES_SOURCE, ou)
    _sans_date(brut, ou)
    nom = _texte(brut, "nom", ou)
    url = _texte(brut, "url", ou)
    http_autorise = _booleen(brut, "http_autorise", ou)
    _verifier_schema(url, http_autorise, ou)
    niveau = normaliser_niveau(_texte(brut, "niveau", ou))
    if niveau not in NIVEAUX:
        raise PackError(f"{ou} : niveau inconnu « {brut['niveau']} »")
    connecteur = _texte(brut, "connecteur", ou, requis=False)
    if connecteur is not None and connecteur not in CONNECTEURS:
        raise PackError(f"{ou} : connecteur inconnu « {connecteur} »")
    origine = _texte(brut, "origine", ou, requis=exige_origine)
    langue = _texte(brut, "langue", ou, requis=False)
    if langue is not None and not _LANGUE.fullmatch(langue):
        raise PackError(f"{ou} : « langue » doit être un code ISO 639-1 ({langue})")
    parametres = brut.get("parametres") or {}
    if not isinstance(parametres, dict):
        raise PackError(f"{ou} : « parametres » doit être un objet")
    groupe = _texte(brut, "groupe", ou, requis=False)
    primaire = _booleen(brut, "primaire", ou)
    return SourceDef(
        nom, url, niveau, primaire, origine, langue, connecteur, parametres, groupe, http_autorise
    )


def _liste_textes(brut: dict[str, Any], cle: str, ou: str) -> tuple[str, ...]:
    valeur = brut.get(cle) or []
    if not isinstance(valeur, list) or not all(isinstance(v, str) for v in valeur):
        raise PackError(f"{ou} : « {cle} » doit être une liste de textes")
    return tuple(valeur)


def _entites(brut: dict[str, Any], fichier: str) -> dict[str, Any]:
    entites = brut.get("entites") or {}
    if not isinstance(entites, dict):
        raise PackError(f"{fichier} : « entites » doit être un objet")
    for motif in _liste_textes(entites, "regex", f"{fichier}, entites"):
        try:
            re.compile(motif)
        except re.error as exc:
            raise PackError(f"{fichier} : entites.regex invalide « {motif} » ({exc})") from exc
    return entites


def _sources(brut: dict[str, Any], fichier: str, exige_origine: bool) -> tuple[SourceDef, ...]:
    liste = brut.get("sources")
    if not isinstance(liste, list) or not liste:
        raise PackError(f"{fichier} : « sources » doit être une liste non vide")
    sources = tuple(_source(s, fichier, i, exige_origine) for i, s in enumerate(liste, 1))
    vues: set[str] = set()
    for s in sources:
        if s.url in vues:
            raise PackError(f"{fichier}, source « {s.nom} » : URL déjà présente dans ce pack")
        vues.add(s.url)
    return sources


def _pack(brut: Any, path: Path) -> Pack:
    fichier = path.name
    if not isinstance(brut, dict):
        raise PackError(f"{fichier} : un objet YAML est attendu")
    pack_id = _texte(brut, "id", fichier)
    if not _ID.fullmatch(pack_id) or pack_id != path.stem:
        raise PackError(
            f"{fichier} : « id » ({pack_id}) doit être [a-z0-9_]+ et égal au nom du fichier"
        )
    _cles_connues(brut, CLES_PACK, fichier)
    _sans_date({k: v for k, v in brut.items() if k != "sources"}, fichier)  # sources : plus bas
    entites = _entites(brut, fichier)
    exige_origine = _booleen(brut, "exige_origine", fichier)
    urgent_si = brut.get("urgent_si")
    return Pack(
        id=pack_id,
        nom=_texte(brut, "nom", fichier),
        version=_entier(brut, "version", fichier, 1),
        description=_texte(brut, "description", fichier, requis=False) or "",
        fenetre_jours=_entier(brut, "fenetre_jours", fichier, 14),
        exige_origine=exige_origine,
        sources=_sources(brut, fichier, exige_origine),
        entites=entites,
        nouveau_si=_liste_textes(brut, "nouveau_si", fichier),
        urgent_si=urgent_si if isinstance(urgent_si, str) else None,
        brut=brut,
        seuil_similarite=_seuil(brut, fichier),
    )


def _verifier_urls_partagees(packs: list[Pack]) -> None:
    """Une URL présente dans plusieurs packs a exactement les mêmes attributs partout."""
    vues: dict[str, tuple[SourceDef, str]] = {}
    for pack in packs:
        for s in pack.sources:
            if s.url not in vues:
                vues[s.url] = (s, pack.id)
                continue
            ref, autre = vues[s.url]
            for champ in (f.name for f in fields(SourceDef) if f.name != "url"):
                if getattr(s, champ) != getattr(ref, champ):
                    raise PackError(
                        f"{pack.id}.yaml, source « {s.nom} » : « {champ} » diffère de celui du "
                        f"pack {autre} pour la même URL ({s.url})"
                    )


def _lire(path: Path) -> Pack:
    try:
        brut = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, yaml.YAMLError) as exc:
        raise PackError(f"{path.name} : lecture impossible ({exc})") from exc
    return _pack(brut, path)


def load_packs(directory: Path) -> list[Pack]:
    """Charge et valide tous les `*.yaml` du dossier, triés par nom de fichier."""
    if not directory.is_dir():
        raise PackError(f"dossier de packs introuvable : {directory}")
    packs = [_lire(p) for p in sorted(directory.glob("*.yaml"))]
    _verifier_urls_partagees(packs)
    return packs

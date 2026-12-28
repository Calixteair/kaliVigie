"""Sélection des sujets visibles d'un utilisateur : la même règle que l'interface.

Équivalent SQL de `cteBase` (`app/src/lib/server/donnees/base.ts`) : domaines actifs, niveau par
domaine (`user_packs`, `NIVEAU_PAR_DEFAUT` sans ligne), seuils `SEUIL_IMPORTANT` et `SEUIL_MAJEUR`,
l'urgent passant toujours, et statut de l'utilisateur (ni lu, ni « pas intéressé »).
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any

import psycopg
from psycopg.rows import dict_row

from ..config import Config

__all__ = [
    "A_RETENIR",
    "URGENT_SQL",
    "VISIBLES",
    "Selection",
    "SujetRetenu",
    "Utilisateur",
    "a_retenir",
    "charger_utilisateurs",
    "parametres",
    "selectionner",
    "urgents_a_signaler",
]

A_RETENIR = 3
MAX_PAR_DOMAINE = 10  # sujets détaillés par domaine ; les suivants sont comptés
EXTRAIT_MAX = 240
_BALISES = re.compile(r"<[^>]+>")

# « Sujet urgent » (alias `s` sur `sujets`) : criticité calculée, ou (sans criticité) urgence
# signalée par le tri LLM. Partagée avec la synthèse, qui résume toujours les urgents.
URGENT_SQL = """(s.urgent_criticite or (s.criticite is null and exists (
    select 1 from sujet_articles sa where sa.sujet_id = s.id and sa.urgent)))"""

# CTE `vis` : un sujet visible une seule fois, rangé dans le premier de ses domaines (ordre des
# packs). `urgent` : `URGENT_SQL`.
VISIBLES = f"""
with reglage as (
    select p.id, p.nom, coalesce(up.niveau, %(defaut)s::niveau_veille) as niveau,
        coalesce(up.actif, true) as actif
    from packs p left join user_packs up on up.pack_id = p.id and up.user_id = %(uid)s),
statut_fb as (
    select sujet_id, case when bool_or(type = 'archive') then 'pas_interesse'
        when bool_or(type = 'plus_tard') then 'plus_tard' else 'lu' end as statut
    from feedback where user_id = %(uid)s group by sujet_id),
su as (
    select s.id, s.titre, s.importance, s.fiabilite, s.criticite, s.concerne, s.domaines,
        s.nb_sources_independantes as nb_ind, s.resume,
        {URGENT_SQL} as urgent,
        greatest(s.maj_le, coalesce(s.dernier_nouveau_le, s.maj_le)) as activite,
        coalesce(fb.statut, 'a_trier') as statut
    from sujets s left join statut_fb fb on fb.sujet_id = s.id where s.etat = 'actif'),
vis as (
    select distinct on (su.id) su.*, r.id as domaine, r.nom as domaine_nom
    from su join reglage r on r.id = any(su.domaines)
    where r.actif and su.statut in ('a_trier', 'plus_tard')
        and (r.niveau = 'tout' or su.urgent or su.importance >=
            case r.niveau when 'important' then %(imp)s::real else %(maj)s::real end)
    order by su.id, r.id)
"""  # noqa: S608 (constante SQL interne)

_COLONNES = """vis.id, vis.titre, vis.domaine, vis.domaine_nom, vis.fiabilite::text as fiabilite,
    vis.importance, vis.nb_ind, vis.urgent, vis.concerne, vis.criticite::text as criticite,
    coalesce(vis.resume -> 0 ->> 'phrase', (
        select left(a.contenu, 2000) from sujet_articles sa join articles a on a.id = sa.article_id
        join sources so on so.id = a.source_id where sa.sujet_id = vis.id
        order by so.primaire desc, a.publie_le desc nulls last limit 1)) as extrait"""

_NOUVEAUX = "\n".join(
    (
        VISIBLES,
        "select",
        _COLONNES,
        """from vis
where exists (select 1 from evenements_sujet e
    where e.sujet_id = vis.id and e.type = 'nouveau' and e.cree_le > %(depuis)s)
order by vis.domaine, vis.urgent desc, vis.importance desc, vis.nb_ind desc, vis.id desc""",
    )
)

# Urgents visibles, récents, jamais notifiés à cet utilisateur (quel que soit le canal).
_URGENTS = "\n".join(
    (
        VISIBLES,
        "select",
        _COLONNES,
        """from vis
where vis.urgent and vis.activite > %(maintenant)s - interval '3 days'
    and not exists (select 1 from notifications n
        where n.user_id = %(uid)s and n.sujet_id = vis.id and n.type = 'urgent')
order by vis.id limit %(limite)s""",
    )
)


@dataclass(frozen=True)
class Utilisateur:
    id: int
    email: str | None
    digest_mail: bool
    digest_ntfy: bool
    ntfy_topic: str | None
    alertes_urgentes: bool


@dataclass(frozen=True)
class SujetRetenu:
    id: int
    titre: str
    domaine: str
    domaine_nom: str
    fiabilite: str | None
    importance: float
    nb_sources: int
    urgent: bool
    concerne: bool
    criticite: str | None
    extrait: str


@dataclass(frozen=True)
class Selection:
    sujets: tuple[SujetRetenu, ...]  # dans l'ordre : domaine, urgent, importance, sources

    @property
    def nb_concernes(self) -> int:
        return sum(s.concerne for s in self.sujets)

    @property
    def retenus(self) -> tuple[SujetRetenu, ...]:
        return a_retenir(self.sujets)

    def par_domaine(self) -> list[tuple[str, list[SujetRetenu]]]:
        """(nom du domaine, sujets), dans l'ordre des packs ; l'ordre d'entrée est conservé."""
        groupes: dict[str, tuple[str, list[SujetRetenu]]] = {}
        for s in self.sujets:
            groupes.setdefault(s.domaine, (s.domaine_nom, []))[1].append(s)
        return [groupes[d] for d in sorted(groupes)]


def a_retenir(sujets: Sequence[SujetRetenu], n: int = A_RETENIR) -> tuple[SujetRetenu, ...]:
    """Les `n` sujets les plus importants, sans LLM : urgent, importance, sources, puis id."""
    classes = sorted(sujets, key=lambda s: (not s.urgent, -s.importance, -s.nb_sources, s.id))
    return tuple(classes[:n])


def _extrait(brut: str | None) -> str:
    """Texte brut d'une ligne, sans balises, borné ; le résumé ou le début de l'article."""
    texte = " ".join(_BALISES.sub(" ", brut or "").split())
    return texte if len(texte) <= EXTRAIT_MAX else texte[: EXTRAIT_MAX - 1].rstrip() + "…"


def _sujet(r: dict[str, Any]) -> SujetRetenu:
    return SujetRetenu(
        id=r["id"],
        titre=r["titre"],
        domaine=r["domaine"],
        domaine_nom=r["domaine_nom"],
        fiabilite=r["fiabilite"],
        importance=float(r["importance"]),
        nb_sources=r["nb_ind"] or 0,
        urgent=r["urgent"],
        concerne=r["concerne"],
        criticite=r["criticite"],
        extrait=_extrait(r["extrait"]),
    )


def parametres(config: Config, user_id: int, **autres: Any) -> dict[str, Any]:
    return {
        "uid": user_id,
        "defaut": config.niveau_par_defaut,
        "imp": config.seuil_important,
        "maj": config.seuil_majeur,
        **autres,
    }


def charger_utilisateurs(conn: psycopg.Connection, user_id: int | None = None) -> list[Utilisateur]:
    """Utilisateurs (un seul si `user_id`), par identifiant."""
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "select id, email, digest_mail, digest_ntfy, ntfy_topic, alertes_urgentes from users"
            " where (%(uid)s::bigint is null or id = %(uid)s) order by id",
            {"uid": user_id},
        )
        return [Utilisateur(**r) for r in cur.fetchall()]


def selectionner(
    conn: psycopg.Connection, config: Config, user_id: int, depuis: datetime
) -> Selection:
    """Sujets visibles de l'utilisateur qui ont eu du nouveau depuis `depuis`."""
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(_NOUVEAUX, parametres(config, user_id, depuis=depuis))
        return Selection(tuple(_sujet(r) for r in cur.fetchall()))


def urgents_a_signaler(
    conn: psycopg.Connection, config: Config, user_id: int, maintenant: datetime, limite: int = 10
) -> list[SujetRetenu]:
    """Urgents visibles et récents que l'utilisateur n'a pas encore reçus."""
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(_URGENTS, parametres(config, user_id, maintenant=maintenant, limite=limite))
        return [_sujet(r) for r in cur.fetchall()]

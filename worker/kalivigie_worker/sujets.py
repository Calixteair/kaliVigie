"""Regroupement des articles en sujets, voir docs/p2-contrat.md."""

from __future__ import annotations

import json
import logging
import math
from collections.abc import Callable, Iterator, Sequence
from contextlib import AbstractContextManager, contextmanager
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from typing import Any, Protocol

import numpy as np
import psycopg

from .dates import DATE_REF_SQL
from .embeddings import DIMENSION, texte_article
from .juge import MAX_CANDIDATS, MAX_EXTRAIT, MAX_RECENTS, ArticleJuge, CandidatJuge
from .llm import LlmError
from .packs import Pack

log = logging.getLogger(__name__)

FENETRE_DEFAUT = 30  # jours, pour un domaine absent des packs chargés
MAX_FORTS = (
    2  # au-delà (bulletin ou revue de presse multi-CVE), les entités ne servent pas au rattachement
)
MAX_SUJETS_PAR_ARTICLE = 3
# Identifiants uniques : seuls à rattacher sans passer par la similarité. Les motifs des packs
# (« Claude Opus », « GPT-4 »…) nomment des produits cités dans des centaines d'articles.
TYPES_RATTACHEMENT = frozenset({"cve", "celex", "nor"})
MIN_CENTRAGE = 100  # embeddings en base sous lesquels la moyenne du corpus n'est pas fiable
MAX_ECHECS = 3  # échecs d'analyse après lesquels un article est abandonné (statut `erreur`)
LOCK_ANALYSE = (
    0x4B565F41  # verrou consultatif (« KV_A ») : un seul processus analyse ou réinitialise
)
LOCK_INTELLIGENCE = 0x4B565F49  # « KV_I » : un seul passage d'intelligence à la fois
CENTRE_CLE = "centre_corpus"  # worker_state
CENTRE_VALIDITE = "1 hour"


class EmbedderLike(Protocol):
    def encode_passages(self, textes: list[str]) -> list[list[float]]: ...


class ExtracteurLike(Protocol):
    def extraire(self, titre: str, texte: str, pack_ids: set[str]) -> Any: ...


@dataclass
class RegroupementReport:
    analyses: int = 0
    rattaches: int = 0
    nouveaux_sujets: int = 0
    ecartes: int = 0
    erreurs: int = 0
    juges: int = 0  # articles tranchés par le juge LLM
    auto: int = 0  # articles rattachés sans juge, au-dessus du seuil haut
    replis: int = 0  # articles qui auraient dû passer par le juge, traités au seuil local
    abandonnes: int = 0  # articles déjà analysés par un autre processus, rien d'écrit


class ReinitialisationRefusee(RuntimeError):
    """Réinitialisation impossible : analyse en cours ou données utilisateur présentes."""


Juge = Callable[[ArticleJuge, list[CandidatJuge]], int | None]


def _jamais() -> bool:
    return False


@dataclass(frozen=True)
class Arbitrage:
    """Regroupement hybride : le local propose des candidats, le juge LLM tranche.

    `juge` None : LLM indisponible (clé absente), repli sur le seuil local.
    `seuil_candidat` : cosinus recentré minimal pour soumettre un sujet au juge.
    `seuil_auto` : au-dessus, rattachement sans juge (1.0 : raccourci désactivé).
    `juge_entites` : un rattachement par entité forte passe aussi par le juge, sauf cas net
    (voir `_entites_nettes`).
    `ferme` : vrai quand le client LLM est coupé (clé refusée, crédits épuisés) : repli local
    pour le reste du passage, sans appel ni journal par article.
    """

    juge: Juge | None = None
    seuil_candidat: float = 0.5
    seuil_auto: float = 1.0
    juge_entites: bool = True
    ferme: Callable[[], bool] = _jamais


@dataclass(frozen=True)
class _Candidat:
    sujet_id: int
    titre: str
    sim: float  # meilleure similarité : centroïde ou article le plus proche
    sim_centroide: float


@dataclass(frozen=True)
class _Reglage:
    """Paramètres d'un passage : fenêtres par domaine, seuil, et centre du corpus (ou None)."""

    fenetres: dict[str, int]
    seuil: float
    centre: str | None = None  # littéral pgvector ; cosinus calculé sur des vecteurs recentrés
    seuils: dict[str, float] = field(default_factory=dict)  # seuils propres à certains packs
    arbitrage: Arbitrage = field(default_factory=Arbitrage)
    similarite: bool = True  # False : corpus trop petit pour recentrer, entités seules


@dataclass
class _Article:
    id: int
    titre: str
    contenu: str
    source_id: int
    statut: str
    date: datetime  # publication (sinon collecte si absente ou aberrante), plafonnée à maintenant
    embedding: list[float] | None = None


def _vecteur(valeurs: Sequence[float]) -> str:
    """Littéral pgvector `[a,b,...]`, à passer avec `%s::vector`."""
    return "[" + ",".join(repr(float(v)) for v in valeurs) + "]"


def _depuis_texte(litteral: str) -> list[float]:
    return [float(x) for x in litteral.strip("[]").split(",")]


def moyenne_glissante(centroide: Sequence[float], nb: int, vecteur: Sequence[float]) -> list[float]:
    """Moyenne de `nb` vecteurs unitaires et d'un nouveau, renormalisée à la norme 1."""
    somme = [(c * nb + v) / (nb + 1) for c, v in zip(centroide, vecteur, strict=True)]
    norme = math.sqrt(sum(x * x for x in somme))
    return [x / norme for x in somme] if norme else list(vecteur)


def _fenetre(domaines: Sequence[str], fenetres: dict[str, int]) -> int:
    return max((fenetres.get(d, FENETRE_DEFAUT) for d in domaines), default=FENETRE_DEFAUT)


def _paires_fortes(entites: Any) -> list[tuple[str, str]]:
    return [(t, v) for t, valeurs in entites.forts.items() for v in valeurs]


def _candidats_par_entites(
    conn: psycopg.Connection,
    paires: list[tuple[str, str]],
    domaines: list[str],
    fenetre: int,
    date: datetime,
) -> list[int]:
    rows = conn.execute(
        """
        select s.id from sujets s join sujet_entites e on e.sujet_id = s.id
        where s.etat = 'actif' and s.domaines && %s
          and %s::timestamptz between s.premiere_activite_le - make_interval(days => %s)
                                  and s.derniere_activite_le + make_interval(days => %s)
          and (e.type, e.valeur) in (select * from unnest(%s::text[], %s::text[]))
        group by s.id order by count(*) desc, s.derniere_activite_le desc, s.id limit %s
        """,
        (
            domaines,
            date,
            fenetre,
            fenetre,
            [t for t, _ in paires],
            [v for _, v in paires],
            MAX_SUJETS_PAR_ARTICLE,
        ),
    ).fetchall()
    return [r[0] for r in rows]


def _seuil_article(reglage: _Reglage, domaines: Sequence[str]) -> float:
    """Le plus strict des seuils des domaines de l'article (défaut : seuil global)."""
    return max((reglage.seuils.get(d, reglage.seuil) for d in domaines), default=reglage.seuil)


def _distance(centre: str | None, colonne: str = "centroide") -> str:
    """Distance cosinus SQL entre `colonne` et `%(vec)s`, après retrait du centre du corpus.

    Les e5 sont tassés vers le haut (0,80 à 0,87 entre textes sans rapport) : retirer la
    moyenne du corpus étale les cosinus et sépare mieux « même fait » de « même thème ».
    """
    if centre is None:
        return f"{colonne} <=> %(vec)s::vector"
    return f"({colonne} - %(centre)s::vector) <=> (%(vec)s::vector - %(centre)s::vector)"


def _sql_candidats(centre: str | None) -> str:
    d_sujet, d_article = _distance(centre, "c.centroide"), _distance(centre, "a.embedding")
    return f"""
        with candidats as materialized (
          select id, titre, centroide from sujets
          where etat = 'actif' and domaines && %(dom)s and centroide is not null
            and %(date)s::timestamptz between premiere_activite_le - make_interval(days => %(fen)s)
                                          and derniere_activite_le + make_interval(days => %(fen)s)
        )
        select c.id, c.titre, 1 - ({d_sujet}) as sim_centroide,
               max(1 - ({d_article})) as sim_article
        from candidats c
        left join sujet_articles sa on sa.sujet_id = c.id
        left join articles a on a.id = sa.article_id and a.embedding is not null
        group by c.id, c.titre, c.centroide
        order by greatest(1 - ({d_sujet}), coalesce(max(1 - ({d_article})), -1)) desc, c.id
        limit %(nb)s
        """  # noqa: S608 (fragments SQL constants, valeurs en paramètres)


def _candidats_par_similarite(
    conn: psycopg.Connection,
    vec: str,
    domaines: list[str],
    fenetre: int,
    reglage: _Reglage,
    date: datetime,
) -> list[_Candidat]:
    """Les 3 sujets les plus proches du vecteur, par similarité décroissante.

    Similarité d'un sujet = le maximum entre son centroïde et son article le plus proche (le
    centroïde seul dérive quand le sujet grossit). Filtres d'abord (CTE matérialisée), distance
    ensuite : le résultat reste exact, là où un filtre posé après l'index HNSW (ef_search = 40)
    pourrait perdre des candidats. Le nombre de sujets actifs d'un domaine est petit.
    """
    params = {"dom": domaines, "fen": fenetre, "vec": vec, "date": date, "centre": reglage.centre}
    rows = conn.execute(_sql_candidats(reglage.centre), {**params, "nb": MAX_CANDIDATS})
    return [
        _Candidat(sid, titre, max(centroide, proche if proche is not None else -1.0), centroide)
        for sid, titre, centroide, proche in rows.fetchall()
    ]


def _titres_recents(conn: psycopg.Connection, sujet_id: int) -> tuple[str, ...]:
    rows = conn.execute(
        "select a.titre from sujet_articles sa join articles a on a.id = sa.article_id "
        "where sa.sujet_id = %s order by coalesce(a.publie_le, a.collecte_le) desc, a.id desc "
        "limit %s",
        (sujet_id, MAX_RECENTS),
    ).fetchall()
    return tuple(r[0] for r in rows)


def _mettre_a_jour_sujet(
    conn: psycopg.Connection,
    sujet_id: int,
    vec: list[float],
    domaines: list[str],
    date: datetime,
) -> None:
    row = conn.execute(
        "select centroide::text, nb_articles from sujets where id = %s for update", (sujet_id,)
    ).fetchone()
    centroide = moyenne_glissante(_depuis_texte(row[0]), row[1], vec) if row and row[0] else vec
    conn.execute(
        """
        update sujets set centroide = %(vec)s::vector, nb_articles = nb_articles + 1,
          derniere_activite_le = greatest(derniere_activite_le, %(date)s),
          premiere_activite_le = least(premiere_activite_le, %(date)s), maj_le = now(),
          domaines = (select coalesce(array_agg(distinct d order by d), '{}')
                      from unnest(domaines || %(dom)s::text[]) d)
        where id = %(id)s
        """,
        {"vec": _vecteur(centroide), "date": date, "dom": domaines, "id": sujet_id},
    )


def _creer_sujet(
    conn: psycopg.Connection, art: _Article, vec: list[float], domaines: list[str]
) -> int:
    row = conn.execute(
        "insert into sujets (titre, domaines, centroide, nb_articles, premiere_activite_le, "
        "derniere_activite_le) values (%s, %s, %s::vector, 1, %s, %s) returning id",
        (art.titre, domaines, _vecteur(vec), art.date, art.date),
    ).fetchone()
    return row[0]  # type: ignore[index]


def _lier(
    conn: psycopg.Connection, sujet_id: int, article_id: int, paires: list[tuple[str, str]]
) -> None:
    conn.execute(
        "insert into sujet_articles (sujet_id, article_id) values (%s, %s) on conflict do nothing",
        (sujet_id, article_id),
    )
    if paires:
        conn.execute(
            "insert into sujet_entites (sujet_id, type, valeur) "
            "select %s, * from unnest(%s::text[], %s::text[]) on conflict do nothing",
            (sujet_id, [t for t, _ in paires], [v for _, v in paires]),
        )


def _domaines_source(conn: psycopg.Connection, source_id: int) -> list[str]:
    rows = conn.execute(
        "select pack_id from pack_sources where source_id = %s order by pack_id", (source_id,)
    ).fetchall()
    return [r[0] for r in rows]


def _repli_local(cands: list[_Candidat], seuil: float) -> list[int]:
    """Sans juge : le candidat au centroïde le plus proche, s'il passe le seuil local."""
    meilleur = max(cands, key=lambda c: c.sim_centroide, default=None)
    return [meilleur.sujet_id] if meilleur and meilleur.sim_centroide >= seuil else []


def _soumettre(
    conn: psycopg.Connection,
    juge: Juge,
    art: _Article,
    cands: list[_Candidat],
) -> list[int]:
    """Le juge choisit parmi les candidats : un sujet, ou aucun (nouveau sujet)."""
    proposes = [CandidatJuge(c.sujet_id, c.titre, _titres_recents(conn, c.sujet_id)) for c in cands]
    vu = ArticleJuge(art.titre, art.contenu[:MAX_EXTRAIT], art.id)
    choix = juge(vu, proposes)
    return [] if choix is None else [cands[choix].sujet_id]


def _arbitrer(
    conn: psycopg.Connection,
    art: _Article,
    cands: list[_Candidat],
    reglage: _Reglage,
    domaines: Sequence[str],
    report: RegroupementReport,
) -> list[int]:
    """Candidats proches : seuil haut (sans juge), juge LLM, ou repli local si le juge manque."""
    arb, seuil = reglage.arbitrage, _seuil_article(reglage, domaines)
    if cands and arb.seuil_auto < 1.0 and cands[0].sim >= arb.seuil_auto:
        report.auto += 1
        return [cands[0].sujet_id]
    soumis = [c for c in cands if c.sim >= arb.seuil_candidat]
    if not soumis:
        return []
    if arb.juge is not None and not arb.ferme():
        try:
            ids = _soumettre(conn, arb.juge, art, soumis)
        except LlmError as exc:
            log.warning("juge indisponible, repli local (%s)", exc)
        else:
            report.juges += 1
            return ids
    report.replis += 1
    return _repli_local(cands, seuil)


def _entites_nettes(
    conn: psycopg.Connection, ids: list[int], ciblees: list[tuple[str, str]]
) -> list[int]:
    """Sujets dont l'unique entité forte est exactement la seule de l'article (même CVE)."""
    if len(ciblees) != 1:
        return []
    rows = conn.execute(
        "select sujet_id from sujet_entites where sujet_id = any(%s) "
        "group by sujet_id having count(*) = 1 and bool_and(type = %s and valeur = %s)",
        (ids, ciblees[0][0], ciblees[0][1]),
    ).fetchall()
    return [r[0] for r in rows]


def _candidats_connus(conn: psycopg.Connection, ids: list[int]) -> list[_Candidat]:
    rows = conn.execute("select id, titre from sujets where id = any(%s) order by id", (ids,))
    return [_Candidat(sid, titre, 1.0, 1.0) for sid, titre in rows.fetchall()]


def _arbitrer_entites(
    conn: psycopg.Connection,
    art: _Article,
    ids: list[int],
    ciblees: list[tuple[str, str]],
    arb: Arbitrage,
    report: RegroupementReport,
) -> list[int]:
    """Sujets liés par entité forte : cas net sans juge, sinon le juge tranche (repli : tous)."""
    if arb.juge is None or not arb.juge_entites:
        return ids
    if nets := _entites_nettes(conn, ids, ciblees):
        return nets
    if arb.ferme():
        report.replis += 1
        return ids
    try:
        choisis = _soumettre(conn, arb.juge, art, _candidats_connus(conn, ids))
    except LlmError as exc:
        log.warning("juge indisponible pour les entités, rattachement direct (%s)", exc)
        report.replis += 1
        return ids
    report.juges += 1
    return choisis


def _choisir_sujets(
    conn: psycopg.Connection,
    art: _Article,
    vec: list[float],
    paires: list[tuple[str, str]],
    domaines: list[str],
    reglage: _Reglage,
    report: RegroupementReport,
) -> list[int]:
    """Sujets existants où rattacher : entités fortes d'abord, similarité (et juge) sinon."""
    fenetre = _fenetre(domaines, reglage.fenetres)
    ciblees = [p for p in paires if p[0] in TYPES_RATTACHEMENT]
    ids = _candidats_par_entites(conn, ciblees, domaines, fenetre, art.date) if ciblees else []
    if ids:
        return _arbitrer_entites(conn, art, ids, ciblees, reglage.arbitrage, report)
    if not reglage.similarite:
        return ids
    cands = _candidats_par_similarite(conn, _vecteur(vec), domaines, fenetre, reglage, art.date)
    return _arbitrer(conn, art, cands, reglage, domaines, report)


@dataclass(frozen=True)
class _Decision:
    """Ce que l'analyse (lecture seule, juge LLM compris) a décidé pour un article."""

    entites: Any
    domaines: list[str]
    paires: list[tuple[str, str]]
    ids: list[int]  # sujets existants où rattacher ; vide : nouveau sujet


def _decider(
    conn: psycopg.Connection,
    art: _Article,
    vec: list[float],
    extracteur: ExtracteurLike,
    reglage: _Reglage,
    report: RegroupementReport,
) -> _Decision:
    """Entités, candidats et verdict du juge : aucune écriture, donc aucune transaction ouverte."""
    domaines = _domaines_source(conn, art.source_id)
    entites = extracteur.extraire(art.titre, art.contenu, set(domaines))
    if art.statut == "ecarte":
        return _Decision(entites, domaines, [], [])
    paires = _paires_fortes(entites)
    paires = paires if len(paires) <= MAX_FORTS else []
    ids = _choisir_sujets(conn, art, vec, paires, domaines, reglage, report)
    return _Decision(entites, domaines, paires, ids)


def _marquer_analyse(
    conn: psycopg.Connection, art: _Article, vec: list[float], entites: Any, modele: str
) -> bool:
    """Pose embedding, entités et `analyse_le` ; faux si un autre processus a analysé l'article."""
    row = conn.execute(
        "update articles set embedding = %s::vector, embedding_modele = %s, entites = %s::jsonb, "
        "analyse_le = now(), "
        "statut = case when statut = 'ecarte' then statut else 'rattache' end "
        "where id = %s and analyse_le is null returning id",
        (_vecteur(vec), modele, entites.to_json(), art.id),
    ).fetchone()
    return row is not None


def _ecrire(
    conn: psycopg.Connection, art: _Article, vec: list[float], decision: _Decision, modele: str
) -> int | None:
    """Écritures d'un article, en une transaction ; renvoie le nombre de sujets créés.

    None : l'article a déjà été analysé ailleurs, rien n'est écrit.
    """
    with conn.transaction():
        if not _marquer_analyse(conn, art, vec, decision.entites, modele):
            return None
        if art.statut == "ecarte":
            return 0
        for sujet_id in decision.ids:
            _mettre_a_jour_sujet(conn, sujet_id, vec, decision.domaines, art.date)
        nouveaux = [] if decision.ids else [_creer_sujet(conn, art, vec, decision.domaines)]
        for sujet_id in decision.ids + nouveaux:
            _lier(conn, sujet_id, art.id, decision.paires)
    return len(nouveaux)


def _enregistrer_echec(conn: psycopg.Connection, art: _Article) -> None:
    """Compte un échec (transaction à part) ; au bout de MAX_ECHECS, l'article passe en `erreur`."""
    try:
        row = conn.execute(
            "update articles set analyse_echecs = analyse_echecs + 1, "
            "statut = case when analyse_echecs + 1 >= %(max)s then 'erreur' else statut end, "
            "analyse_le = case when analyse_echecs + 1 >= %(max)s then now() else analyse_le end "
            "where id = %(id)s and analyse_le is null returning analyse_echecs",
            {"max": MAX_ECHECS, "id": art.id},
        ).fetchone()
    except psycopg.Error:
        log.exception("échec de l'article %s non enregistré", art.id)
        return
    if row and row[0] >= MAX_ECHECS:
        log.error("article %s abandonné après %d échecs d'analyse", art.id, row[0])


def _lire_lot(conn: psycopg.Connection, limite: int, modele: str) -> list[_Article]:
    """Articles en attente, du plus ancien au plus récent (id en cas d'égalité).

    Date de référence : publication, ou collecte si elle est absente, antérieure à l'an 2000 ou
    postérieure de plus d'un jour (flux déréglé) ; plafonnée à maintenant. L'embedding n'est
    relu que s'il vient du modèle courant.
    """
    rows = conn.execute(
        f"""
        select id, titre, contenu, source_id, statut, date_ref,
               case when embedding_modele = %(modele)s then embedding::text end from (
          select *, {DATE_REF_SQL} as date_ref
          from articles where analyse_le is null
        ) a order by date_ref, id limit %(limite)s
        """,  # noqa: S608 (constante)
        {"modele": modele, "limite": limite},
    ).fetchall()
    return [_Article(*r[:6], None if r[6] is None else _depuis_texte(r[6])) for r in rows]


def _vecteurs(embedder: EmbedderLike, lot: list[_Article]) -> list[list[float]]:
    """Embeddings déjà en base réutilisés ; seuls les articles sans embedding sont encodés."""
    manquants = [a for a in lot if a.embedding is None]
    textes = [texte_article(a.titre, a.contenu) for a in manquants]
    calcules = embedder.encode_passages(textes) if textes else []
    par_id = {a.id: v for a, v in zip(manquants, calcules, strict=True)}
    return [par_id[a.id] if a.embedding is None else a.embedding for a in lot]


def _compter(report: RegroupementReport, art: _Article, nouveaux: int) -> None:
    report.analyses += 1
    report.ecartes += art.statut == "ecarte"
    report.rattaches += art.statut != "ecarte"
    report.nouveaux_sujets += nouveaux


def _centre_en_cache(conn: psycopg.Connection, modele: str) -> list[float] | None:
    """Centre stocké, s'il date de moins d'une heure et vient du modèle courant."""
    row = conn.execute(
        "select valeur from worker_state where cle = %s and maj_le > now() - %s::interval",
        (CENTRE_CLE, CENTRE_VALIDITE),
    ).fetchone()
    return row[0]["vecteur"] if row and row[0].get("modele") == modele else None


def _calculer_centre(
    conn: psycopg.Connection, modele: str, neufs: list[list[float]]
) -> tuple[list[float], int] | None:
    """Moyenne des embeddings (modèle courant, articles non écartés) de la base et du lot.

    None sous MIN_CENTRAGE embeddings : la moyenne n'est pas fiable.
    """
    row = conn.execute(
        "select coalesce(avg(embedding)::text, ''), count(*) from articles "
        "where embedding is not null and statut <> 'ecarte' and embedding_modele = %s",
        (modele,),
    ).fetchone()
    nb_base = row[1] if row else 0
    somme = np.array(_depuis_texte(row[0])) * nb_base if row and row[0] else np.zeros(DIMENSION)
    total = nb_base + len(neufs)
    if total < MIN_CENTRAGE:
        return None
    centre = (somme + np.sum(neufs, axis=0, initial=0.0)) / total
    return centre.tolist(), total


def _centre_corpus(
    conn: psycopg.Connection, modele: str, neufs: list[list[float]]
) -> list[float] | None:
    """Centre du corpus, recalculé au plus une fois par heure (stocké dans `worker_state`)."""
    if (centre := _centre_en_cache(conn, modele)) is not None:
        return centre
    calcule = _calculer_centre(conn, modele, neufs)
    if calcule is None:
        return None
    centre, nb = calcule
    valeur = {
        "vecteur": centre,
        "nb": nb,
        "modele": modele,
        "calcule_le": datetime.now(UTC).isoformat(),
    }
    conn.execute(
        "insert into worker_state (cle, valeur) values (%s, %s::jsonb) "
        "on conflict (cle) do update set valeur = excluded.valeur, maj_le = now()",
        (CENTRE_CLE, json.dumps(valeur)),
    )
    return centre


def _reglage_corpus(
    conn: psycopg.Connection,
    lot: list[_Article],
    vecteurs: list[list[float]],
    base: _Reglage,
    modele: str,
) -> _Reglage:
    """Ajoute le centre du corpus ; sans centre fiable, seules les entités rattachent."""
    neufs = [
        v
        for a, v in zip(lot, vecteurs, strict=True)
        if a.embedding is None and a.statut != "ecarte" and len(v) == DIMENSION
    ]
    centre = _centre_corpus(conn, modele, neufs)
    if centre is None:
        return replace(base, similarite=False)
    return replace(base, centre=_vecteur(centre))


def _traiter(
    conn: psycopg.Connection,
    art: _Article,
    vec: list[float],
    extracteur: ExtracteurLike,
    reglage: _Reglage,
    modele: str,
    report: RegroupementReport,
) -> None:
    """Un article : verdict hors transaction, puis écritures ; l'échec n'arrête pas le lot."""
    try:
        decision = _decider(conn, art, vec, extracteur, reglage, report)
        nouveaux = _ecrire(conn, art, vec, decision, modele)
    except Exception:
        log.exception("analyse de l'article %s en échec", art.id)
        report.erreurs += 1
        _enregistrer_echec(conn, art)
        return
    if nouveaux is None:
        report.abandonnes += 1
    else:
        _compter(report, art, nouveaux)


def _reglage(
    conn: psycopg.Connection,
    lot: list[_Article],
    vecteurs: list[list[float]],
    packs: Sequence[Pack],
    seuil: float,
    arbitrage: Arbitrage | None,
    centrer: bool,
    modele: str,
) -> _Reglage:
    seuils = {p.id: p.seuil_similarite for p in packs if p.seuil_similarite is not None}
    base = _Reglage(
        {p.id: p.fenetre_jours for p in packs},
        seuil,
        seuils=seuils,
        arbitrage=arbitrage or Arbitrage(),
    )
    return _reglage_corpus(conn, lot, vecteurs, base, modele) if centrer else base


def regrouper(
    conn: psycopg.Connection,
    embedder: EmbedderLike,
    extracteur: ExtracteurLike,
    packs: Sequence[Pack],
    seuil: float,
    limite: int = 200,
    centrer: bool = False,
    arbitrage: Arbitrage | None = None,
    modele: str = "",
    arret: Callable[[], bool] = _jamais,
) -> RegroupementReport:
    """Analyse jusqu'à `limite` articles en attente et les rattache à des sujets.

    `centrer` : cosinus recentré sur le corpus (voir `_distance`). `arbitrage` : juge LLM.
    `modele` : modèle d'embeddings (seuls ses vecteurs sont réutilisés). `arret` : testé avant
    chaque article (arrêt demandé, budget de temps).
    """
    report = RegroupementReport()
    lot = _lire_lot(conn, limite, modele)
    if not lot:
        return report
    vecteurs = _vecteurs(embedder, lot)
    reglage = _reglage(conn, lot, vecteurs, packs, seuil, arbitrage, centrer, modele)
    for art, vec in zip(lot, vecteurs, strict=True):
        if arret():
            break
        _traiter(conn, art, vec, extracteur, reglage, modele, report)
    log.info("regroupement : %s", report)
    return report


def cumuler[R](total: R, lot: R) -> None:
    """Ajoute les compteurs d'un lot (rapport dataclass) au total."""
    for champ in vars(total):
        setattr(total, champ, getattr(total, champ) + getattr(lot, champ))


@contextmanager
def verrou(conn: psycopg.Connection, cle: int) -> Iterator[bool]:
    """Verrou consultatif (session) pris sans attendre ; vrai si obtenu, relâché à la sortie."""
    row = conn.execute("select pg_try_advisory_lock(%s)", (cle,)).fetchone()
    obtenu = bool(row and row[0])
    try:
        yield obtenu
    finally:
        if obtenu:
            conn.execute("select pg_advisory_unlock(%s)", (cle,))


def verrou_analyse(conn: psycopg.Connection) -> AbstractContextManager[bool]:
    return verrou(conn, LOCK_ANALYSE)


def _verifier_reinitialisable(conn: psycopg.Connection) -> None:
    for table in ("votes", "feedback", "notifications"):
        if conn.execute(f"select exists (select 1 from {table})").fetchone()[0]:  # type: ignore[index]  # noqa: S608
            raise ReinitialisationRefusee(f"{table} n'est pas vide : réinitialisation refusée")


def reinitialiser(conn: psycopg.Connection) -> int:
    """Dev seulement : vide les sujets, garde embeddings et entités.

    Refuse si un vote, un retour ou une notification existe, ou si une analyse ou un passage
    d'intelligence est en cours (les deux verrous sont pris). Renvoie le nombre d'articles remis à
    analyser.
    """
    with verrou(conn, LOCK_ANALYSE) as analyse, verrou(conn, LOCK_INTELLIGENCE) as intelligence:
        if not analyse:
            raise ReinitialisationRefusee("une analyse est en cours")
        if not intelligence:
            raise ReinitialisationRefusee("un passage d'intelligence est en cours")
        _verifier_reinitialisable(conn)
        with conn.transaction():
            conn.execute("delete from sujet_entites")
            conn.execute("delete from sujets")  # sujet_articles part en cascade
            cur = conn.execute(
                "update articles set analyse_le = null, analyse_echecs = 0, "
                "statut = case when statut in ('rattache', 'erreur') then 'nouveau' "
                "else statut end "
                "where analyse_le is not null"
            )
    return cur.rowcount


def mettre_en_sommeil(conn: psycopg.Connection, packs: Sequence[Pack]) -> int:
    """Passe en `dormant` les sujets actifs hors de la fenêtre de tous leurs domaines.

    Rien tant qu'il reste des articles à analyser : pendant un rattrapage, la date de référence
    des articles est ancienne et les sujets récents ne doivent pas s'endormir.
    """
    if conn.execute("select exists (select 1 from articles where analyse_le is null)").fetchone()[
        0
    ]:  # type: ignore[index]
        return 0
    cur = conn.execute(
        """
        update sujets s set etat = 'dormant', maj_le = now()
        where s.etat = 'actif' and s.derniere_activite_le < now() - make_interval(days => coalesce(
          (select max(coalesce(f.jours, %(defaut)s)) from unnest(s.domaines) d
           left join unnest(%(ids)s::text[], %(jours)s::int[]) f(id, jours) on f.id = d),
          %(defaut)s))
        """,
        {
            "defaut": FENETRE_DEFAUT,
            "ids": [p.id for p in packs],
            "jours": [p.fenetre_jours for p in packs],
        },
    )
    if cur.rowcount:
        log.info("%d sujet(s) mis en sommeil", cur.rowcount)
    return cur.rowcount

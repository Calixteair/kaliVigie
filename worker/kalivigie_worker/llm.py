"""Client OpenRouter : sortie JSON validée, journal `llm_calls`, plafond de dépense mensuel.

Socle commun des tâches LLM (juge du regroupement en P2, tri et résumé en P3/P4). Chaque appel
HTTP est enregistré dans `llm_calls`, y compris les échecs. Le journal passe par la connexion
fournie : lui donner une connexion en autocommit, hors transaction d'analyse, pour qu'un retour
arrière n'efface pas la trace d'un appel facturé.
"""

from __future__ import annotations

import json
import logging
import math
import re
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, replace
from typing import Any, TypeVar

import httpx
import psycopg

log = logging.getLogger(__name__)

OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions"
TIMEOUT = 30.0
TENTATIVES_HTTP = 3  # 1 appel + 2 relances sur 429, 5xx ou erreur réseau
ATTENTE_MAX = 30.0  # borne de l'attente entre deux tentatives, Retry-After compris
STATUTS_RELANCE = frozenset({429, 500, 502, 503, 504})
STATUTS_FATALS = frozenset({401, 402})  # clé refusée ou crédits épuisés : inutile d'insister
ECHECS_MAX = 3  # échecs consécutifs (appels, relances comprises) avant fermeture du client
MAX_TOKENS = 200
MAX_TOKENS_LIMITE = 4_000  # borne haute de `Appel.max_tokens`
MAX_CORPS = 1_000_000  # octets de réponse lus au plus
MAX_CONTENU = 20_000  # caractères du contenu du modèle analysés au plus
MAX_JETONS = 10_000_000  # au-delà, un compteur de jetons est jugé aberrant
COUT_MAX_APPEL = 1.0  # USD : un coût annoncé au-dessus est jugé aberrant
CARS_PAR_JETON = 4
# Tarif de repli (USD par million de jetons) quand la réponse ne chiffre pas le coût : prudent.
PRIX_REPLI_ENTREE = 1.0
PRIX_REPLI_SORTIE = 3.0
_CLOTURE = re.compile(r"^\s*```(?:json)?\s*(.*?)\s*```\s*$", re.DOTALL)
# Clés OpenRouter (`sk-or-v1-…`), entières ou coupées, et en-têtes d'autorisation.
_SECRET = re.compile(r"sk-[\w-]*|Bearer\s+[\w.~+/=-]{8,}", re.IGNORECASE)

T = TypeVar("T")


class LlmError(Exception):
    """Appel impossible ou réponse inexploitable : l'appelant se replie sur le traitement local."""


class LlmDesactive(LlmError):
    """Pas de clé OpenRouter : le LLM est désactivé."""


class BudgetDepasse(LlmError):
    """Dépense du mois au plafond `LLM_BUDGET_MENSUEL_USD`."""


class JsonInvalide(LlmError):
    """Réponse qui n'est pas le JSON attendu, même après une relance."""


class _DejaJournalise(LlmError):
    """Échec dont l'appel a déjà sa ligne `llm_calls` (avec coût estimé) : pas de seconde ligne."""


@dataclass(frozen=True)
class Reponse:
    contenu: str
    tokens_entree: int
    tokens_sortie: int
    cout_usd: float
    latence_ms: int = 0


@dataclass(frozen=True)
class Appel:
    """Ce qui identifie un appel dans `llm_calls`."""

    tache: str
    modele: str
    article_id: int | None = None
    sujet_id: int | None = None
    max_tokens: int = MAX_TOKENS  # sortie maximale demandée (un résumé en veut davantage)
    # None (auto) : raisonnement coupé, avec repli sans le champ si le modèle le refuse (400) ;
    # False : coupé, sans repli ; True : laissé au modèle (Sonnet 5.5 l'impose).
    raisonnement: bool | None = None

    def __post_init__(self) -> None:
        if not 1 <= self.max_tokens <= MAX_TOKENS_LIMITE:
            raise ValueError(f"max_tokens doit être entre 1 et {MAX_TOKENS_LIMITE}")


def _extraire_json(texte: str) -> Any:
    """JSON de la réponse, avec ou sans clôture markdown ; ValueError si illisible ou trop long."""
    if len(texte) > MAX_CONTENU:
        raise ValueError(f"réponse de plus de {MAX_CONTENU} caractères")
    brut = texte.strip()
    if m := _CLOTURE.match(brut):
        brut = m.group(1)
    try:
        return json.loads(brut)
    except json.JSONDecodeError:
        return _dernier_objet(brut)
    except RecursionError:  # imbrication démesurée
        raise ValueError("JSON trop imbriqué") from None


def _dernier_objet(brut: str) -> Any:
    """Dernier objet JSON complet d'une réponse qui en contient plusieurs (brouillon puis
    réponse finale d'un modèle qui raisonne) ; ValueError s'il n'y en a aucun."""
    decodeur, dernier, pos = json.JSONDecoder(), None, brut.find("{")
    while pos != -1:
        try:
            dernier, fin = decodeur.raw_decode(brut, pos)
        except (json.JSONDecodeError, RecursionError):
            fin = pos + 1
        pos = brut.find("{", fin)
    if dernier is None:
        raise ValueError("aucun objet JSON lisible dans la réponse")
    return dernier


def _ms(debut: float) -> int:
    return round((time.monotonic() - debut) * 1000)


def _entier(valeur: Any) -> int:
    """Compteur de jetons annoncé ; 0 (donc « à estimer ») s'il est absent ou aberrant."""
    ok = isinstance(valeur, int) and not isinstance(valeur, bool) and 0 <= valeur <= MAX_JETONS
    return valeur if ok else 0


def _jetons(caracteres: int) -> int:
    return -(-caracteres // CARS_PAR_JETON)


def _cout(entree: int, sortie: int) -> float:
    """Coût estimé au tarif de repli, plafonné à `COUT_MAX_APPEL`."""
    brut = (entree * PRIX_REPLI_ENTREE + sortie * PRIX_REPLI_SORTIE) / 1_000_000
    return min(brut, COUT_MAX_APPEL)


def _cout_annonce(usage: dict[str, Any]) -> float | None:
    """Coût annoncé par l'API s'il est plausible ; None s'il est absent ou aberrant (logué)."""
    cout = usage.get("cost")
    if cout is None:
        return None
    ok = isinstance(cout, int | float) and not isinstance(cout, bool)
    if ok and math.isfinite(cout) and 0 <= cout <= COUT_MAX_APPEL:
        return float(cout)
    log.warning("coût annoncé inexploitable (%.60r), remplacé par l'estimation", cout)
    return None


def _lire_reponse(donnees: Any, caracteres_prompt: int = 0) -> Reponse:
    """Texte, jetons et coût d'une réponse « chat completions » ; ValueError si forme inattendue.

    Jetons ou coût absents ou aberrants sont estimés (longueur du prompt et de la réponse).
    """
    try:
        contenu = donnees["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError):
        raise ValueError("réponse sans choix exploitable") from None
    if not isinstance(contenu, str):
        raise ValueError("contenu de réponse non textuel")
    usage = donnees.get("usage") if isinstance(donnees, dict) else None
    usage = usage if isinstance(usage, dict) else {}
    entree = _entier(usage.get("prompt_tokens")) or _jetons(caracteres_prompt)
    sortie = _entier(usage.get("completion_tokens")) or _jetons(len(contenu))
    cout = _cout_annonce(usage)
    return Reponse(contenu, entree, sortie, _cout(entree, sortie) if cout is None else cout)


def _masquer(texte: str, cle: str | None) -> str:
    """Texte sans la clé API (entière) ni rien qui y ressemble (`sk-…`, `Bearer …`)."""
    if cle:
        texte = texte.replace(cle, "***")
    return _SECRET.sub("***", texte)


def _message_erreur(statut: int, corps: bytes, cle: str | None) -> str:
    """`HTTP <code>` et, si l'API en donne un, son message : masqué, puis tronqué."""
    try:
        detail = json.loads(corps)["error"]["message"]
    except (ValueError, KeyError, TypeError):
        detail = ""
    return f"HTTP {statut} {_masquer(' '.join(str(detail).split()), cle)[:150]}".strip()


def _caracteres(messages: list[dict[str, str]]) -> int:
    return sum(len(str(m.get("content", ""))) for m in messages)


class LlmClient:
    """Client OpenRouter. Sans clé (`actif` faux), tout appel lève `LlmDesactive`.

    Se ferme pour de bon (`ferme`, `raison_fermeture`) sur 401/402 ou après `ECHECS_MAX` échecs
    consécutifs. À fermer avec `close()` ou `with` : il libère son client HTTP.
    """

    def __init__(
        self,
        conn: psycopg.Connection,
        api_key: str | None,
        budget_mensuel_usd: float,
        http: httpx.Client | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._conn = conn
        self._cle = api_key
        self._budget = budget_mensuel_usd
        self._http = http or httpx.Client(timeout=TIMEOUT, follow_redirects=False)
        self._http_possede = http is None
        self._sleep = sleep
        self._raison_fermeture: str | None = None
        self._echecs = 0
        self._sans_raisonnement: set[str] = set()  # modèles qui refusent `reasoning` coupé
        self._verrou = threading.Lock()
        self._cumul = 0.0
        self._local = threading.local()

    def __repr__(self) -> str:
        return f"LlmClient(actif={self.actif})"

    def __enter__(self) -> LlmClient:
        return self

    def __exit__(self, *_exc: object) -> None:
        self.close()

    def close(self) -> None:
        """Libère le client HTTP s'il a été créé ici (un client fourni reste à son appelant)."""
        if self._http_possede:
            self._http.close()

    @property
    def actif(self) -> bool:
        return bool(self._cle) and not self.ferme

    @property
    def ferme(self) -> bool:
        """Vrai quand le client a renoncé à tout appel pour le reste de sa durée de vie."""
        return self._raison_fermeture is not None

    @property
    def raison_fermeture(self) -> str | None:
        return self._raison_fermeture

    def _fermer(self, raison: str) -> None:
        if self._raison_fermeture is None:
            self._raison_fermeture = f"{raison} : appels suivants annulés"
            log.warning("LLM désactivé jusqu'au prochain démarrage : %s", self._raison_fermeture)

    @property
    def cumul_usd(self) -> float:
        """Coût journalisé par ce client depuis sa création (échecs facturés compris)."""
        return self._cumul

    @property
    def dernier_cout(self) -> float:
        """Coût du dernier `appeler_json` de ce fil, relance et échec compris (même s'il a levé)."""
        return getattr(self._local, "cout", 0.0)

    def depense_du_mois(self) -> float:
        row = self._conn.execute(
            "select coalesce(sum(cout_usd), 0) from llm_calls "
            "where cree_le >= date_trunc('month', now())"
        ).fetchone()
        return float(row[0]) if row else 0.0

    def appeler_json(
        self, appel: Appel, messages: list[dict[str, str]], valider: Callable[[Any], T]
    ) -> T:
        """Réponse JSON validée par `valider` (qui lève ValueError si le contenu ne convient pas).

        Une seule relance si le JSON est invalide ; `JsonInvalide` ensuite. Le coût de l'appel,
        qu'il réussisse ou non, est lu ensuite dans `dernier_cout`.
        """
        self._local.cout = 0.0
        for essai in range(2):
            rep = self._envoyer(appel, messages)
            try:
                valide = valider(_extraire_json(rep.contenu))
            except ValueError as exc:  # JSONDecodeError en est une
                self._journaliser(appel, rep, "json_invalide", str(exc))
                log.warning("%s : JSON invalide (essai %d)", appel.tache, essai + 1)
                continue
            self._journaliser(appel, rep, "ok", None)
            return valide
        raise JsonInvalide(f"{appel.tache} : réponse JSON invalide après relance")

    def _envoyer(self, appel: Appel, messages: list[dict[str, str]]) -> Reponse:
        """Un appel HTTP (avec relances 429/5xx), plafond vérifié avant ; échecs journalisés."""
        if not self._cle:
            raise LlmDesactive("OPENROUTER_API_KEY absente")
        if self._raison_fermeture:
            raise LlmError(self._raison_fermeture)
        depense = self.depense_du_mois()
        if not depense < self._budget:  # `not <` : une dépense NaN ferme aussi
            raise BudgetDepasse(f"plafond mensuel atteint ({depense:.4f} / {self._budget:g} USD)")
        debut = time.monotonic()
        try:
            rep = self._poster(appel, messages)
        except LlmError as exc:
            if not isinstance(exc, _DejaJournalise):
                self._journaliser(appel, Reponse("", 0, 0, 0.0, _ms(debut)), "erreur", str(exc))
            self._noter_echec(str(exc))
            raise
        self._echecs = 0
        return replace(rep, latence_ms=_ms(debut))

    def _noter_echec(self, erreur: str) -> None:
        self._echecs += 1
        if self._echecs >= ECHECS_MAX:
            self._fermer(f"{self._echecs} échecs consécutifs (dernier : {erreur})")

    def _corps(self, appel: Appel, messages: list[dict[str, str]]) -> dict[str, Any]:
        return {
            "model": appel.modele,
            "messages": messages,
            "temperature": 0,
            "max_tokens": appel.max_tokens,
            "response_format": {"type": "json_object"},
            **({"reasoning": {"enabled": False}} if self._couper(appel) else {}),
            "provider": {"data_collection": "deny"},
            "usage": {"include": True},
        }

    def _couper(self, appel: Appel) -> bool:
        """Vrai si la requête doit porter `reasoning: {enabled: false}`."""
        if appel.raisonnement is True:
            return False
        return appel.raisonnement is False or appel.modele not in self._sans_raisonnement

    def _replier(self, appel: Appel, corps: dict[str, Any], statut: int, erreur: str) -> bool:
        """Retire `reasoning` du corps après un 400 qui le refuse (auto) ; mémorise le modèle."""
        if statut != 400 or appel.raisonnement is not None or "reasoning" not in corps:
            return False
        if "reasoning" not in erreur.lower():
            return False
        del corps["reasoning"]
        self._sans_raisonnement.add(appel.modele)
        log.info("%s : raisonnement obligatoire, appels suivants sans le couper", appel.modele)
        return True

    def _requete(self, corps: dict[str, Any]) -> tuple[int, str | None, bytes]:
        """Statut, `Retry-After` et corps (lu sur `MAX_CORPS` octets plus un, pour le détecter)."""
        entetes = {"Authorization": f"Bearer {self._cle}"}
        with self._http.stream("POST", OPENROUTER_URL, json=corps, headers=entetes) as rep:
            lu = bytearray()
            for morceau in rep.iter_bytes():
                lu += morceau
                if len(lu) > MAX_CORPS:
                    break
            return rep.status_code, rep.headers.get("Retry-After"), bytes(lu)

    def _poster(self, appel: Appel, messages: list[dict[str, str]]) -> Reponse:
        return self._poster_corps(appel, messages, self._corps(appel, messages))

    def _poster_corps(
        self, appel: Appel, messages: list[dict[str, str]], corps: dict[str, Any]
    ) -> Reponse:
        erreur, journalise = "échec", False
        for tentative in range(TENTATIVES_HTTP):
            debut = time.monotonic()
            attente = None
            journalise = False
            try:
                statut, attente, lu = self._requete(corps)
            except httpx.HTTPError as exc:
                erreur = f"réseau : {type(exc).__name__}"
                if isinstance(exc, httpx.TimeoutException):  # peut être facturé : on le trace
                    self._journaliser_estime(appel, messages, "delai", erreur, debut)
                    journalise = True
            else:
                if 200 <= statut < 300:
                    return self._decoder(appel, messages, lu, debut)
                erreur = _message_erreur(statut, lu, self._cle)
                if self._replier(appel, corps, statut, erreur):
                    return self._poster_corps(appel, messages, corps)
                self._verifier_statut(statut, erreur)
            if tentative + 1 < TENTATIVES_HTTP:
                self._sleep(self._delai(tentative, attente))
        classe = _DejaJournalise if journalise else LlmError
        raise classe(f"{erreur} après {TENTATIVES_HTTP} tentatives")

    def _decoder(
        self, appel: Appel, messages: list[dict[str, str]], lu: bytes, debut: float
    ) -> Reponse:
        try:
            if len(lu) > MAX_CORPS:
                raise ValueError(f"corps de plus de {MAX_CORPS} octets")
            return _lire_reponse(json.loads(lu), _caracteres(messages))
        except (ValueError, RecursionError) as exc:
            erreur = _masquer(f"réponse illisible : {exc}", self._cle)[:150]
            self._journaliser_estime(appel, messages, "illisible", erreur, debut)
            raise _DejaJournalise(erreur) from None

    def _journaliser_estime(
        self,
        appel: Appel,
        messages: list[dict[str, str]],
        statut: str,
        erreur: str,
        debut: float,
    ) -> None:
        """Échec qui a pu être facturé sans que l'API le dise : prompt + sortie maximale."""
        entree = _jetons(_caracteres(messages))
        rep = Reponse("", entree, appel.max_tokens, _cout(entree, appel.max_tokens), _ms(debut))
        self._journaliser(appel, rep, statut, erreur)

    def _verifier_statut(self, statut: int, erreur: str) -> None:
        if statut in STATUTS_FATALS:
            self._fermer(erreur)
            raise LlmError(self._raison_fermeture or erreur)
        if statut not in STATUTS_RELANCE:
            raise LlmError(erreur)

    @staticmethod
    def _delai(tentative: int, retry_after: str | None) -> float:
        """Attente avant la tentative suivante : `Retry-After` s'il est lisible, borné."""
        repli = 2.0**tentative
        try:
            voulu = float(retry_after) if retry_after is not None else repli
        except ValueError:
            voulu = repli
        if not math.isfinite(voulu):
            voulu = repli
        return min(max(voulu, 0.0), ATTENTE_MAX)

    def _journaliser(self, appel: Appel, rep: Reponse, statut: str, erreur: str | None) -> None:
        message = None if erreur is None else _masquer(erreur, self._cle)[:200]
        with self._verrou:
            self._cumul += rep.cout_usd
        self._local.cout = self.dernier_cout + rep.cout_usd
        self._conn.execute(
            "insert into llm_calls (tache, modele, tokens_entree, tokens_sortie, cout_usd, "
            "latence_ms, statut, erreur, sujet_id, article_id) "
            "values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
            (
                appel.tache,
                appel.modele,
                rep.tokens_entree,
                rep.tokens_sortie,
                rep.cout_usd,
                rep.latence_ms,
                statut,
                message,
                appel.sujet_id,
                appel.article_id,
            ),
        )

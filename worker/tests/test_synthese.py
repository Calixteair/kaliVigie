from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import psycopg
import pytest

from kalivigie_worker import synthese
from kalivigie_worker.config import Config
from kalivigie_worker.llm import BudgetDepasse, JsonInvalide, LlmError
from kalivigie_worker.packs import Pack
from kalivigie_worker.resume import Phrase, Resume
from kalivigie_worker.synthese import MAX_ECHECS, RapportSynthese, sujets_eligibles, synthetiser

CONFIG = Config(database_url="x", migrations_dir=Path("."), llm_budget_mensuel_usd=10.0)
PACKS = [Pack(i, i, 1, "", 14, False, (), {}, (), None, {"id": i}) for i in ("cyber", "ia")]  # noqa: E501
TEXTE = "Une faille critique du noyau a été corrigée par l'éditeur."
PASSE = datetime(2026, 1, 1, tzinfo=UTC)


class FauxClient:
    def __init__(self, depense: float = 0.0) -> None:
        self.actif = True
        self.ferme = False
        self.depense = depense

    def depense_du_mois(self) -> float:
        return self.depense


def resume_ok(titre: str = "Titre du modèle", **kw: Any) -> Resume:
    phrases = (Phrase("Une faille est corrigée.", 1, "citation réelle de l'article"),)
    return Resume(titre, phrases, True, (), 0.01, "m", **kw)


@pytest.fixture
def base(db: psycopg.Connection) -> psycopg.Connection:
    for p in PACKS:
        db.execute("insert into packs (id, nom, definition) values (%s, %s, '{}')", (p.id, p.id))
    db.execute("insert into sources (url, nom, niveau) values ('https://s/1', 'S', 'media')")
    return db


def sujet(
    db: psycopg.Connection,
    importance: float,
    domaines: tuple[str, ...] = ("cyber",),
    *,
    resume_le: datetime | None = None,
    nouveau: datetime | None = None,
    texte: str = TEXTE,
    evenement: bool = True,
    nb_articles: int = 2,
) -> int:
    sid = db.execute(
        "insert into sujets (titre, domaines, importance, resume_le, dernier_nouveau_le, "
        "nb_articles, resume) values ('Provisoire', %s, %s, %s, %s, %s, "
        '\'[{"phrase": "ancien"}]\') returning id',
        (list(domaines), importance, resume_le, nouveau, nb_articles),
    ).fetchone()[0]  # type: ignore[index]
    aid = db.execute(
        "insert into articles (source_id, url, titre, contenu, empreinte) "
        "values (1, %s, 'T', %s, 'e') returning id",
        (f"https://x/{sid}", texte),
    ).fetchone()[0]  # type: ignore[index]
    db.execute("insert into sujet_articles (sujet_id, article_id) values (%s, %s)", (sid, aid))
    if evenement:
        db.execute(
            "insert into evenements_sujet (sujet_id, type, description) "
            "values (%s, 'nouveau', 'n')",
            (sid,),
        )
    return sid


def nouvel_evenement(db: psycopg.Connection, sid: int) -> None:
    """Un événement `nouveau` créé maintenant, donc après toute tentative antérieure."""
    db.execute(
        "insert into evenements_sujet (sujet_id, type, description, cree_le) "
        "values (%s, 'nouveau', 'n2', clock_timestamp())",
        (sid,),
    )


def compteurs(db: psycopg.Connection, sid: int) -> tuple[Any, ...]:
    """(échecs, tentative posée, résumé écrit) du sujet."""
    return db.execute(  # type: ignore[return-value]
        "select resume_echecs, resume_tente_le is not null, resume_le is not null "
        "from sujets where id = %s",
        (sid,),
    ).fetchone()


def utilisateur(
    db: psycopg.Connection, niveau: str, pack: str = "cyber", actif: bool = True
) -> None:
    uid = db.execute(
        "insert into users (oidc_sub) values (%s) returning id", (f"u{niveau}{pack}{actif}",)
    ).fetchone()[0]  # type: ignore[index]
    db.execute(
        "insert into user_packs (user_id, pack_id, niveau, actif) values (%s, %s, %s, %s)",
        (uid, pack, niveau, actif),
    )


def ids(db: psycopg.Connection, config: Config = CONFIG) -> list[int]:
    return [i for i, _ in sujets_eligibles(db, config, PACKS, 50)]


def test_sujet_d_un_seul_article_non_eligible(base: psycopg.Connection) -> None:
    seul, deux = sujet(base, 0.9, nb_articles=1), sujet(base, 0.8, nb_articles=2)
    assert ids(base) == [deux]
    assert seul not in ids(base)


def test_deuxieme_article_redite_rend_le_sujet_eligible(base: psycopg.Connection) -> None:
    """Un sujet jamais résumé qui atteint le seuil l'est, même si l'article ajouté est une redite.

    L'événement `nouveau` du premier article suffit : aucune tentative ne l'a encore dépassé.
    """
    sid = sujet(base, 0.9, nb_articles=1)
    assert ids(base) == []
    base.execute(
        "update sujets set nb_articles = 2 where id = %s", (sid,)
    )  # redite : pas d'événement
    assert ids(base) == [sid]


def test_sujet_d_un_seul_article_urgent_eligible(base: psycopg.Connection) -> None:
    par_criticite = sujet(base, 0.9, nb_articles=1)
    base.execute("update sujets set urgent_criticite = true where id = %s", (par_criticite,))
    par_tri = sujet(base, 0.8, nb_articles=1)
    base.execute("update sujet_articles set urgent = true where sujet_id = %s", (par_tri,))
    # Criticité calculée : l'urgence du tri LLM est ignorée (comme la diffusion)
    ignore = sujet(base, 0.7, nb_articles=1)
    base.execute("update sujets set criticite = 'faible' where id = %s", (ignore,))
    base.execute("update sujet_articles set urgent = true where sujet_id = %s", (ignore,))
    assert ids(base) == [par_criticite, par_tri]


def test_resume_min_articles_un_comme_avant(base: psycopg.Connection) -> None:
    seul = sujet(base, 0.9, nb_articles=1)
    assert ids(base, Config("x", Path("."), resume_min_articles=1)) == [seul]
    assert ids(base, Config("x", Path("."), resume_min_articles=3)) == []


def test_requete_filtre_sur_le_nombre_d_articles_et_l_urgence(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Sans base : la condition SQL et son paramètre sont bien transmis."""
    vu: dict[str, Any] = {}

    class Conn:
        def execute(self, sql: str, params: tuple[Any, ...] = ()) -> Any:
            vu["sql"], vu["params"] = sql, params
            return self

        def fetchall(self) -> list[Any]:
            return []

    cfg = Config("x", Path("."), resume_min_articles=4)
    monkeypatch.setattr(synthese, "_seuils_par_pack", lambda *_: {"cyber": 0.4})
    sujets_eligibles(Conn(), cfg, PACKS, 5)  # type: ignore[arg-type]
    assert "s.nb_articles >= %s or " in vu["sql"]
    assert "s.urgent_criticite" in vu["sql"]
    assert vu["params"][1] == 4
    assert vu["sql"].count("%s") == len(vu["params"])


def test_sans_utilisateur_niveau_par_defaut(base: psycopg.Connection) -> None:
    bas, haut = sujet(base, 0.1), sujet(base, 0.45)
    assert ids(base) == [haut]
    assert bas not in ids(base)
    assert ids(base, Config("x", Path("."), niveau_par_defaut="tout")) == [haut, bas]
    assert ids(base, Config("x", Path("."), niveau_par_defaut="majeur")) == []


def test_niveaux_des_utilisateurs_par_domaine(base: psycopg.Connection) -> None:
    utilisateur(base, "majeur", "cyber")
    base.execute("insert into user_packs (user_id, pack_id, niveau) values (1, 'ia', 'tout')")
    cyber_moyen = sujet(base, 0.5, ("cyber",))
    cyber_majeur = sujet(base, 0.8, ("cyber",))
    ia_faible = sujet(base, 0.05, ("ia",))
    mixte = sujet(base, 0.05, ("cyber", "ia"))  # atteint « tout » pour ia
    assert set(ids(base)) == {cyber_majeur, ia_faible, mixte}
    assert cyber_moyen not in ids(base)


def test_pack_sans_ligne_prend_le_niveau_par_defaut(base: psycopg.Connection) -> None:
    utilisateur(base, "majeur", "cyber")  # aucune ligne pour « ia »
    sans_ligne, sous_le_defaut = sujet(base, 0.5, ("ia",)), sujet(base, 0.2, ("ia",))
    assert ids(base) == [sans_ligne]
    assert ids(base, Config("x", Path("."), niveau_par_defaut="tout")) == [
        sans_ligne,
        sous_le_defaut,
    ]


def test_utilisateur_le_plus_permissif_et_pack_inactif(base: psycopg.Connection) -> None:
    utilisateur(base, "majeur", "cyber")
    utilisateur(base, "important", "cyber")
    utilisateur(base, "tout", "ia", actif=False)
    s = sujet(base, 0.5, ("cyber",))
    assert ids(base) == [s]


def test_aucun_seuil_journalise(base: psycopg.Connection, caplog: pytest.LogCaptureFixture) -> None:
    utilisateur(base, "tout", "cyber", actif=False)
    base.execute(
        "insert into user_packs (user_id, pack_id, niveau, actif) values (1, 'ia', 'tout', false)"
    )
    sujet(base, 0.9)
    assert ids(base) == []
    assert "aucun seuil défini" in caplog.text


def test_nouveaute_par_evenement(base: psycopg.Connection) -> None:
    jamais = sujet(base, 0.5)
    sans_evenement = sujet(base, 0.5, evenement=False)
    deja = sujet(base, 0.5)
    base.execute("update sujets set resume_tente_le = now() + interval '1h' where id = %s", (deja,))
    neuf = sujet(base, 0.5)
    base.execute("update sujets set resume_tente_le = now() - interval '1h' where id = %s", (neuf,))
    assert set(ids(base)) == {jamais, neuf}
    assert sans_evenement not in ids(base) and deja not in ids(base)


def test_article_date_dans_le_futur_pas_de_boucle(
    base: psycopg.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    s = sujet(base, 0.5, nouveau=datetime.now(UTC) + timedelta(days=30))
    vus = _faux_resumer(monkeypatch, resume_ok())
    synthetiser(base, FauxClient(), CONFIG, PACKS, 10)  # type: ignore[arg-type]
    synthetiser(base, FauxClient(), CONFIG, PACKS, 10)  # type: ignore[arg-type]
    assert vus == [s] and ids(base) == []


def test_article_anterieur_au_resume_resume_quand_meme(
    base: psycopg.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    s = sujet(base, 0.5, resume_le=PASSE, nouveau=PASSE - timedelta(days=5))
    vus = _faux_resumer(monkeypatch, resume_ok())
    synthetiser(base, FauxClient(), CONFIG, PACKS, 10)  # type: ignore[arg-type]
    assert vus == [s] and ids(base) == []  # l'événement est neuf, quelle que soit la date d'article


def test_sujet_dormant_ignore(base: psycopg.Connection) -> None:
    s = sujet(base, 0.5)
    base.execute("update sujets set etat = 'dormant' where id = %s", (s,))
    assert ids(base) == []


def _faux_resumer(monkeypatch: pytest.MonkeyPatch, res: Resume | Exception) -> list[int]:
    vus: list[int] = []

    def faux(_client: object, sujet: Any, _articles: object, **_kw: object) -> Resume:
        vus.append(sujet.id)
        if isinstance(res, Exception):
            raise res
        return res

    monkeypatch.setattr(synthese, "resumer", faux)
    return vus


def test_persistance(base: psycopg.Connection, monkeypatch: pytest.MonkeyPatch) -> None:
    s = sujet(base, 0.5)
    _faux_resumer(monkeypatch, resume_ok(contradiction=True, retirees=2, fidelite_controlee=False))
    rapport = synthetiser(base, FauxClient(), CONFIG, PACKS, 10)  # type: ignore[arg-type]
    assert rapport == RapportSynthese(resumes=1)
    row = base.execute(
        "select titre, resume, resume_verifie, fidelite_controlee, phrases_retirees, "
        "contradiction, resume_le is not null from sujets where id = %s",
        (s,),
    ).fetchone()
    assert row == (
        "Titre du modèle",
        [
            {
                "phrase": "Une faille est corrigée.",
                "article_id": 1,
                "citation": "citation réelle de l'article",
            }
        ],
        True,
        False,
        2,
        True,
        True,
    )
    evt = base.execute(
        "select type, sujet_id from evenements_sujet where type = 'resume'"
    ).fetchall()
    assert evt == [("resume", s)]
    assert ids(base) == []  # plus de nouveau : pas repris
    assert compteurs(base, s) == (0, True, True)


def test_titre_vide_garde_le_precedent(
    base: psycopg.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    s = sujet(base, 0.5)
    _faux_resumer(monkeypatch, resume_ok(titre=""))
    synthetiser(base, FauxClient(), CONFIG, PACKS, 10)  # type: ignore[arg-type]
    assert base.execute("select titre from sujets where id = %s", (s,)).fetchone() == (
        "Provisoire",
    )


def test_resume_vide_pose_seulement_la_tentative(
    base: psycopg.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    s = sujet(base, 0.5)
    _faux_resumer(monkeypatch, Resume("Nouveau", (), False, (), 0.0, "m", retirees=3))
    rapport = synthetiser(base, FauxClient(), CONFIG, PACKS, 10)  # type: ignore[arg-type]
    assert (rapport.vides, rapport.resumes) == (1, 0)
    row = base.execute("select titre, resume, resume_le from sujets where id = %s", (s,)).fetchone()
    assert row == ("Provisoire", [{"phrase": "ancien"}], None)
    assert compteurs(base, s) == (0, True, False)
    assert base.execute(
        "select count(*) from evenements_sujet where type = 'resume'"
    ).fetchone() == (0,)
    assert ids(base) == []


def test_resume_vide_laisse_resume_le_et_avertissement(
    base: psycopg.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    s = sujet(base, 0.5, resume_le=PASSE)
    base.execute(
        "update sujets set avertissement = 'garde', relu_le = %s where id = %s", (PASSE, s)
    )
    _faux_resumer(monkeypatch, Resume("N", (), False, (), 0.0, "m", retirees=1))
    synthetiser(base, FauxClient(), CONFIG, PACKS, 10)  # type: ignore[arg-type]
    row = base.execute(
        "select resume_le, avertissement, relu_le from sujets where id = %s", (s,)
    ).fetchone()
    assert row == (PASSE, "garde", PASSE)


def test_echec_compte_puis_attend_du_nouveau(
    base: psycopg.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    s = sujet(base, 0.5)
    vus = _faux_resumer(monkeypatch, JsonInvalide("x"))
    for n in range(1, MAX_ECHECS + 1):  # un passage = une tentative, jusqu'à 3
        rapport = synthetiser(base, FauxClient(), CONFIG, PACKS, 10)  # type: ignore[arg-type]
        assert rapport.erreurs == 1 and compteurs(base, s) == (n, True, False)
    assert vus == [s] * MAX_ECHECS and ids(base) == []  # au-delà : plus retenté
    nouvel_evenement(base, s)  # un nouvel événement le remet dans la file
    assert ids(base) == [s]
    synthetiser(base, FauxClient(), CONFIG, PACKS, 10)  # type: ignore[arg-type]
    assert len(vus) == MAX_ECHECS + 1 and ids(base) == []
    _faux_resumer(monkeypatch, resume_ok())
    nouvel_evenement(base, s)
    synthetiser(base, FauxClient(), CONFIG, PACKS, 10)  # type: ignore[arg-type]
    assert compteurs(base, s) == (0, True, True)  # remis à zéro par un résumé réussi


def test_echec_exclu_du_reste_du_passage(
    base: psycopg.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    s = sujet(base, 0.5)
    vus = _faux_resumer(monkeypatch, LlmError("panne"))
    exclus: set[int] = set()
    synthetiser(base, FauxClient(), CONFIG, PACKS, 10, exclus=exclus)  # type: ignore[arg-type]
    synthetiser(base, FauxClient(), CONFIG, PACKS, 10, exclus=exclus)  # type: ignore[arg-type]
    assert vus == [s] and exclus == {s}


def test_sujet_sans_texte_compte_comme_echec(
    base: psycopg.Connection, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    s = sujet(base, 0.5, texte="")
    vus = _faux_resumer(monkeypatch, ValueError(f"sujet {s} : aucun article avec du texte"))
    rapport = synthetiser(base, FauxClient(), CONFIG, PACKS, 10)  # type: ignore[arg-type]
    assert rapport.erreurs == 1 and vus == [s]
    assert "pas de résumé" in caplog.text
    assert compteurs(base, s) == (1, True, False)


def test_exception_inattendue_journalisee_et_suite(
    base: psycopg.Connection, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    premier, second = sujet(base, 0.9), sujet(base, 0.5)

    def faux(_c: object, sujet: Any, _a: object, **_k: object) -> Resume:
        if sujet.id == premier:
            raise RuntimeError("bug")
        return resume_ok()

    monkeypatch.setattr(synthese, "resumer", faux)
    rapport = synthetiser(base, FauxClient(), CONFIG, PACKS, 10)  # type: ignore[arg-type]
    assert (rapport.erreurs, rapport.resumes) == (1, 1)
    assert "résumé en erreur" in caplog.text and compteurs(base, premier)[0] == 1
    assert compteurs(base, second) == (0, True, True)


def test_llm_ferme_n_est_pas_un_echec(
    base: psycopg.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    s = sujet(base, 0.5)
    client = FauxClient()

    def faux(_c: object, _s: object, _a: object, **_k: object) -> Resume:
        client.actif = False  # clé refusée : indisponibilité globale
        raise LlmError("401")

    monkeypatch.setattr(synthese, "resumer", faux)
    rapport = synthetiser(base, client, CONFIG, PACKS, 10)  # type: ignore[arg-type]
    assert rapport.erreurs == 0 and compteurs(base, s) == (0, False, False)


def test_garde_fou_budgetaire(base: psycopg.Connection, monkeypatch: pytest.MonkeyPatch) -> None:
    moyen, majeur = sujet(base, 0.5), sujet(base, 0.8)
    vus = _faux_resumer(monkeypatch, resume_ok())
    rapport = synthetiser(base, FauxClient(depense=8.5), CONFIG, PACKS, 10)  # type: ignore[arg-type]
    assert vus == [majeur]
    assert (rapport.resumes, rapport.sautes_budget) == (1, 1)
    synthetiser(base, FauxClient(depense=7.0), CONFIG, PACKS, 10)  # type: ignore[arg-type]
    assert vus == [majeur, moyen]  # sous 80 % : tout est résumé


def test_erreur_llm_ne_bloque_pas_les_autres(
    base: psycopg.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    premier, second = sujet(base, 0.9), sujet(base, 0.5)
    appels: list[int] = []

    def faux(_c: object, sujet: Any, _a: object, **_k: object) -> Resume:
        appels.append(sujet.id)
        if sujet.id == premier:
            raise LlmError("panne")
        return resume_ok()

    monkeypatch.setattr(synthese, "resumer", faux)
    rapport = synthetiser(base, FauxClient(), CONFIG, PACKS, 10)  # type: ignore[arg-type]
    assert (rapport.erreurs, rapport.resumes, appels) == (1, 1, [premier, second])


def test_budget_depasse_arrete_le_lot(
    base: psycopg.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    sujet(base, 0.9), sujet(base, 0.5)
    vus = _faux_resumer(monkeypatch, BudgetDepasse("plafond"))
    rapport = synthetiser(base, FauxClient(), CONFIG, PACKS, 10)  # type: ignore[arg-type]
    assert len(vus) == 1 and rapport.erreurs == 0


def test_client_inactif_et_arret(base: psycopg.Connection, monkeypatch: pytest.MonkeyPatch) -> None:
    sujet(base, 0.9)
    vus = _faux_resumer(monkeypatch, resume_ok())
    ferme = FauxClient()
    ferme.actif = False
    assert synthetiser(base, ferme, CONFIG, PACKS, 10) == RapportSynthese()  # type: ignore[arg-type]
    synthetiser(base, FauxClient(), CONFIG, PACKS, 10, lambda: True)  # type: ignore[arg-type]
    assert vus == []


def test_limite(base: psycopg.Connection, monkeypatch: pytest.MonkeyPatch) -> None:
    haut = sujet(base, 0.9)
    sujet(base, 0.5)
    vus = _faux_resumer(monkeypatch, resume_ok())
    synthetiser(base, FauxClient(), CONFIG, PACKS, 1)  # type: ignore[arg-type]
    assert vus == [haut]

import random  # noqa: S311  (mélange reproductible d'un test)
from datetime import timedelta

import psycopg
from diffusion_outils import APRES_7H, HIER, config, niveau, pack, sujet, utilisateur

from kalivigie_worker.diffusion.selection import (
    SujetRetenu,
    a_retenir,
    selectionner,
)


def titres(db: psycopg.Connection, user: int, **kw: object) -> list[str]:
    sel = selectionner(db, config(**kw), user, HIER)  # type: ignore[arg-type]
    return sorted(s.titre for s in sel.sujets)


def monde(db: psycopg.Connection) -> int:
    for pid in ("cyber", "ia", "fuites", "geopolitique"):
        pack(db, pid, pid.capitalize())
    return utilisateur(db, "alice")


def test_niveaux_domaines_inactifs_et_defaut(db: psycopg.Connection) -> None:
    u = monde(db)
    niveau(db, u, "cyber", "majeur")
    niveau(db, u, "ia", "tout")
    niveau(db, u, "fuites", "tout", actif=False)
    sujet(db, "cyber moyen", ["cyber"], 0.5)  # sous le seuil majeur
    sujet(db, "cyber majeur", ["cyber"], 0.8)
    sujet(db, "cyber urgent", ["cyber"], 0.1, urgent_criticite=True)  # l'urgent passe toujours
    sujet(db, "ia faible", ["ia"], 0.05)  # niveau « tout »
    sujet(db, "fuite inactive", ["fuites"], 0.9)
    sujet(db, "geo sous seuil", ["geopolitique"], 0.3)  # pack sans ligne : « important » (0,4)
    sujet(db, "geo important", ["geopolitique"], 0.45)
    assert titres(db, u) == ["cyber majeur", "cyber urgent", "geo important", "ia faible"]


def test_niveau_par_defaut_et_seuils_de_la_config(db: psycopg.Connection) -> None:
    u = monde(db)
    sujet(db, "geo", ["geopolitique"], 0.3)
    assert titres(db, u) == []
    assert titres(db, u, niveau_par_defaut="tout") == ["geo"]
    assert titres(db, u, seuil_important=0.2) == ["geo"]


def test_urgence_du_tri_sans_criticite_et_sujet_inactif(db: psycopg.Connection) -> None:
    u = monde(db)
    s = sujet(db, "urgent llm", ["cyber"], 0.1)
    src = db.execute(
        "insert into sources (nom, url, niveau) values ('s', 'https://s.test/f', 'media')"
        " returning id"
    ).fetchone()[0]  # type: ignore[index]
    art = db.execute(
        "insert into articles (source_id, url, titre, empreinte)"
        " values (%s, 'https://s.test/a', 'a', 'e')"
        " returning id",
        (src,),
    ).fetchone()[0]  # type: ignore[index]
    db.execute(
        "insert into sujet_articles (sujet_id, article_id, urgent) values (%s, %s, true)", (s, art)
    )
    sujet(db, "dormant", ["cyber"], 0.9, etat="dormant")
    assert titres(db, u) == ["urgent llm"]


def test_statut_lu_et_pas_interesse_exclus(db: psycopg.Connection) -> None:
    u = monde(db)
    autre = utilisateur(db, "bob")
    lu = sujet(db, "lu", ["cyber"], 0.9)
    pas = sujet(db, "pas interesse", ["cyber"], 0.9)
    plus_tard = sujet(db, "plus tard", ["cyber"], 0.9)
    sujet(db, "a trier", ["cyber"], 0.9)
    for sid, type_ in ((lu, "lu"), (pas, "archive"), (plus_tard, "plus_tard"), (plus_tard, "lu")):
        db.execute(
            "insert into feedback (user_id, sujet_id, type) values (%s, %s, %s)", (u, sid, type_)
        )
    assert titres(db, u) == ["a trier", "plus tard"]
    assert len(titres(db, autre)) == 4  # le retour d'Alice ne touche pas Bob


def test_nouveau_depuis_le_dernier_digest(db: psycopg.Connection) -> None:
    u = monde(db)
    sujet(db, "ancien", ["cyber"], 0.9, nouveau_le=HIER - timedelta(hours=1))
    sujet(db, "recent", ["cyber"], 0.9, nouveau_le=APRES_7H)
    assert titres(db, u) == ["recent"]
    sel = selectionner(db, config(), u, APRES_7H + timedelta(minutes=1))
    assert sel.sujets == ()


def test_un_sujet_dans_deux_domaines_une_seule_fois(db: psycopg.Connection) -> None:
    u = monde(db)
    sujet(db, "double", ["ia", "cyber"], 0.9)
    sel = selectionner(db, config(), u, HIER)
    assert [(s.titre, s.domaine) for s in sel.sujets] == [("double", "cyber")]


def un(i: int, *, urgent: bool = False, imp: float = 0.5, nb: int = 2) -> SujetRetenu:
    return SujetRetenu(i, f"t{i}", "cyber", "Cyber", None, imp, nb, urgent, False, None, "")


def test_a_retenir_est_deterministe() -> None:
    sujets = [
        un(1, imp=0.9, nb=1),
        un(2, imp=0.5, nb=9),
        un(3, urgent=True, imp=0.1),  # l'urgent d'abord
        un(4, imp=0.9, nb=4),  # à importance égale, plus de sources
        un(5, imp=0.9, nb=4),  # à tout égal, l'identifiant le plus petit
        un(6, imp=0.2),
    ]
    attendu = [3, 4, 5]
    for graine in range(5):
        melange = sujets[:]
        random.Random(graine).shuffle(melange)  # noqa: S311
        assert [s.id for s in a_retenir(melange)] == attendu
    assert [s.id for s in a_retenir(sujets, 5)] == [3, 4, 5, 1, 2]

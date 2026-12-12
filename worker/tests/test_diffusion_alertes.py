import json
from datetime import timedelta

import psycopg
from diffusion_outils import (
    APRES_7H,
    FauxNtfy,
    FauxSmtp,
    config,
    moyens,
    niveau,
    notifications,
    pack,
    sujet,
    utilisateur,
)

from kalivigie_worker.diffusion.alertes import alerter
from kalivigie_worker.diffusion.envois import enregistrer


def passer(db: psycopg.Connection, smtp: FauxSmtp, ntfy: FauxNtfy, quand=APRES_7H):  # noqa: ANN001
    return alerter(db, config(), moyens(smtp, ntfy), maintenant=quand)


def setup(db: psycopg.Connection, **colonnes: object) -> int:
    pack(db, "cyber", "Cybersécurité")
    return utilisateur(db, "alice", ntfy_topic="alice-topic", **colonnes)


def test_pas_de_rattrapage_au_premier_passage(db: psycopg.Connection) -> None:
    u = setup(db)
    ancien = sujet(db, "Urgent d'avant", ["cyber"], 0.1, urgent_criticite=True)
    smtp, ntfy = FauxSmtp(), FauxNtfy()
    rapport = passer(db, smtp, ntfy)
    assert (rapport.amorcees, rapport.envoyees) == (1, 0)
    assert ntfy.requetes == [] and smtp.messages == []
    assert notifications(db, "urgent") == [(u, ancien, "ntfy", "urgent")]  # marqué, pas envoyé
    assert passer(db, smtp, ntfy).envoyees == 0
    assert db.execute("select alertes_amorcees_le is not null from users").fetchone() == (True,)


def test_nouvel_urgent_alerte_une_seule_fois(db: psycopg.Connection) -> None:
    u = setup(db)
    passer(db, FauxSmtp(), FauxNtfy())  # amorçage
    nouveau = sujet(db, "Faille urgente", ["cyber"], 0.1, urgent_criticite=True, concerne=True)
    smtp, ntfy = FauxSmtp(), FauxNtfy()
    assert passer(db, smtp, ntfy).envoyees == 1
    corps = json.loads(ntfy.requetes[0].content)
    assert corps["topic"] == "alice-topic" and corps["priority"] == 4
    assert (
        corps["click"] == f"https://vigie.test/?s={nouveau}"
        and "Faille urgente" in corps["message"]
    )
    assert smtp.messages == []
    assert passer(db, smtp, ntfy).envoyees == 0 and len(ntfy.requetes) == 1  # jamais deux fois
    assert notifications(db, "urgent") == [(u, nouveau, "ntfy", "urgent")]


def test_index_unique_partiel_filet_de_securite(db: psycopg.Connection) -> None:
    u = setup(db)
    s = sujet(db, "Urgent", ["cyber"], 0.1, urgent_criticite=True)
    for _ in range(2):
        enregistrer(db, APRES_7H, (u, s), "ntfy", "urgent")
    assert len(notifications(db, "urgent")) == 1


def test_sans_topic_un_mail_court(db: psycopg.Connection) -> None:
    pack(db, "cyber", "Cybersécurité")
    u = utilisateur(db, "alice")
    passer(db, FauxSmtp(), FauxNtfy())
    s = sujet(db, "Faille <script>x</script>", ["cyber"], 0.1, urgent_criticite=True)
    smtp, ntfy = FauxSmtp(), FauxNtfy()
    assert passer(db, smtp, ntfy).envoyees == 1
    assert ntfy.requetes == [] and smtp.messages[0]["To"] == "alice@exemple.test"
    html = smtp.messages[0].get_body(("html",)).get_content()  # type: ignore[union-attr]
    assert "<script>" not in html and "&lt;script&gt;" in html
    assert notifications(db, "urgent") == [(u, s, "mail", "urgent")]


def test_visibilite_domaine_inactif_statut_et_preference(db: psycopg.Connection) -> None:
    u = setup(db)
    pack(db, "ia", "IA")
    niveau(db, u, "ia", "tout", actif=False)
    passer(db, FauxSmtp(), FauxNtfy())
    sujet(db, "Domaine coupé", ["ia"], 0.9, urgent_criticite=True)
    lu = sujet(db, "Déjà lu", ["cyber"], 0.9, urgent_criticite=True)
    db.execute("insert into feedback (user_id, sujet_id, type) values (%s, %s, 'lu')", (u, lu))
    sujet(db, "Pas urgent", ["cyber"], 0.9)
    sujet(db, "Vieux", ["cyber"], 0.9, urgent_criticite=True, maj_le=APRES_7H - timedelta(days=10))
    ntfy = FauxNtfy()
    assert passer(db, FauxSmtp(), ntfy).envoyees == 0 and ntfy.requetes == []
    db.execute("update users set alertes_urgentes = false")
    sujet(db, "Coupé par l'utilisateur", ["cyber"], 0.9, urgent_criticite=True)
    assert passer(db, FauxSmtp(), ntfy).envoyees == 0 and ntfy.requetes == []


def test_panne_ntfy_puis_nouvelle_tentative_sans_doublon(db: psycopg.Connection, caplog) -> None:  # noqa: ANN001
    setup(db)
    passer(db, FauxSmtp(), FauxNtfy())
    sujet(db, "Faille secrete", ["cyber"], 0.1, urgent_criticite=True)
    smtp, ntfy = FauxSmtp(), FauxNtfy()
    ntfy.statut = 503
    rapport = passer(db, smtp, ntfy)
    assert (rapport.envoyees, rapport.erreurs) == (0, 1)
    assert notifications(db, "urgent") == []
    assert "alice-topic" not in caplog.text and "Faille secrete" not in caplog.text
    ntfy.statut = 200
    assert passer(db, smtp, ntfy).envoyees == 1
    assert len(notifications(db, "urgent")) == 1


def test_nouvel_utilisateur_amorce_sans_rattrapage(db: psycopg.Connection) -> None:
    setup(db)
    sujet(db, "Urgent ancien", ["cyber"], 0.1, urgent_criticite=True)
    passer(db, FauxSmtp(), FauxNtfy())
    bob = utilisateur(db, "bob", ntfy_topic="bob-topic")
    ntfy = FauxNtfy()
    passer(db, FauxSmtp(), ntfy)
    assert ntfy.requetes == []
    assert (bob, "urgent") in {(n[0], n[3]) for n in notifications(db)}

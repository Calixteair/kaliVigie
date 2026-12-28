import json
from datetime import UTC, datetime, timedelta

import psycopg
import pytest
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

from kalivigie_worker.diffusion.alertes import INTERVALLE_ALERTES, alerter, intervalle_ecoule
from kalivigie_worker.diffusion.envois import enregistrer


@pytest.mark.parametrize(
    ("ecart", "attendu"),
    [
        (None, True),  # aucun envoi précédent
        (timedelta(0), False),
        (INTERVALLE_ALERTES - timedelta(seconds=1), False),
        (INTERVALLE_ALERTES, True),
        (timedelta(days=2), True),
    ],
)
def test_intervalle_ecoule(ecart: timedelta | None, attendu: bool) -> None:
    quand = datetime(2026, 12, 12, 8, 0, tzinfo=UTC)
    assert intervalle_ecoule(None if ecart is None else quand - ecart, quand) is attendu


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
    assert (rapport.amorcees, rapport.sujets_envoyes) == (1, 0)
    assert ntfy.requetes == [] and smtp.messages == []
    assert notifications(db, "urgent") == [(u, ancien, "ntfy", "urgent")]  # marqué, pas envoyé
    assert passer(db, smtp, ntfy).sujets_envoyes == 0
    assert db.execute("select alertes_amorcees_le is not null from users").fetchone() == (True,)


def test_nouvel_urgent_alerte_une_seule_fois(db: psycopg.Connection) -> None:
    u = setup(db)
    passer(db, FauxSmtp(), FauxNtfy())  # amorçage
    nouveau = sujet(db, "Faille urgente", ["cyber"], 0.1, urgent_criticite=True, concerne=True)
    smtp, ntfy = FauxSmtp(), FauxNtfy()
    assert passer(db, smtp, ntfy).sujets_envoyes == 1
    corps = json.loads(ntfy.requetes[0].content)
    assert corps["topic"] == "alice-topic" and corps["priority"] == 4
    assert (
        corps["click"] == f"https://vigie.test/?s={nouveau}"
        and "Faille urgente" in corps["message"]
    )
    assert smtp.messages == []
    assert (
        passer(db, smtp, ntfy).sujets_envoyes == 0 and len(ntfy.requetes) == 1
    )  # jamais deux fois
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
    assert passer(db, smtp, ntfy).sujets_envoyes == 1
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
    assert passer(db, FauxSmtp(), ntfy).sujets_envoyes == 0 and ntfy.requetes == []
    db.execute("update users set alertes_urgentes = false")
    sujet(db, "Coupé par l'utilisateur", ["cyber"], 0.9, urgent_criticite=True)
    assert passer(db, FauxSmtp(), ntfy).sujets_envoyes == 0 and ntfy.requetes == []


def test_panne_ntfy_puis_nouvelle_tentative_sans_doublon(db: psycopg.Connection, caplog) -> None:  # noqa: ANN001
    setup(db)
    passer(db, FauxSmtp(), FauxNtfy())
    sujet(db, "Faille secrete", ["cyber"], 0.1, urgent_criticite=True)
    smtp, ntfy = FauxSmtp(), FauxNtfy()
    ntfy.statut = 503
    rapport = passer(db, smtp, ntfy)
    assert (rapport.sujets_envoyes, rapport.erreurs) == (0, 1)
    assert notifications(db, "urgent") == []
    assert "alice-topic" not in caplog.text and "Faille secrete" not in caplog.text
    ntfy.statut = 200
    assert passer(db, smtp, ntfy).sujets_envoyes == 1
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


def test_trois_urgents_un_seul_mail_groupe(db: psycopg.Connection) -> None:
    pack(db, "cyber", "Cybersécurité")
    u = utilisateur(db, "alice")
    passer(db, FauxSmtp(), FauxNtfy())  # amorçage
    ids = [sujet(db, f"Faille {i}", ["cyber"], 0.1, urgent_criticite=True) for i in range(3)]
    smtp, ntfy = FauxSmtp(), FauxNtfy()
    assert passer(db, smtp, ntfy).sujets_envoyes == 3
    assert len(smtp.messages) == 1 and ntfy.requetes == []
    assert smtp.messages[0]["Subject"] == "kaliVigie : 3 alertes urgentes"
    texte = smtp.messages[0].get_body(("plain",)).get_content()  # type: ignore[union-attr]
    assert all(f"Faille {i}" in texte and f"/?s={ids[i]}" in texte for i in range(3))
    lignes = notifications(db, "urgent")
    assert sorted(lignes) == sorted((u, i, "mail", "urgent") for i in ids)
    dates = db.execute("select distinct envoye_le from notifications where type = 'urgent'")
    assert dates.fetchall() == [(APRES_7H,)]  # même date pour tout le groupe
    assert passer(db, smtp, ntfy).sujets_envoyes == 0 and len(smtp.messages) == 1


def test_groupe_ntfy_un_seul_message(db: psycopg.Connection) -> None:
    setup(db)
    passer(db, FauxSmtp(), FauxNtfy())
    for i in range(2):
        sujet(db, f"Faille {i}", ["cyber"], 0.1, urgent_criticite=True)
    ntfy = FauxNtfy()
    assert passer(db, FauxSmtp(), ntfy).sujets_envoyes == 2
    assert len(ntfy.requetes) == 1
    corps = json.loads(ntfy.requetes[0].content)
    assert corps["title"] == "kaliVigie : 2 alertes urgentes"
    assert "Faille 0" in corps["message"] and "Faille 1" in corps["message"]


def test_dix_par_envoi_le_reste_au_suivant(db: psycopg.Connection) -> None:
    setup(db)
    passer(db, FauxSmtp(), FauxNtfy())
    for i in range(12):
        sujet(db, f"Faille {i}", ["cyber"], 0.1, urgent_criticite=True)
    ntfy = FauxNtfy()
    assert passer(db, FauxSmtp(), ntfy).sujets_envoyes == 10
    assert passer(db, FauxSmtp(), ntfy).sujets_envoyes == 0  # intervalle
    assert passer(db, FauxSmtp(), ntfy, APRES_7H + INTERVALLE_ALERTES).sujets_envoyes == 2


def test_intervalle_minimal_entre_deux_envois(db: psycopg.Connection) -> None:
    setup(db)
    passer(db, FauxSmtp(), FauxNtfy())
    sujet(db, "Premier", ["cyber"], 0.1, urgent_criticite=True)
    ntfy = FauxNtfy()
    assert passer(db, FauxSmtp(), ntfy).sujets_envoyes == 1
    sujet(db, "Second", ["cyber"], 0.1, urgent_criticite=True)
    tot = APRES_7H + INTERVALLE_ALERTES - timedelta(minutes=1)
    assert passer(db, FauxSmtp(), ntfy, tot).sujets_envoyes == 0 and len(ntfy.requetes) == 1
    assert len(notifications(db, "urgent")) == 1
    sujet(db, "Troisième", ["cyber"], 0.1, urgent_criticite=True)
    assert passer(db, FauxSmtp(), ntfy, APRES_7H + INTERVALLE_ALERTES).sujets_envoyes == 2
    assert len(ntfy.requetes) == 2 and len(notifications(db, "urgent")) == 3


def test_panne_smtp_pendant_un_envoi_groupe(db: psycopg.Connection) -> None:
    pack(db, "cyber", "Cybersécurité")
    utilisateur(db, "alice")
    passer(db, FauxSmtp(), FauxNtfy())
    for i in range(3):
        sujet(db, f"Faille {i}", ["cyber"], 0.1, urgent_criticite=True)
    en_panne = FauxSmtp()
    en_panne.panne = True
    rapport = passer(db, en_panne, FauxNtfy())
    assert (rapport.sujets_envoyes, rapport.erreurs) == (0, 1)
    assert notifications(db, "urgent") == []
    smtp = FauxSmtp()
    assert passer(db, smtp, FauxNtfy()).sujets_envoyes == 3
    assert len(smtp.messages) == 1 and len(notifications(db, "urgent")) == 3


def test_alertes_coupees_puis_reactivees_sans_rattrapage(db: psycopg.Connection) -> None:
    u = setup(db)
    passer(db, FauxSmtp(), FauxNtfy())  # amorçage
    db.execute("update users set alertes_urgentes = false")
    anciens = [sujet(db, f"Ancien {i}", ["cyber"], 0.1, urgent_criticite=True) for i in range(2)]
    smtp, ntfy = FauxSmtp(), FauxNtfy()
    rapport = passer(db, smtp, ntfy)
    assert (rapport.amorcees, rapport.sujets_envoyes) == (2, 0)
    assert ntfy.requetes == [] and smtp.messages == []
    assert sorted(notifications(db, "urgent")) == sorted((u, a, "ntfy", "urgent") for a in anciens)
    db.execute("update users set alertes_urgentes = true")
    assert passer(db, smtp, ntfy).sujets_envoyes == 0  # rien à rattraper
    nouveau = sujet(db, "Nouveau", ["cyber"], 0.1, urgent_criticite=True)
    assert passer(db, smtp, ntfy).sujets_envoyes == 1  # le marquage n'a pas bloqué l'intervalle
    assert len(ntfy.requetes) == 1
    message = json.loads(ntfy.requetes[0].content)["message"]
    assert "Nouveau" in message and "Ancien" not in message
    assert (u, nouveau, "ntfy", "urgent") in notifications(db, "urgent")


def test_echec_d_ecriture_apres_envoi_journalise_et_remonte(
    db: psycopg.Connection, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    u = setup(db)
    passer(db, FauxSmtp(), FauxNtfy())
    sujet(db, "Faille", ["cyber"], 0.1, urgent_criticite=True)

    def casse(*_a: object, **_k: object) -> None:
        raise psycopg.OperationalError("écriture impossible")

    monkeypatch.setattr("kalivigie_worker.diffusion.alertes.enregistrer", casse)
    ntfy = FauxNtfy()
    with pytest.raises(psycopg.OperationalError):
        passer(db, FauxSmtp(), ntfy)
    assert len(ntfy.requetes) == 1  # envoyée avant l'échec d'écriture
    assert f"utilisateur {u}, 1 sujet(s)" in caplog.text

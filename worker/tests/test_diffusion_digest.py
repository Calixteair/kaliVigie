import json
from datetime import timedelta
from pathlib import Path

import psycopg
from diffusion_outils import (
    APRES_7H,
    AVANT_7H,
    HIER,
    FauxNtfy,
    FauxSmtp,
    config,
    moyens,
    notifications,
    pack,
    sujet,
    utilisateur,
)

from kalivigie_worker.diffusion.digest import apercu, envoyer_digests


def setup(db: psycopg.Connection, **colonnes: object) -> int:
    pack(db, "cyber", "Cybersécurité")
    return utilisateur(db, "alice", **colonnes)


def lancer(db: psycopg.Connection, smtp: FauxSmtp, ntfy: FauxNtfy, quand=APRES_7H, **kw):  # noqa: ANN001, ANN003
    return envoyer_digests(db, config(), moyens(smtp, ntfy), maintenant=quand, **kw)


def test_mail_du_matin_envoye_une_fois_par_jour(db: psycopg.Connection) -> None:
    u = setup(db)
    sujet(db, "Faille <script>alert(1)</script>", ["cyber"], 0.8)
    smtp, ntfy = FauxSmtp(), FauxNtfy()
    assert lancer(db, smtp, ntfy).envoyes == 1
    assert [m["To"] for m in smtp.messages] == ["alice@exemple.test"]
    assert "<script>alert" not in smtp.messages[0].as_string()
    assert notifications(db) == [(u, None, "mail", "digest")]
    assert lancer(db, smtp, ntfy, APRES_7H + timedelta(minutes=10)).envoyes == 0  # déjà parti
    assert len(smtp.messages) == 1


def test_rien_avant_l_heure_du_digest(db: psycopg.Connection) -> None:
    setup(db)
    sujet(db, "Faille", ["cyber"], 0.8, nouveau_le=AVANT_7H)
    smtp = FauxSmtp()
    assert lancer(db, smtp, FauxNtfy(), AVANT_7H).envoyes == 0 and not smtp.messages
    assert lancer(db, smtp, FauxNtfy(), APRES_7H).envoyes == 1


def test_digest_vide_non_envoye_et_non_journalise(db: psycopg.Connection) -> None:
    setup(db)
    sujet(db, "Sous le seuil", ["cyber"], 0.1)
    smtp, ntfy = FauxSmtp(), FauxNtfy()
    rapport = lancer(db, smtp, ntfy)
    assert (rapport.envoyes, rapport.vides) == (0, 1)
    assert smtp.messages == [] and ntfy.requetes == [] and notifications(db) == []


def test_seulement_le_nouveau_depuis_le_dernier_digest(db: psycopg.Connection) -> None:
    u = setup(db)
    db.execute(
        "insert into notifications (user_id, canal, type, envoye_le)"
        " values (%s, 'mail', 'digest', %s)",
        (u, HIER),
    )
    sujet(db, "Deja envoye", ["cyber"], 0.8, nouveau_le=HIER - timedelta(hours=2))
    sujet(db, "Nouveau", ["cyber"], 0.8, nouveau_le=HIER + timedelta(hours=5))
    smtp = FauxSmtp()
    lancer(db, smtp, FauxNtfy())
    texte = smtp.messages[0].get_body(("plain",)).get_content()  # type: ignore[union-attr]
    assert "Nouveau" in texte and "Deja envoye" not in texte


def test_panne_smtp_puis_nouvelle_tentative(db: psycopg.Connection, caplog) -> None:  # noqa: ANN001
    setup(db)
    sujet(db, "Faille secrete", ["cyber"], 0.8)
    smtp, ntfy = FauxSmtp(), FauxNtfy()
    smtp.panne = True
    rapport = lancer(db, smtp, ntfy)
    assert (rapport.envoyes, rapport.erreurs) == (0, 1)
    assert notifications(db) == []  # rien n'est journalisé avant le succès
    assert "alice" not in caplog.text and "Faille secrete" not in caplog.text
    smtp.panne = False
    rapport = lancer(db, smtp, ntfy, APRES_7H + timedelta(minutes=10))
    assert (rapport.envoyes, rapport.erreurs) == (1, 0)
    assert len(notifications(db)) == 1
    assert lancer(db, smtp, ntfy, APRES_7H + timedelta(minutes=20)).envoyes == 0  # pas de boucle


def test_ntfy_du_matin_avec_clic_vers_l_app(db: psycopg.Connection) -> None:
    u = setup(db, digest_mail=False, digest_ntfy=True, ntfy_topic="alice-topic")
    sujet(db, "Faille A", ["cyber"], 0.8, concerne=True)
    sujet(db, "Faille B", ["cyber"], 0.7)
    smtp, ntfy = FauxSmtp(), FauxNtfy()
    assert lancer(db, smtp, ntfy).envoyes == 1
    corps = json.loads(ntfy.requetes[0].content)
    assert corps["topic"] == "alice-topic" and corps["click"] == "https://vigie.test/"
    assert corps["message"].startswith("2 nouveaux sujets, 1 te concerne")
    assert "- Faille A" in corps["message"]
    assert smtp.messages == [] and notifications(db) == [(u, None, "ntfy", "digest")]


def test_preferences_sans_canal_et_ntfy_sans_topic(db: psycopg.Connection) -> None:
    setup(db, digest_mail=False, digest_ntfy=True)  # ntfy demandé, mais pas de topic
    sujet(db, "Faille", ["cyber"], 0.8)
    smtp, ntfy = FauxSmtp(), FauxNtfy()
    assert lancer(db, smtp, ntfy).envoyes == 0
    assert smtp.messages == [] and ntfy.requetes == []


def test_force_ignore_l_heure_et_le_deja_envoye(db: psycopg.Connection) -> None:
    u = setup(db)
    autre = utilisateur(db, "bob")
    sujet(db, "Faille", ["cyber"], 0.8)
    smtp, ntfy = FauxSmtp(), FauxNtfy()
    assert lancer(db, smtp, ntfy, AVANT_7H, user_id=u, force=True).envoyes == 1
    assert lancer(db, smtp, ntfy, AVANT_7H, user_id=u, force=True).envoyes == 1
    assert [m["To"] for m in smtp.messages] == ["alice@exemple.test"] * 2  # Bob n'est pas touché
    assert autre not in {n[0] for n in notifications(db)}


def test_sans_origine_rien_n_est_envoye(db: psycopg.Connection) -> None:
    setup(db)
    sujet(db, "Faille", ["cyber"], 0.8)
    smtp = FauxSmtp()
    rapport = envoyer_digests(
        db, config(origine_app=None), moyens(smtp, FauxNtfy()), maintenant=APRES_7H
    )
    assert rapport.ignore and smtp.messages == []


def test_apercu_ecrit_le_html_sans_envoyer_ni_journaliser(
    db: psycopg.Connection, tmp_path: Path
) -> None:
    u = setup(db)
    sujet(db, "Faille <b>x</b>", ["cyber"], 0.8)
    fichier = tmp_path / "apercu.html"
    contenu = apercu(db, config(), u, fichier, APRES_7H)
    assert contenu is not None
    html = fichier.read_text(encoding="utf-8")
    assert html.startswith("<!doctype html>") and "Faille &lt;b&gt;x&lt;/b&gt;" in html
    assert notifications(db) == []


def test_apercu_vide_n_ecrit_rien(db: psycopg.Connection, tmp_path: Path) -> None:
    u = setup(db)
    fichier = tmp_path / "apercu.html"
    assert apercu(db, config(), u, fichier, APRES_7H) is None and not fichier.exists()

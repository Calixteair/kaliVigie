import json
import logging
import smtplib

import httpx
import pytest
from diffusion_outils import FauxNtfy, FauxSmtp, config

from kalivigie_worker.diffusion.mail import envoyer
from kalivigie_worker.diffusion.ntfy import EnvoiEchec, publier


def test_mail_starttls_login_puis_envoi_multipart() -> None:
    smtp = FauxSmtp()
    envoyer(config(), "alice@exemple.test", "Sujet", "texte", "<p>html</p>", smtp=smtp)
    assert smtp.appels == ["connect smtp.test:587 timeout=20", "starttls", "login", "send", "quit"]
    msg = smtp.messages[0]
    assert msg["To"] == "alice@exemple.test" and msg["From"] == "vigie@exemple.test"
    assert msg["List-Unsubscribe"] == "<https://vigie.test/reglages>"
    assert msg.is_multipart()
    assert [p.get_content_type() for p in msg.iter_parts()] == ["text/plain", "text/html"]
    assert "<p>html</p>" in msg.get_body(("html",)).get_content()  # type: ignore[union-attr]


def test_mail_sans_identifiants_pas_de_login_et_port_par_defaut() -> None:
    smtp = FauxSmtp()
    cfg = config(smtp_user=None, smtp_password=None, smtp_port=None)
    envoyer(cfg, "alice@exemple.test", "S", "t", "<p>h</p>", smtp=smtp)
    assert "login" not in smtp.appels and smtp.appels[0].startswith("connect smtp.test:587")


@pytest.mark.parametrize(
    "adresse", ["", "pas-une-adresse", "a@b.test\nBcc: x@y.test", "a b@c.test"]
)
def test_mail_destinataire_invalide_refuse(adresse: str) -> None:
    smtp = FauxSmtp()
    with pytest.raises(EnvoiEchec):
        envoyer(config(), adresse, "S", "t", "h", smtp=smtp)
    assert smtp.messages == []


def test_mail_non_configure_refuse() -> None:
    with pytest.raises(EnvoiEchec):
        envoyer(config(smtp_host=None), "alice@exemple.test", "S", "t", "h", smtp=FauxSmtp())


def test_mail_panne_levee_sans_donnee_personnelle(caplog: pytest.LogCaptureFixture) -> None:
    smtp = FauxSmtp()
    smtp.panne = True
    with caplog.at_level(logging.DEBUG), pytest.raises(EnvoiEchec):
        envoyer(config(), "alice@exemple.test", "Titre secret", "t", "h", smtp=smtp)
    assert "alice" not in caplog.text and "Titre secret" not in caplog.text
    assert "SMTPConnectError" in caplog.text


def test_mail_refus_du_serveur_est_un_echec() -> None:
    class Refuse(FauxSmtp):
        def send_message(self, msg: object) -> None:
            raise smtplib.SMTPRecipientsRefused({})

    with pytest.raises(EnvoiEchec):
        envoyer(config(), "alice@exemple.test", "S", "t", "h", smtp=Refuse())


def test_ntfy_publication_json_avec_jeton() -> None:
    ntfy = FauxNtfy()
    publier(
        config(ntfy_token="tk-" + "test"),
        "topic_alice-1",
        titre="Titre é",
        message="corps",
        clic="https://vigie.test/",
        priorite=4,
        client=ntfy.client(),
    )
    r = ntfy.requetes[0]
    assert r.method == "POST" and str(r.url) == "https://ntfy.test"
    assert r.headers["Authorization"] == "Bearer tk-test"
    assert json.loads(r.content) == {
        "topic": "topic_alice-1",
        "title": "Titre é",
        "message": "corps",
        "click": "https://vigie.test/",
        "priority": 4,
    }


def test_ntfy_sans_jeton_pas_d_en_tete_et_message_borne() -> None:
    ntfy = FauxNtfy()
    publier(config(), "t", titre="t", message="x" * 9000, clic="c", client=ntfy.client())
    assert "Authorization" not in ntfy.requetes[0].headers
    assert len(json.loads(ntfy.requetes[0].content)["message"]) == 3500


@pytest.mark.parametrize("topic", ["", "a b", "a/b", "x" * 65, "é"])
def test_ntfy_topic_invalide_refuse(topic: str) -> None:
    ntfy = FauxNtfy()
    with pytest.raises(EnvoiEchec):
        publier(config(), topic, titre="t", message="m", clic="c", client=ntfy.client())
    assert ntfy.requetes == []


def test_ntfy_panne_http_et_reseau(caplog: pytest.LogCaptureFixture) -> None:
    ntfy = FauxNtfy()
    ntfy.statut = 503
    with caplog.at_level(logging.DEBUG), pytest.raises(EnvoiEchec):
        publier(config(), "topic-secret", titre="t", message="m", clic="c", client=ntfy.client())
    assert "topic-secret" not in caplog.text

    def coupe(_r: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("coupé")

    client = httpx.Client(transport=httpx.MockTransport(coupe))
    with pytest.raises(EnvoiEchec):
        publier(config(), "t", titre="t", message="m", clic="c", client=client)


def test_ntfy_non_configure() -> None:
    with pytest.raises(EnvoiEchec):
        publier(config(ntfy_url=None), "t", titre="t", message="m", clic="c")

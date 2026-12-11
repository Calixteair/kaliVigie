from kalivigie_worker.textes_llm import bloc, bloc_article, construire_messages, nettoyer


def test_exposants_et_fractions_non_alteres() -> None:
    assert nettoyer("débit 10⁶ et 1½", 100) == "débit 10⁶ et 1½"


def test_chevrons_pleine_chasse_et_angulaires() -> None:
    assert nettoyer("a＜b＞c ‹d› <e>", 100) == "a b c d e"


def test_controles_bidi_et_longueur() -> None:
    assert nettoyer("a\x00b‮c\n\nd", 100) == "a b c d"
    assert nettoyer("x" * 50, 10) == "x" * 10


def test_troncature_avant_nettoyage_borne_le_travail() -> None:
    assert nettoyer("mot " * 1_000_000, 8) == "mot mot"


def test_bloc_et_messages() -> None:
    assert bloc("ARTICLE", "J", ["a", "b"]) == "<<<ARTICLE-J>>>\na\nb\n<<<FIN-ARTICLE-J>>>"
    assert "Titre : T <b>" not in bloc_article("J", "T <b>", "début", 50, 50)
    msgs = construire_messages("x @@JETON@@", "J", ["p1", "p2"])
    assert msgs[0]["content"] == "x J" and msgs[1]["content"] == "p1\n\np2"

"""Métriques du banc des juges de fidélité (outil de mesure, pas de réseau)."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "outils"))

from banc_fidelite import couts, erreurs_communes, mesurer  # noqa: E402


def paire(i: int, fidele: bool, type_: str = "reel", douteux: bool = False) -> dict:
    return {"id": i, "type": type_, "fidele": fidele, "douteux": douteux}


GROUPES = {
    "a": [paire(0, True), paire(1, False, "piege"), paire(2, False, douteux=True)],
    "b": [paire(3, True)],
}


def verdicts(*oui: bool) -> dict:
    return {"verdicts": [{"fidele": o, "manque": ""} for o in oui], "cout": 0.01, "latence_s": 2.0}


def test_mesures_et_paires_douteuses() -> None:
    donnees = {"a": verdicts(False, False, True), "b": verdicts(True)}
    tout = mesurer(GROUPES, donnees)
    assert tout["paires"] == 4 and tout["accord"] == 0.5
    assert tout["rappel_infideles"] == 0.5 and tout["infideles_ratees"] == 1
    assert tout["faux_retraits"] == 1 and tout["taux_faux_retraits"] == 0.5
    assert tout["pieges"] == "1/1"
    sures = mesurer(GROUPES, donnees, sans_douteux=True)
    assert sures["paires"] == 3 and sures["rappel_infideles"] == 1.0


def test_groupe_en_echec_ne_compte_pas() -> None:
    donnees = {"a": {"json_invalide": "x", "cout": 0.02, "latence_s": 1.0}, "b": verdicts(True)}
    assert mesurer(GROUPES, donnees)["paires"] == 1
    bilan = couts(GROUPES, donnees)
    assert bilan["json_invalides"] == 1 and bilan["cout_appel"] == 0.015
    assert bilan["cout_resume"] == 0.0225


def test_erreurs_communes() -> None:
    tous = {"m1": {"a": verdicts(True, True, False)}, "m2": {"a": verdicts(False, True, False)}}
    assert erreurs_communes(GROUPES, tous) == ["[1] infidèle"]

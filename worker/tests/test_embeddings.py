import math
import os
import re
from pathlib import Path

import pytest

from kalivigie_worker.embeddings import (
    DIMENSION,
    EMPREINTES,
    FICHIER_MODELE,
    FICHIER_TOKENIZER,
    REVISION_DEFAUT,
    Embedder,
    FakeEmbedder,
    etiquette_modele,
    texte_article,
)


def test_texte_article_titre_et_debut_du_contenu():
    assert texte_article("Titre", "a" * 5000) == "Titre\n" + "a" * 1500
    assert texte_article("Titre", "  corps ") == "Titre\ncorps"


def test_texte_article_contenu_vide_sur_le_titre_seul():
    assert texte_article("Titre", "") == "Titre"
    assert texte_article("Titre", None) == "Titre"


def test_fake_embedder_deterministe_et_normalise():
    f = FakeEmbedder()
    a, b = f.encode_passages(["un texte", "un texte"])
    assert a == b
    assert len(a) == DIMENSION
    assert math.isclose(sum(x * x for x in a), 1.0, rel_tol=1e-9)
    assert f.encode_passages(["autre"])[0] != a
    assert f.encode_passages([]) == []


def test_embedder_modele_introuvable_hors_ligne(tmp_path):
    e = Embedder("kalivigie/inexistant", tmp_path)
    with pytest.raises(RuntimeError, match="introuvable"):
        e.encode_passages(["x"])


def test_dockerfile_aligne_sur_les_constantes():
    dockerfile = (Path(__file__).resolve().parents[1] / "Dockerfile").read_text()

    def arg(nom: str) -> str:
        return re.search(rf"^ARG {nom}=(\S+)$", dockerfile, re.MULTILINE).group(1)

    assert arg("EMBEDDING_REVISION") == REVISION_DEFAUT
    assert arg("EMBEDDING_SHA256_MODELE") == EMPREINTES[FICHIER_MODELE]
    assert arg("EMBEDDING_SHA256_TOKENIZER") == EMPREINTES[FICHIER_TOKENIZER]
    # Le build vérifie le fichier que le worker charge, sous la même révision
    assert f'"{FICHIER_MODELE}": os.environ["EMBEDDING_SHA256_MODELE"]' in dockerfile
    assert f'"{FICHIER_TOKENIZER}": os.environ["EMBEDDING_SHA256_TOKENIZER"]' in dockerfile


def test_modele_sans_avx512():
    """Le VPS de prod (Zen 2) n'a pas AVX-512 : pas la variante quantifiée avx512_vnni."""
    assert "avx512" not in FICHIER_MODELE
    assert re.fullmatch(r"[0-9a-f]{64}", EMPREINTES[FICHIER_MODELE])


def test_etiquette_change_avec_le_fichier_du_modele():
    """Les embeddings stockés sous l'ancienne étiquette seront recalculés."""
    etiquette = etiquette_modele("intfloat/multilingual-e5-small")
    assert etiquette == "intfloat/multilingual-e5-small:model"
    assert etiquette != "intfloat/multilingual-e5-small"


def test_revision_par_defaut_puis_variable(monkeypatch, tmp_path):
    monkeypatch.delenv("EMBEDDING_REVISION", raising=False)
    assert Embedder("m", tmp_path).revision == REVISION_DEFAUT
    monkeypatch.setenv("EMBEDDING_REVISION", "abc")
    assert Embedder("m", tmp_path).revision == "abc"
    assert Embedder("m", tmp_path, revision="def").revision == "def"


def produit(a: list[float], b: list[float]) -> float:
    return sum(x * y for x, y in zip(a, b, strict=True))


@pytest.mark.modele
def test_modele_reel_ordre_des_similarites():
    e = Embedder(
        os.environ.get("EMBEDDING_MODEL", "intfloat/multilingual-e5-small"),
        os.environ.get("EMBEDDING_CACHE") or None,
    )
    fr, en, loin = e.encode_passages(
        [
            "Faille critique dans FortiOS exploitée activement",
            "Critical FortiOS vulnerability exploited in the wild",
            "Recette de la tarte aux pommes à la cannelle",
        ]
    )
    assert len(fr) == DIMENSION
    assert produit(fr, en) > produit(fr, loin) + 0.02
    assert produit(fr, en) > produit(en, loin) + 0.02

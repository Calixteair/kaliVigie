"""Embeddings (P2) : e5 multilingue via ONNX Runtime (sans torch), et un faux embedder de test."""

from __future__ import annotations

import hashlib
import math
import os
import random
import threading
from collections.abc import Sequence
from pathlib import Path
from typing import Any

DIMENSION = 384
TAILLE_LOT = 8  # 32 dépasse 1536 Mo avec des textes de 512 jetons (docs/p2-reglage.md, Performance)
MAX_TOKENS = 512
MAX_CONTENU = 1500
# Export ONNX quantifié int8 (118 Mo) : 2,4x plus rapide que fp32, cos >= 0,99 avec la version fp32.
FICHIER_MODELE = "onnx/model_qint8_avx512_vnni.onnx"
FICHIER_TOKENIZER = "onnx/tokenizer.json"
FICHIERS = (FICHIER_MODELE, FICHIER_TOKENIZER)
# Révision (commit) du dépôt Hugging Face : le build et l'exécution (hors ligne) lisent la même, une
# branche mouvante ne changerait pas le modèle sous nos pieds. Les empreintes sha256 sont celles de
# cette révision, vérifiées au build (worker/Dockerfile : mêmes valeurs en ARG, un test compare).
# Changer de modèle : EMBEDDING_REVISION (et les ARG du Dockerfile), jamais « main ».
REVISION_DEFAUT = "614241f622f53c4eeff9890bdc4f31cfecc418b3"
EMPREINTES = {
    FICHIER_MODELE: "dd476dd0c2514e9b9be83aeb3853fac0763e0bdf4a71645407587d77c48a2d88",
    FICHIER_TOKENIZER: "0b44a9d7b51c3c62626640cda0e2c2f70fdacdc25bbbd68038369d14ebdf4c39",
}


def texte_article(titre: str, contenu: str | None) -> str:
    """Titre, saut de ligne, début du contenu ; le titre seul si le contenu est vide."""
    debut = (contenu or "").strip()[:MAX_CONTENU].strip()
    return f"{titre}\n{debut}" if debut else titre


def _normaliser(vecteur: Sequence[float]) -> list[float]:
    norme = math.sqrt(sum(x * x for x in vecteur)) or 1.0
    return [x / norme for x in vecteur]


class Embedder:
    """`modele` : dépôt Hugging Face avec export ONNX (défaut e5-small). Chargé au 1er encodage."""

    def __init__(
        self,
        modele: str,
        cache_dir: str | Path | None = None,
        hors_ligne: bool | None = None,
        revision: str | None = None,
    ) -> None:
        self.modele = modele
        self.revision = revision or os.environ.get("EMBEDDING_REVISION") or REVISION_DEFAUT
        self.cache_dir = str(cache_dir) if cache_dir else None
        self.hors_ligne = (
            os.environ.get("HF_HUB_OFFLINE") == "1" if hors_ligne is None else hors_ligne
        )
        self._verrou = threading.Lock()
        self._session: Any = None
        self._tokenizer: Any = None

    def _telecharger(self) -> tuple[Path, Path]:
        from huggingface_hub import hf_hub_download

        try:
            chemins = [
                Path(
                    hf_hub_download(
                        self.modele,
                        fichier,
                        revision=self.revision,
                        cache_dir=self.cache_dir,
                        local_files_only=self.hors_ligne,
                    )
                )
                for fichier in FICHIERS
            ]
        except Exception as exc:
            mode = "hors ligne, absent du cache" if self.hors_ligne else "téléchargement impossible"
            raise RuntimeError(
                f"Modèle d'embeddings « {self.modele} » (révision {self.revision[:12]}) "
                f"introuvable ({mode}, cache : {self.cache_dir or 'défaut'}) : {exc}"
            ) from exc
        return chemins[0], chemins[1]

    def _charger(self) -> None:
        with self._verrou:
            if self._session is not None:
                return
            import onnxruntime as ort
            from tokenizers import Tokenizer

            modele, tokenizer = self._telecharger()
            options = ort.SessionOptions()
            options.enable_cpu_mem_arena = False  # mémoire rendue après chaque lot
            options.intra_op_num_threads = 1
            options.inter_op_num_threads = 1
            tok = Tokenizer.from_file(str(tokenizer))
            tok.enable_truncation(MAX_TOKENS)
            tok.enable_padding()
            self._tokenizer = tok
            self._session = ort.InferenceSession(
                str(modele), options, providers=["CPUExecutionProvider"]
            )

    def _prefixe(self) -> str:
        return "passage: " if "e5" in self.modele.lower() else ""

    def _lot(self, textes: Sequence[str]) -> list[list[float]]:
        import numpy as np

        enc = self._tokenizer.encode_batch([self._prefixe() + t for t in textes])
        ids = np.array([e.ids for e in enc], dtype=np.int64)
        masque = np.array([e.attention_mask for e in enc], dtype=np.int64)
        entrees = {"input_ids": ids, "attention_mask": masque}
        if any(i.name == "token_type_ids" for i in self._session.get_inputs()):
            entrees["token_type_ids"] = np.zeros_like(ids)
        cachees = self._session.run(None, entrees)[0]
        somme = (cachees * masque[..., None]).sum(axis=1)
        moyenne = somme / masque.sum(axis=1, keepdims=True)
        moyenne /= np.linalg.norm(moyenne, axis=1, keepdims=True)
        return moyenne.tolist()

    def encode_passages(self, textes: list[str]) -> list[list[float]]:
        """Vecteurs normalisés de 384 dimensions, un par texte, encodés par lots de TAILLE_LOT."""
        if not textes:
            return []
        if self._session is None:
            self._charger()
        # Textes triés par longueur : moins de remplissage (donc de mémoire et de calcul) par lot.
        ordre = sorted(range(len(textes)), key=lambda i: len(textes[i]))
        sortie: list[list[float]] = [[] for _ in textes]
        for debut in range(0, len(ordre), TAILLE_LOT):
            indices = ordre[debut : debut + TAILLE_LOT]
            with self._verrou:  # une session à la fois : mémoire bornée
                vecteurs = self._lot([textes[i] for i in indices])
            for i, vecteur in zip(indices, vecteurs, strict=True):
                sortie[i] = vecteur
        return sortie


class FakeEmbedder:
    """Déterministe (hash du texte -> vecteur normalisé), sans modèle : pour les tests."""

    def encode_passages(self, textes: list[str]) -> list[list[float]]:
        return [self._vecteur(t) for t in textes]

    @staticmethod
    def _vecteur(texte: str) -> list[float]:
        graine = int.from_bytes(hashlib.sha256(texte.encode()).digest()[:8], "big")
        rng = random.Random(graine)  # noqa: S311 (déterminisme, pas de cryptographie)
        return _normaliser([rng.gauss(0.0, 1.0) for _ in range(DIMENSION)])

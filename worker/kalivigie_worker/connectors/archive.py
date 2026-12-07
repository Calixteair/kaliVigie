"""Lecture d'archives tar.gz en mémoire : taille décompressée comptée, en-têtes tar bornés.

`tarfile` n'offre ni borne sur les en-têtes (pax, noms longs) ni comptage du flux décompressé ;
ce lecteur minimal n'extrait rien sur disque et ne renvoie que les fichiers acceptés.
"""

from __future__ import annotations

import gzip
import io
import zlib
from collections.abc import Callable, Iterator

BLOC = 512
MAX_OCTETS_DECOMPRESSES = 250_000_000
MAX_ENTETE = 65_536
MAX_MEMBRE = 200_000
_ENTETES = {b"x", b"g", b"L", b"K"}  # pax étendu/global, nom long GNU, lien long GNU
_FICHIERS = {b"0", b"\0"}


class ArchiveInvalide(ValueError):
    """Archive corrompue, tronquée ou dépassant une borne."""


class _Flux:
    def __init__(self, contenu: bytes, limite: int) -> None:
        self._gz = gzip.GzipFile(fileobj=io.BytesIO(contenu))
        self._restant = limite

    def lire(self, n: int, *, strict: bool = True) -> bytes:
        self._restant -= n
        if self._restant < 0:
            raise ArchiveInvalide("archive trop volumineuse une fois décompressée")
        try:
            donnees = self._gz.read(n)
        except (OSError, EOFError, zlib.error) as e:
            raise ArchiveInvalide(f"flux gzip invalide : {e}") from e
        if strict and len(donnees) < n:
            raise ArchiveInvalide("archive tronquée")
        return donnees

    def passer(self, n: int) -> None:
        while n > 0:
            pas = min(n, 65_536)
            self.lire(pas)
            n -= pas


def _arrondi(taille: int) -> int:
    return -(-taille // BLOC) * BLOC


def _octal(champ: bytes) -> int:
    try:
        return int(champ.split(b"\0")[0].strip() or b"0", 8)
    except ValueError as e:
        raise ArchiveInvalide("taille tar illisible") from e


def _decoder(nom: bytes) -> str:
    return nom.split(b"\0")[0].decode("utf-8", "replace")


def _nom(bloc: bytes) -> str:
    nom = _decoder(bloc[:100])
    prefixe = _decoder(bloc[345:500]) if bloc[257:262] == b"ustar" else ""
    return f"{prefixe}/{nom}" if prefixe else nom


def _chemin_pax(donnees: bytes) -> str | None:
    pos = 0
    while pos < len(donnees):
        sep = donnees.find(b" ", pos)
        try:
            longueur = int(donnees[pos:sep])
        except ValueError as e:
            raise ArchiveInvalide("en-tête pax illisible") from e
        if sep < 0 or longueur <= sep - pos:
            raise ArchiveInvalide("en-tête pax illisible")
        cle, _, valeur = donnees[sep + 1 : pos + longueur].rstrip(b"\n").partition(b"=")
        if cle == b"size":
            raise ArchiveInvalide("taille pax non gérée")
        if cle == b"path":
            return valeur.decode("utf-8", "replace")
        pos += longueur
    return None


def chemin_sur(nom: str) -> bool:
    return bool(nom) and not nom.startswith("/") and ".." not in nom.split("/")


def membres(
    contenu: bytes,
    accepte: Callable[[str], bool],
    *,
    max_octets: int = MAX_OCTETS_DECOMPRESSES,
    max_entete: int = MAX_ENTETE,
    max_membre: int = MAX_MEMBRE,
) -> Iterator[tuple[str, bytes]]:
    """Fichiers réguliers de l'archive dont le chemin est sûr, accepté et d'au plus `max_membre`."""
    flux = _Flux(contenu, max_octets)
    nom_long: str | None = None
    while True:
        bloc = flux.lire(BLOC, strict=False)
        if len(bloc) < BLOC or not bloc.strip(b"\0"):
            return
        taille, genre = _octal(bloc[124:136]), bloc[156:157]
        if genre in _ENTETES:
            if taille > max_entete:
                raise ArchiveInvalide("en-tête tar trop grand")
            donnees = flux.lire(_arrondi(taille))[:taille]
            if genre == b"L":
                nom_long = _decoder(donnees)
            elif genre == b"x":
                nom_long = _chemin_pax(donnees) or nom_long
            continue
        nom, nom_long = nom_long or _nom(bloc), None
        if genre in _FICHIERS and taille <= max_membre and chemin_sur(nom) and accepte(nom):
            yield nom, flux.lire(_arrondi(taille))[:taille]
        else:
            flux.passer(_arrondi(taille))

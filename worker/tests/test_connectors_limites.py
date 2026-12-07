import gzip
import io
import itertools
import tarfile

import httpx
import pytest

from kalivigie_worker.connectors import archive, base
from kalivigie_worker.packs import SourceDef

URL = "https://x.example/f"


def client(handler) -> httpx.Client:
    return httpx.Client(transport=httpx.MockTransport(handler))


def tar_gz(*fichiers: tuple[str, bytes], format=tarfile.GNU_FORMAT) -> bytes:
    tampon = io.BytesIO()
    with tarfile.open(fileobj=tampon, mode="w:gz", format=format) as tar:
        for nom, data in fichiers:
            info = tarfile.TarInfo(nom)
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
    return tampon.getvalue()


def noms(contenu: bytes, **kw) -> list[str]:
    return [n for n, _ in archive.membres(contenu, lambda n: n.endswith(".xml"), **kw)]


# --- lecture bornée et échéance ---


def test_lecture_bornee_refuse_les_reponses_trop_grosses() -> None:
    c = client(lambda r: httpx.Response(200, content=b"x" * 2000))
    assert len(base.lire_borne(c, URL, base.Echeance(), limite=2000)) == 2000
    with pytest.raises(base.ConnecteurIndisponible, match="volumineuse"):
        base.lire_borne(c, URL, base.Echeance(), limite=1999)


def test_lecture_bornee_compte_le_flux_decompresse() -> None:
    corps = gzip.compress(b"0" * 100_000)  # ~100 octets annoncés, 100 Ko réels
    c = client(lambda r: httpx.Response(200, content=corps, headers={"content-encoding": "gzip"}))
    with pytest.raises(base.ConnecteurIndisponible, match="volumineuse"):
        base.lire_borne(c, URL, base.Echeance(), limite=10_000)


def test_lecture_bornee_sans_contenu_pour_post() -> None:
    c = client(lambda r: httpx.Response(200, content=r.content))
    assert base.lire_borne(c, URL, base.Echeance(), donnees={"q": "a"}) == b"q=a"


def test_echeance_depassee_entre_deux_blocs(monkeypatch: pytest.MonkeyPatch) -> None:
    """Un serveur au compte-gouttes : chaque lecture est dans son délai, le total non."""
    horloge = itertools.count(0.0, 100.0)  # +100 s à chaque lecture de l'horloge
    monkeypatch.setattr(base.time, "monotonic", lambda: next(horloge))
    echeance = base.Echeance(250.0)  # fin à 250 s (1re lecture : 0)
    c = client(lambda r: httpx.Response(200, content=iter([b"x"] * 10)))
    with pytest.raises(base.EcheanceDepassee):
        base.lire_borne(c, URL, echeance)


def test_echeance_pour_source() -> None:
    def src(**p: object) -> SourceDef:
        return SourceDef(nom="S", url=URL, niveau="officiel", connecteur="jorf", parametres=p)

    base.echeance_pour(src())
    base.echeance_pour(src(echeance_secondes=30))
    for mauvais in (0, -1, "5", True):
        with pytest.raises(ValueError, match="echeance_secondes"):
            base.echeance_pour(src(echeance_secondes=mauvais))


# --- archives tar.gz ---


def test_archive_lit_les_fichiers_acceptes() -> None:
    contenu = tar_gz(("a/b.xml", b"<a/>"), ("a/c.txt", b"x"))
    assert [(n, d) for n, d in archive.membres(contenu, lambda n: n.endswith(".xml"))] == [
        ("a/b.xml", b"<a/>")
    ]


@pytest.mark.parametrize("fmt", [tarfile.GNU_FORMAT, tarfile.PAX_FORMAT, tarfile.USTAR_FORMAT])
def test_archive_noms_longs_selon_le_format(fmt: int) -> None:
    long = "d/" + "x" * 90 + "/" + "y" * 90 + "/f.xml" if fmt != tarfile.USTAR_FORMAT else "d/f.xml"
    assert noms(tar_gz((long, b"1"), format=fmt)) == [long]


def test_archive_chemins_dangereux_ignores() -> None:
    contenu = tar_gz(
        ("../x.xml", b"1"), ("/etc/y.xml", b"1"), ("a/../z.xml", b"1"), ("ok.xml", b"1")
    )
    assert noms(contenu) == ["ok.xml"]


def test_archive_membre_trop_gros_saute_mais_suivants_lus() -> None:
    contenu = tar_gz(("gros.xml", b"x" * 5000), ("petit.xml", b"1"))
    assert noms(contenu, max_membre=100) == ["petit.xml"]


def test_archive_decompression_bornee() -> None:
    """Une petite archive qui se décompresse en beaucoup : refusée par le flux compté."""
    contenu = tar_gz(("vide.bin", b"\0" * 5_000_000), ("a.xml", b"1"))
    assert len(contenu) < 20_000
    with pytest.raises(archive.ArchiveInvalide, match="décompressée"):
        noms(contenu, max_octets=1_000_000)
    assert noms(contenu) == ["a.xml"]


def test_archive_entete_geant_refuse() -> None:
    long = "x" * 120_000
    with pytest.raises(archive.ArchiveInvalide, match="en-tête"):
        noms(tar_gz((long + "/a.xml", b"1"), format=tarfile.GNU_FORMAT))
    with pytest.raises(archive.ArchiveInvalide, match="en-tête"):
        noms(tar_gz((long + "/a.xml", b"1"), format=tarfile.PAX_FORMAT))


def test_archive_corrompue_ou_tronquee() -> None:
    bon = tar_gz(("a.xml", b"x" * 3000))
    for mauvais in (b"pas du gzip", bon[: len(bon) // 2]):
        with pytest.raises(archive.ArchiveInvalide):
            noms(mauvais)


def test_archive_taille_illisible() -> None:
    brut = bytearray(512)
    brut[124:136] = b"\x80" + b"\xff" * 11  # taille base-256 : non gérée
    with pytest.raises(archive.ArchiveInvalide, match="taille"):
        noms(gzip.compress(bytes(brut)))

import json

from kalivigie_worker.entites import MAX_CARACTERES, MAX_PAR_TYPE, MAX_VALEUR, Entites, Extracteur
from kalivigie_worker.packs import Pack


def pack(pack_id: str, regex: list[str] | None = None, liste: list[str] | None = None) -> Pack:
    entites: dict = {}
    if regex is not None:
        entites["regex"] = regex
    if liste is not None:
        entites["liste"] = liste
    return Pack(pack_id, pack_id, 1, "d", 7, False, (), entites, (), None, {})


def extraire(packs: list[Pack], titre: str, texte: str = "", ids: set[str] | None = None):
    return Extracteur(packs).extraire(
        titre, texte, ids if ids is not None else {p.id for p in packs}
    )


def test_motifs_integres():
    e = extraire(
        [],
        "cve-2026-1234 et CVE-2026-1234",
        "Règlement 32016R0679, arrêté JORFTEXT000049 NOR: INTD2412345A, 12345 abcd1234567z.",
    )
    assert e.forts["cve"] == ("CVE-2026-1234",)
    assert e.forts["celex"] == ("32016R0679",)
    assert e.forts["nor"] == ("INTD2412345A",)
    assert e.nb_forts() == 3


def test_motif_de_pack_et_type():
    p = pack("ia", regex=[r"GPT-\d+(?:\.\d+)?"])
    e = extraire([p], "GPT-5 et GPT-4.1 sortent")
    assert e.forts == {"motif:ia": ("GPT-4.1", "GPT-5")}


def test_motif_pack_cve_normalise_vers_cve_sans_doublon():
    p = pack("cyber", regex=[r"CVE-\d{4}-\d{4,7}"])
    e = extraire([p], "Faille CVE-2026-1234")
    assert e.forts == {"cve": ("CVE-2026-1234",)}


def test_seuls_les_packs_de_l_article():
    ps = [pack("ia", regex=[r"GPT-\d+"], liste=["OpenAI"]), pack("cyber", liste=["Fortinet"])]
    e = extraire(ps, "GPT-5 OpenAI Fortinet", ids={"cyber"})
    assert e.forts == {}
    assert e.termes == ("Fortinet",)


def test_termes_accents_casse_et_forme_du_pack():
    e = extraire([pack("geo", liste=["Israël", "Russie"])], "ISRAEL et russie")
    assert e.termes == ("Israël", "Russie")
    e = extraire([pack("geo", liste=["Israel"])], "Une frappe en israël")
    assert e.termes == ("Israel",)


def test_termes_mots_entiers():
    p = pack("ia", liste=["xAI", "Meta AI", "Gaza"])
    assert extraire([p], "Maxaïs, Gazassien, Meta AIR").termes == ()
    assert extraire([p], "(xAI) et Meta AI, à Gaza.").termes == ("Gaza", "Meta AI", "xAI")


def test_plafond_par_type():
    cves = " ".join(f"CVE-2026-{n:04d}" for n in range(1000, 1100))
    e = extraire(
        [pack("t", liste=[f"terme{n}" for n in range(80)])],
        cves,
        " ".join(f"terme{n}" for n in range(80)),
    )
    assert len(e.forts["cve"]) == MAX_PAR_TYPE
    assert len(e.termes) == MAX_PAR_TYPE


def test_texte_long_tronque():
    texte = "x" * MAX_CARACTERES + " CVE-2026-9999"
    assert extraire([], "t", texte).forts == {}
    assert extraire([], "t", "x" * 100 + " CVE-2026-9999").nb_forts() == 1


def test_valeur_geante_ignoree():
    p = pack("ia", regex=[r"Claude (?:\d|Opus|Sonnet|Haiku)\S*"])
    assert extraire([p], "Claude Opus" + "x" * 3000).forts == {}
    limite = "Claude Opus" + "x" * (MAX_VALEUR - 11)
    assert extraire([p], limite).forts == {"motif:ia": (limite,)}
    assert extraire([p], limite + "x").forts == {}


def test_to_json_est_une_chaine():
    e = Entites({"cve": ("CVE-2026-1234",)}, ("Fortinet",))
    assert json.loads(e.to_json()) == {"forts": {"cve": ["CVE-2026-1234"]}, "termes": ["Fortinet"]}


def test_pack_sans_entites_et_texte_vide():
    assert extraire([pack("vide")], "rien", "") == Entites({}, ())


def test_cve_refuse_les_chiffres_unicode() -> None:
    from kalivigie_worker.entites import CVE

    assert CVE.fullmatch("CVE-2026-0001") and CVE.fullmatch("cve-2026-12345")
    assert not CVE.fullmatch("CVE-2026-٠٠٠١") and not CVE.fullmatch("CVE-２０２６-0001")


def test_normaliser_et_motif_mot() -> None:
    from kalivigie_worker.entites import motif_mot, normaliser

    assert normaliser("  Café  SERVEUR\n") == "cafe serveur"
    assert motif_mot("Café  Serveur").search(normaliser("le cafe serveur"))
    assert not motif_mot("go").search("django")
    assert motif_mot("Go", casse=True).search("Go 1.25") and not motif_mot("Go", casse=True).search(
        "go"
    )
    assert motif_mot("  ") is None

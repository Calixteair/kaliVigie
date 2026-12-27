import random
import time
from types import SimpleNamespace

import pytest

from kalivigie_worker.citations import (
    elements_cles,
    elements_manquants,
    noms_absents,
    noms_propres,
    verifier,
    verifier_phrases,
    verifier_resume,
)

TEXTE = (
    "Microsoft a publié mardi un correctif pour une faille critique du noyau Windows. "
    "« L’éditeur recommande d’appliquer la mise à jour sans délai », a précisé le CERT-FR "
    "dans son bulletin. La faille est déjà exploitée par plusieurs groupes de pirates."
)
CITATION = "L'éditeur recommande d'appliquer la mise à jour sans délai"

ANGLAIS = (
    "The vendor did confirm the critical flaw affects all supported versions. "
    "The company reported 1,200 affected customers across the whole region. "
    "Researchers tracked the bug as CVE-2026-1234 in the public advisory. "
    "Microsoft released an emergency patch for the critical kernel vulnerability. "
    "The regulator approved the merger after a lengthy review of the transaction. "
    "The fund raised one million euros from private investors this quarter. "
    "Le ministre ne participera pas à la réunion européenne de jeudi prochain. "
    "A negative result: the vendor did not confirm the exploit was used in attacks."
)

# (citation inversant le sens, passage correct qui lui ressemble à plus de 0,90)
SENS_INVERSE = {
    "did confirm → did not confirm": "The vendor did not confirm the critical flaw affects all supported versions",  # noqa: E501
    "1,200 → 9,200": "The company reported 9,200 affected customers across the whole region",
    "CVE-2026-1234 → CVE-2026-1284": "Researchers tracked the bug as CVE-2026-1284 in the public advisory",  # noqa: E501
    "Microsoft → Google": "Google released an emergency patch for the critical kernel vulnerability",  # noqa: E501
    "approved → rejected": "The regulator rejected the merger after a lengthy review of the transaction",  # noqa: E501
    "million → billion": "The fund raised one billion euros from private investors this quarter",
    "ne participera pas → participera": "Le ministre participera à la réunion européenne de jeudi prochain",  # noqa: E501
    "did not confirm → did confirm": "the vendor did confirm the exploit was used in attacks",
}


def test_citation_exacte_et_passage_reel() -> None:
    v = verifier("pour une faille critique du noyau Windows", TEXTE)
    assert v.ok and v.score == 1.0
    assert v.position == TEXTE.find("pour une faille critique")
    assert v.passage == "pour une faille critique du noyau Windows"


def test_passage_est_le_texte_d_origine() -> None:
    v = verifier(CITATION.upper().replace(" ", "  "), TEXTE)
    assert v.ok and v.score == 1.0
    assert v.passage == "L’éditeur recommande d’appliquer la mise à jour sans délai"
    assert TEXTE[v.position : v.position + len(v.passage)] == v.passage


@pytest.mark.parametrize(
    "citation",
    [
        "L’ÉDITEUR   recommande d’appliquer la mise à jour",  # casse, apostrophes courbes
        "«L'éditeur recommande d'appliquer la mise à jour sans délai»",  # guillemets
        "L'éditeur  recommande   d'appliquer  la mise à jour",  # double espace
        "L'éditeur recommande, d'appliquer la mise à jour. Sans délai",  # ponctuation
        "dans son bulletin la faille est déjà exploitée par plusieurs",  # point entre phrases
        "le CERT–FR dans son bulletin la faille est déjà exploitée par",  # tiret demi-cadratin
    ],
)
def test_ecarts_tolerés(citation: str) -> None:
    assert verifier(citation, TEXTE).ok


@pytest.mark.parametrize("citation", SENS_INVERSE.values(), ids=SENS_INVERSE.keys())
def test_sens_inverse_refuse(citation: str) -> None:
    v = verifier(citation, ANGLAIS)
    assert not v.ok and v.position is None and v.passage is None
    assert v.score > 0.8  # similarité forte : seul le test mot à mot les arrête


def test_citation_correcte_voisine_acceptee() -> None:
    assert verifier("The vendor did confirm the critical flaw affects all supported", ANGLAIS).ok
    assert verifier("The company reported 1,200 affected customers across the whole", ANGLAIS).ok


def test_faute_de_frappe_refusee() -> None:
    v = verifier("L'éditeur recomande d'appliquer la mise à jour sans délai", TEXTE)
    assert not v.ok and 0.90 <= v.score < 1.0


def test_paraphrase_refusee() -> None:
    v = verifier("Il est conseillé par le fabricant d'installer rapidement le patch", TEXTE)
    assert not v.ok and v.position is None


def test_citation_inventee_refusee() -> None:
    assert not verifier("Apple a annoncé un nouveau téléphone pliable cette semaine", TEXTE).ok


@pytest.mark.parametrize(
    "citation",
    [
        "noyau Windows",  # courte
        "le noyau du système a été corrigé",  # moins de 40 caractères
        "a b c d e f g h i j k l m n o p q r s t u v w x y z",  # long mais aucun mot de 5 lettres
        "le la de un en au du et le la de un en au du et le la de un en au du",  # idem
        "mise à jour sans délai de la faille le",  # 6 mots mais 2 longs seulement
        "x" * 401,
    ],
)
def test_citation_generique_refusee(citation: str) -> None:
    assert not verifier(citation, f"{citation} {TEXTE}").ok


def test_longueur_limite_acceptee() -> None:
    mots = " ".join(f"mot{i:03d}x" for i in range(50))  # 7 caractères + espace
    assert 390 < len(mots) <= 400
    assert not verifier(mots + " mot050x", f"{mots} mot050x").ok  # 408 caractères
    assert verifier(mots, f"début {mots} fin").ok


def test_texte_plus_court_que_la_citation() -> None:
    assert not verifier("un texte bien plus long que celui de l'article", "un texte court").ok


def test_exposants_et_fractions_non_alteres() -> None:
    texte = "Le débit atteint 10⁶ paquets par seconde, soit 1½ fois la capacité nominale prévue."
    assert verifier("atteint 10⁶ paquets par seconde, soit 1½ fois la capacité", texte).ok
    assert not verifier("atteint 106 paquets par seconde, soit 1½ fois la capacité", texte).ok
    assert not verifier("atteint 10⁶ paquets par seconde, soit 11⁄2 fois la capacité", texte).ok


# Garde-fou contre un emballement (quadratique : plusieurs secondes), pas une mesure fine : ~30 ms
# en local, mais l'agent CI partagé (tests de l'app en parallèle) a déjà dépassé 200 ms.
SEUIL_S = 1.0


def test_grand_texte_sans_emballement() -> None:
    mots = random.Random(1).choices(  # noqa: S311
        ["alpha", "bravo", "charlie", "delta", "echo", "foxtrot", "golf", "hotel"], k=40_000
    )
    texte = " ".join(mots)[:200_000]
    citation = "alpha bravo charlie delta echo foxtrot golf hotel india juliett"
    debut = time.perf_counter()
    verifier(citation, texte)
    assert verifier(" ".join(mots[100:112]), texte).ok
    verifier("phrase totalement absente du texte des articles", texte)
    assert (time.perf_counter() - debut) / 3 < SEUIL_S


def test_texte_repetitif_sans_emballement() -> None:
    texte = "alpha " * 30_000
    debut = time.perf_counter()
    assert verifier("alpha " * 12, texte).ok
    assert not verifier("alpha " * 12 + "bravo", texte).ok
    assert (time.perf_counter() - debut) < SEUIL_S


def _resume(*phrases: tuple[int, str]) -> SimpleNamespace:
    return SimpleNamespace(phrases=[SimpleNamespace(article_id=a, citation=c) for a, c in phrases])


def test_verifier_resume_indices_fautifs() -> None:
    resume = _resume(
        (1, CITATION), (1, "citation inventée qui ne figure nulle part"), (9, CITATION)
    )
    assert verifier_resume(resume, {1: TEXTE}) == [1, 2]  # type: ignore[arg-type]


def test_citation_en_double_fautive() -> None:
    resume = _resume(
        (1, CITATION), (1, CITATION.upper()), (1, "une faille critique du noyau Windows")
    )
    assert verifier_resume(resume, {1: TEXTE}) == [1, 2]  # type: ignore[arg-type]  # 3e : trop courte


def test_titre_et_extrait_verifies_separement() -> None:
    textes = {1: ("Faille critique dans le noyau", "Microsoft publie un correctif pour la faille")}
    chevauche = "Faille critique dans le noyau Microsoft publie un correctif"
    seul = "Microsoft publie un correctif pour la faille"
    resume = _resume((1, chevauche), (1, seul))
    verifs = verifier_phrases(resume, textes)  # type: ignore[arg-type]
    assert [v.ok for v in verifs] == [False, True]


# --- éléments clés : la citation contient-elle ce que dit la phrase ? ---

DROID = (
    "En novembre 2024, des chercheurs de Microsoft et de l'université de Chicago "
    "ont publié DroidSpeak"
)
DROID_CITATION = "permet à deux modèles de même architecture de partager leur cache d'attention"


def test_elements_droidspeak() -> None:
    assert elements_cles(DROID) == {"2024"}
    assert noms_propres(DROID) == {"microsoft", "chicago", "droidspeak"}
    assert elements_manquants(DROID, DROID_CITATION) == {"2024"}
    assert noms_absents(DROID, DROID_CITATION) == {"microsoft", "chicago", "droidspeak"}
    complete = (
        "In November 2024, researchers at Microsoft and the University of Chicago "
        "released DroidSpeak"
    )
    assert elements_manquants(DROID, complete) == set()
    assert noms_absents(DROID, complete) == set()


@pytest.mark.parametrize("ecriture", ["1,200", "1 200", "1.200", "1200", "1 200", "1 200"])
def test_nombres_normalises(ecriture: str) -> None:
    assert elements_cles(f"Il y a {ecriture} serveurs touchés.") == {"1200"}
    assert (
        elements_manquants(f"Il y a {ecriture} serveurs touchés.", "about 1 200 servers") == set()
    )


def test_nombre_different_manque() -> None:
    assert elements_manquants("Il y a 9,200 serveurs touchés.", "about 1 200 servers") == {"9200"}


def test_decimale_et_pourcentage() -> None:
    assert elements_cles("Une hausse de 3,5 % et de 12%.") == {"3.5", "12"}
    assert elements_manquants("Une hausse de 3,5 %.", "a rise of 3.50 percent") == set()
    assert elements_manquants("Une hausse de 3,5 %.", "a rise of 35 percent") == {"3.5"}
    assert elements_cles("0,500 point") == {"0.5"}


def test_nombre_colle_a_une_lettre_ou_voisin_ignore() -> None:
    assert elements_cles("en 2024 200 hôtes") == {"2024", "200"}
    assert elements_cles("la 5G de H100") == set()
    assert noms_propres("la 5G de H100") == {"h100"}


def test_identifiants() -> None:
    phrase = "La faille CVE-2026-0342 est corrigée en version 2.4.1 (v3.1) du règlement 32016R0679."
    assert elements_cles(phrase) == {"cve-2026-0342", "2.4.1", "3.1", "32016r0679"}
    assert elements_manquants(phrase, "fixed cve-2026-0342 in 2.4.1, v3.1, 32016R0679") == set()
    assert elements_manquants(phrase, "CVE-2026-0343 in 2.4.2") == {
        "cve-2026-0342",
        "2.4.1",
        "3.1",
        "32016r0679",
    }


def test_nor_et_date_numerique() -> None:
    assert elements_cles("Décret INTX2301234A du 24.12.2026.") == {"intx2301234a", "2026"}
    assert elements_cles("Publié le 2026-12-24.") == {"2026"}


def test_noms_propres_fr_et_citation_en() -> None:
    phrase = "Selon l'ANSSI, Microsoft et Google ont corrigé la faille de Windows."
    citation = "Microsoft and Google fixed the Windows flaw, ANSSI said."
    assert noms_propres(phrase) == {"anssi", "microsoft", "google", "windows"}
    assert noms_absents(phrase, citation) == set()
    assert noms_absents(phrase, "Google fixed it.") == {"anssi", "microsoft", "windows"}


def test_nom_traduit_n_est_pas_une_faute_de_couche_1() -> None:
    phrase = "La Première dame a quitté le PDG avant Noël."
    citation = "The First Lady left the CEO before Christmas, officials said."
    assert elements_cles(phrase) == set()
    assert elements_manquants(phrase, citation) == set()
    assert noms_absents(phrase, citation) == {"premiere", "noel", "pdg"}


def test_chiffre_manquant_reste_faute_meme_avec_noms_traduits() -> None:
    phrase = "La Première dame a signé 12 décrets."
    citation = "The First Lady signed decrees on Monday, officials said."
    assert elements_manquants(phrase, citation) == {"12"}


def test_debut_de_phrase_non_compte() -> None:
    assert noms_propres("Microsoft a corrigé la faille. Google aussi. Selon Apple") == {"apple"}
    assert noms_propres("« Samsung » a publié « Tizen »") == {"tizen"}
    assert noms_propres("Le CISA a réagi") == {"cisa"}


def test_mois_et_jours_ignores() -> None:
    assert elements_cles("Le lundi 3 Décembre, puis en January et Monday, mercredi") == {"3"}
    assert noms_propres("Le lundi 3 Décembre, puis en January et Monday, mercredi") == set()
    assert noms_absents("Annoncé en Décembre", "announced in December") == set()


def test_noms_courts_ou_communs_ignores() -> None:
    assert noms_propres("Le gouvernement de l'UE et l'IA, The Fed") == {"fed"}
    assert noms_propres("Il a dit que Ça va") == set()


def test_prefixe_de_cinq_lettres() -> None:
    assert noms_absents("Un rapport de Russie", "Russian forces") == set()  # préfixe « russi »
    assert noms_absents("Une réunion à Berlin", "Berliner Zeitung") == set()
    assert noms_absents("Un rapport de Meta", "Metadata leaks") == {"meta"}  # trop court
    assert noms_absents("Un rapport de Windows", "Windsor castle") == {"windows"}


def test_accents_et_casse() -> None:
    assert noms_absents("Un accord à Genève avec Zoë", "geneve and zoe, ZOE") == set()


def test_date_iso_de_la_citation_appuie_jour_et_mois_de_la_phrase() -> None:
    citation = "Ajoutée au catalogue KEV le 2026-12-07, échéance : 10.12.2026"
    phrase = "La CISA l'a ajoutée le 7 décembre 2026, avec une échéance au 10 décembre 2026."
    assert elements_manquants(phrase, citation) == set()
    assert elements_manquants("Ajoutée le 8 décembre 2026.", citation) == {"8"}
    assert elements_cles("Publié le 2026-12-24.") == {"2026"}  # côté phrase : l'année seule

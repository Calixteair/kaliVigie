import pytest

from kalivigie_worker import canon
from kalivigie_worker.canon import canonical_url, empreinte, html_to_text


@pytest.mark.parametrize(
    ("brut", "attendu"),
    [
        ("HTTPS://Exemple.COM/Page", "https://exemple.com/Page"),
        ("https://a.com/x#section", "https://a.com/x"),
        ("https://a.com/x?utm_source=rss&utm_medium=x&id=3", "https://a.com/x?id=3"),
        ("https://a.com/x?fbclid=1&gclid=2&mc_cid=3&mc_eid=4&ref=5", "https://a.com/x"),
        ("https://a.com/x?UTM_Campaign=z&b=2", "https://a.com/x?b=2"),
        ("https://a.com/x?b=2&a=1", "https://a.com/x?a=1&b=2"),
        ("https://a.com/x?a=2&a=1", "https://a.com/x?a=1&a=2"),
        ("https://a.com/x?vide=&a=1", "https://a.com/x?a=1&vide="),
        ("https://a.com/x/", "https://a.com/x"),
        ("https://a.com/", "https://a.com/"),
        ("https://a.com", "https://a.com/"),
        ("https://a.com:443/x", "https://a.com/x"),
        ("http://a.com:80/x", "http://a.com/x"),
        ("http://a.com:443/x", "http://a.com:443/x"),
        ("https://a.com:8443/x", "https://a.com:8443/x"),
        ("http://a.com/x", "http://a.com/x"),
        ("https://bücher.example/x", "https://xn--bcher-kva.example/x"),
        ("  https://a.com/x  ", "https://a.com/x"),
        ("https://a.com/x?caf%E9=1&utm_source=z", "https://a.com/x?caf%E9=1"),
        ("https://a.com/x?p123", "https://a.com/x?p123"),
        ("https://a.com/x?b=%C3%A9&a=1+2", "https://a.com/x?a=1+2&b=%C3%A9"),
        ("https://a.com/x?%75tm_source=z&a=1", "https://a.com/x?a=1"),
        ("https://a.com/x?&&a=1&", "https://a.com/x?a=1"),
    ],
)
def test_canonical_url(brut: str, attendu: str) -> None:
    assert canonical_url(brut) == attendu


def test_canonical_url_idempotente() -> None:
    url = "HTTPS://A.com:443/x/?b=1&utm_source=z&a=2#f"
    assert canonical_url(canonical_url(url)) == canonical_url(url)


@pytest.mark.parametrize(
    "brut",
    [
        "",
        "pas une url",
        "/relatif",
        "ftp://a.com/x",
        "https://",
        "javascript:alert(1)",
        "https://a.com:abc/x",
        "https://[::1/x",
        "https://trusted.gouv.fr@evil.example/x",
        "https://user:pass@a.com/x",
        "https://a.com@/x",
        'https://a"b.com/x',
        "https://a<b>.com/x",
        "https://a b.com/x",
        "https://a\x01b.com/x",
        "https://a.com/" + "x" * 2000,
        "https://a.com/x?" + "a=1&" * 600,
    ],
)
def test_canonical_url_invalide(brut: str) -> None:
    with pytest.raises(ValueError):
        canonical_url(brut)


def test_html_paragraphes_et_entites() -> None:
    html = "<p>Un &amp; deux</p><p>Trois&nbsp;&eacute;t&eacute;</p>"
    assert html_to_text(html) == "Un & deux\nTrois été"


def test_html_sauts_de_ligne() -> None:
    html = "<h1>Titre</h1><div>a<br>b</div><ul><li>x</li><li>y</li></ul>"
    assert html_to_text(html) == "Titre\na\nb\nx\ny"


def test_html_balises_ignorees() -> None:
    html = (
        "<nav>menu</nav><script>var a = 1;</script><style>p{}</style><noscript>js</noscript>"
        "<p>Corps</p><aside>pub</aside><footer>pied</footer>"
    )
    assert html_to_text(html) == "Corps"


def test_html_ignore_imbrique() -> None:
    assert html_to_text("<nav><div>a</div><nav>b</nav>c</nav><p>ok</p>") == "ok"


def test_canonical_url_limite_de_longueur() -> None:
    url = "https://a.com/" + "x" * (2000 - len("https://a.com/"))
    assert canonical_url(url) == url


def test_html_nav_jamais_refermee_n_avale_pas_le_reste() -> None:
    assert html_to_text("<div><nav>menu</div><p>Corps</p>") == "Corps"
    assert html_to_text("<p>a</p><div><footer>pied<p>b</div><p>suite</p>") == "a\nsuite"


def test_html_ignore_plafonne() -> None:
    long = "x" * 60_000
    texte = html_to_text(f"<nav>menu {long} <p>Corps</p>")
    assert texte.endswith("Corps")
    assert "menu" not in texte


def test_html_ignore_non_ferme_sous_plafond_reste_ignore() -> None:
    assert html_to_text("<nav>menu<p>suite") == ""


def test_html_cellules_et_blocs() -> None:
    assert html_to_text("<table><tr><td>a</td><td>b</td></tr><tr><th>c</th></tr></table>") == (
        "a b\nc"
    )
    assert html_to_text("<blockquote>q</blockquote>x<pre>p</pre>y") == "q\nx\np\ny"


def test_html_taille_maximale() -> None:
    texte = html_to_text("a" * 3_000_000)
    assert len(texte) == canon.HTML_MAX


def test_html_espaces_normalises() -> None:
    assert html_to_text("<p>  a \t  b\n\n c  </p>") == "a b c"


@pytest.mark.parametrize(
    "html",
    [
        "<p>ouvert",
        "<<p>>a</",
        "<div><p>a</div></p></span>",
        "&unknown; &#xZZ; <a href='",
        "",
        "</p>",
    ],
)
def test_html_casse_sans_exception(html: str) -> None:
    assert isinstance(html_to_text(html), str)


def test_html_texte_brut() -> None:
    assert html_to_text("juste du texte") == "juste du texte"


LONG = "Un texte assez long pour dépasser le seuil de deux cents caractères. " * 5


def test_empreinte_texte_long_ignore_url_et_casse() -> None:
    a = empreinte("Titre  Un", LONG, "https://a.com/1")
    b = empreinte("titre un", LONG.upper(), "https://b.com/2")
    assert a == b


def test_empreinte_ponctuation_simplifiee() -> None:
    a = empreinte("Alerte : Fortinet !", LONG, "https://a.com/1")
    b = empreinte("alerte fortinet", LONG.replace(".", ","), "https://a.com/1")
    assert a == b


def test_empreinte_texte_long_different() -> None:
    assert empreinte("T", LONG, "https://a.com/1") != empreinte(
        "T", LONG + " autre", "https://a.com/1"
    )


def test_empreinte_texte_court_depend_de_l_url() -> None:
    assert empreinte("T", "", "https://a.com/1") != empreinte("T", "", "https://a.com/2")
    assert empreinte("T", "court", "https://a.com/1") != empreinte("T", "", "https://a.com/2")


def test_empreinte_texte_court_url_canonisee() -> None:
    a = empreinte("T", "", "https://A.com/1/?utm_source=x")
    assert a == empreinte("T", "", "https://a.com/1")


def test_empreinte_hex_sha256() -> None:
    assert len(empreinte("T", LONG, "https://a.com/")) == 64

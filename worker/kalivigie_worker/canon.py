"""Canonisation d'URL, extraction de texte HTML et empreinte de contenu (sans accès base)."""

from __future__ import annotations

import hashlib
import re
from html.parser import HTMLParser
from urllib.parse import unquote, urlsplit, urlunsplit

_TRACKING_EXACT = frozenset({"fbclid", "gclid", "mc_cid", "mc_eid", "ref"})
_DEFAULT_PORTS = {"http": 80, "https": 443}
SEUIL_TEXTE_COURT = 200
URL_MAX = 2000  # l'index btree de articles.url refuse au-delà d'environ 2,7 Ko
HTML_MAX = 2_000_000
IGNORE_MAX = 50_000  # au-delà, un bloc ignoré jamais refermé est considéré comme perdu

_IGNORED_TAGS = frozenset({"script", "style", "noscript", "nav", "footer", "aside"})
_LINE_TAGS = frozenset(
    {"p", "br", "li", "div", "h1", "h2", "h3", "h4", "h5", "h6"}
    | {"tr", "blockquote", "pre", "table"}
)
_CELL_TAGS = frozenset({"td", "th"})
_VOID_TAGS = frozenset(
    {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "wbr"}
)
_BLANKS = re.compile(r"\s+")
_NON_WORD = re.compile(r"[\W_]+")
_BAD_HOST = re.compile(r'[\s"<>\x00-\x1f\x7f]')


def _is_tracking(segment: str) -> bool:
    lowered = unquote(segment.partition("=")[0]).lower()
    return lowered.startswith("utm_") or lowered in _TRACKING_EXACT


def _canonical_host(parts_host: str) -> str:
    if _BAD_HOST.search(parts_host):
        raise ValueError(f"nom d'hôte invalide : {parts_host!r}")
    try:
        return parts_host.lower().encode("idna").decode("ascii")
    except UnicodeError as exc:
        raise ValueError(f"nom d'hôte invalide : {parts_host!r}") from exc


def _canonical_query(query: str) -> str:
    """Retire les paramètres de suivi et trie le reste, sans décoder ni réencoder."""
    segments = [s for s in query.split("&") if s and not _is_tracking(s)]
    return "&".join(sorted(segments))


def canonical_url(url: str) -> str:
    """URL canonique : schéma/hôte en minuscules, sans fragment ni paramètres de suivi.

    Rejette (ValueError) les URL trop longues, avec identifiants (`user:pass@`) ou à hôte suspect.
    """
    url = url.strip()
    if len(url) > URL_MAX:
        raise ValueError(f"URL trop longue ({len(url)} caractères)")
    try:
        parts = urlsplit(url)
        port = parts.port
        host = parts.hostname
    except ValueError as exc:
        raise ValueError(f"URL invalide : {url!r}") from exc
    scheme = parts.scheme.lower()
    if scheme not in _DEFAULT_PORTS or not host:
        raise ValueError(f"URL invalide (http/https avec hôte requis) : {url!r}")
    if "@" in parts.netloc:
        raise ValueError(f"URL avec identifiants refusée : {url!r}")
    netloc = f"[{host}]" if ":" in host else _canonical_host(host)
    if port is not None and port != _DEFAULT_PORTS[scheme]:
        netloc = f"{netloc}:{port}"
    path = parts.path.rstrip("/") or "/"
    result = urlunsplit((scheme, netloc, path, _canonical_query(parts.query), ""))
    if len(result) > URL_MAX:
        raise ValueError(f"URL trop longue ({len(result)} caractères)")
    return result


class _TextExtractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.chunks: list[str] = []
        self._open: list[str] = []  # éléments ouverts (hors vides)
        self._skip_base: int | None = None  # profondeur de l'élément ignoré en cours
        self._skipped = 0

    def _separator(self, tag: str) -> None:
        if tag in _LINE_TAGS:
            self.chunks.append("\n")
        elif tag in _CELL_TAGS:
            self.chunks.append(" ")

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in _IGNORED_TAGS and self._skip_base is None:
            self._skip_base, self._skipped = len(self._open), 0
        if tag not in _VOID_TAGS:
            self._open.append(tag)
        self._separator(tag)

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self._separator(tag)

    def handle_endtag(self, tag: str) -> None:
        if tag in self._open:
            while self._open.pop() != tag:
                pass
            # fin de l'élément ignoré, ou de son parent s'il n'a jamais été refermé
            if self._skip_base is not None and len(self._open) <= self._skip_base:
                self._skip_base = None
        self._separator(tag)

    def handle_data(self, data: str) -> None:
        if self._skip_base is None:
            self.chunks.append(_BLANKS.sub(" ", data))
            return
        self._skipped += len(data)
        if self._skipped > IGNORE_MAX:
            self._skip_base = None


def html_to_text(html: str) -> str:
    """Texte brut d'un fragment HTML : un paragraphe par ligne, espaces normalisés."""
    parser = _TextExtractor()
    parser.feed((html or "")[:HTML_MAX])
    parser.close()
    lines = (_BLANKS.sub(" ", line).strip() for line in "".join(parser.chunks).split("\n"))
    return "\n".join(line for line in lines if line)


def _normalize(text: str) -> str:
    """Minuscules, ponctuation et espaces réduits à un seul espace."""
    return _NON_WORD.sub(" ", text.casefold()).strip()


def empreinte(titre: str, texte: str, url: str) -> str:
    """sha256 du titre et du texte normalisés (texte court : de l'URL canonique et du titre)."""
    titre_norm = _normalize(titre)
    if len(texte.strip()) < SEUIL_TEXTE_COURT:
        base = f"{canonical_url(url)}\n{titre_norm}"
    else:
        base = f"{titre_norm}\n{_normalize(texte)}"
    return hashlib.sha256(base.encode("utf-8")).hexdigest()

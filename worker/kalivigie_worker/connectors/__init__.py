"""Connecteurs de sources structurées (API lues directement par le worker)."""

from __future__ import annotations

from kalivigie_worker.connectors import cisa_kev, eurlex, hibp, jorf
from kalivigie_worker.connectors.base import Connecteur

CONNECTEURS: dict[str, Connecteur] = {
    "cisa_kev": cisa_kev.fetch,
    "eurlex": eurlex.fetch,
    "hibp": hibp.fetch,
    "jorf": jorf.fetch,
}

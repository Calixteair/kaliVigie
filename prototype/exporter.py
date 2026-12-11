"""Exporte un échantillon réel de la base de dev vers donnees/sujets.json (ignoré par git).

Usage, depuis la racine du dépôt, base de dev démarrée (docker compose start db) :
    worker/.venv/bin/python prototype/exporter.py
Connexion : valeurs de dev de compose.yaml, surchargeables par PGHOST, PGPORT, PGUSER,
PGPASSWORD et PGDATABASE. Le fichier produit contient des extraits d'articles : ne jamais le commiter.
"""
import json
import os
import re
from pathlib import Path

import psycopg
from psycopg.rows import dict_row

DEV = "kalivigie"  # utilisateur, base et mot de passe de dev dans compose.yaml
SORTIE = Path(__file__).parent / "donnees" / "sujets.json"
CIBLE = 170
PAR_DOMAINE_UNE_SOURCE = 24

SELECTION = """
with base as (
  select s.id, s.domaines, s.nb_sources_independantes nb, jsonb_array_length(s.resume) nb_phrases,
         (s.urgent_criticite or s.concerne or exists (select 1 from sujet_articles sa where sa.sujet_id = s.id and sa.urgent)) urgent
  from sujets s where s.etat = 'actif'
), rang as (
  select id, urgent, nb_phrases,
         row_number() over (partition by domaines[1], nb_phrases = 0 order by nb desc, id) rn
  from base
)
select id from rang
where nb_phrases > 0 or urgent or rn <= %(n)s
order by (nb_phrases > 0) desc, urgent desc, id
limit %(cible)s
"""

SUJETS = """
select id, titre, domaines, fiabilite, fiabilite_raisons, importance, nb_sources_independantes,
       resume, resume_verifie, fidelite_controlee, phrases_retirees, contradiction,
       relecture_statut, avertissement, dernier_nouveau_le, maj_le,
       criticite, concerne, urgent_criticite, criticite_raisons
from sujets where id = any(%(ids)s)
"""

ARTICLES = """
select sa.sujet_id, sa.urgent,
       a.id, a.titre, coalesce(a.url_origine, a.url) url, a.publie_le, a.contenu,
       so.nom source, so.niveau::text niveau, so.origine, so.primaire
from sujet_articles sa
join articles a on a.id = sa.article_id
join sources so on so.id = a.source_id
where sa.sujet_id = any(%(ids)s)
order by a.publie_le desc nulls last
"""

EVENEMENTS = """
select sujet_id, description, cree_le from evenements_sujet
where sujet_id = any(%(ids)s) and type = 'nouveau' order by cree_le desc
"""


def extrait(texte: str) -> str:
    propre = re.sub(r"<[^>]+>", " ", texte or "")
    return re.sub(r"\s+", " ", propre).strip()[:300]


def iso(d):
    return d.isoformat() if d else None


def connexion():
    return psycopg.connect(
        host=os.environ.get("PGHOST", "127.0.0.1"), port=int(os.environ.get("PGPORT", "5435")),
        user=os.environ.get("PGUSER", DEV), password=os.environ.get("PGPASSWORD", DEV),
        dbname=os.environ.get("PGDATABASE", DEV), row_factory=dict_row,
    )


def main() -> None:
    with connexion() as conn:
        packs = [{"id": p["id"], "nom": p["nom"]} for p in conn.execute("select id, nom from packs order by nom")]
        ids = [r["id"] for r in conn.execute(SELECTION, {"n": PAR_DOMAINE_UNE_SOURCE, "cible": CIBLE})]
        sujets = {r["id"]: r for r in conn.execute(SUJETS, {"ids": ids})}
        articles: dict[int, list] = {i: [] for i in ids}
        for a in conn.execute(ARTICLES, {"ids": ids}):
            articles[a["sujet_id"]].append({
                "id": a["id"], "titre": a["titre"], "url": a["url"], "source": a["source"],
                "niveau": a["niveau"], "origine": a["origine"], "primaire": a["primaire"],
                "date": iso(a["publie_le"]), "extrait": extrait(a["contenu"]), "urgent": a["urgent"],
            })
        evenements: dict[int, list] = {i: [] for i in ids}
        for e in conn.execute(EVENEMENTS, {"ids": ids}):
            evenements[e["sujet_id"]].append({"date": iso(e["cree_le"]), "description": e["description"]})

    sortie = []
    for i in ids:
        s = sujets[i]
        arts = articles[i]
        sortie.append({
            "id": s["id"], "titre": s["titre"], "domaines": s["domaines"],
            "fiabilite": s["fiabilite"], "raisons": s["fiabilite_raisons"],
            "importance": s["importance"], "sources_independantes": s["nb_sources_independantes"],
            "resume": s["resume"], "resume_verifie": s["resume_verifie"],
            "fidelite_controlee": s["fidelite_controlee"], "phrases_retirees": s["phrases_retirees"],
            "contradiction": s["contradiction"], "relecture": s["relecture_statut"],
            "avertissement": s["avertissement"], "urgent": s["urgent_criticite"] or any(a["urgent"] for a in arts),
            "criticite": s["criticite"], "concerne": s["concerne"], "criticite_raisons": s["criticite_raisons"],
            "dernier_nouveau": iso(s["dernier_nouveau_le"] or s["maj_le"]),
            "evenements": evenements[i], "articles": arts,
        })
    SORTIE.parent.mkdir(exist_ok=True)
    SORTIE.write_text(json.dumps({"packs": packs, "sujets": sortie}, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{len(sortie)} sujets exportés vers {SORTIE}")


if __name__ == "__main__":
    main()

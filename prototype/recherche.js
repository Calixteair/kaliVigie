// Recherche plein texte : insensible aux accents et à la casse, termes surlignés.
import { esc } from "./vues.js";

/** Retire les accents caractère par caractère : la longueur ne change pas, les index restent valides. */
export function normaliser(t) {
  return Array.from(String(t ?? ""), (c) => (c.normalize("NFD").replace(/\p{M}/gu, "")[0] ?? c).toLowerCase()).join("");
}

const textes = (s) => ({
  titre: s.titre,
  resume: s.resume.map((p) => p.phrase),
  articles: s.articles.flatMap((a) => [a.titre, a.extrait]).filter(Boolean),
  sources: [...new Set(s.articles.map((a) => a.source))],
});

const index = new WeakMap();
function indexer(s) {
  if (!index.has(s)) {
    const t = textes(s);
    index.set(s, { titre: normaliser(t.titre), resume: t.resume.map(normaliser), articles: t.articles.map(normaliser), sources: t.sources.map(normaliser), brut: t });
  }
  return index.get(s);
}

export const termesDe = (q) => normaliser(q).split(/\s+/).filter((x) => x.length > 0);

/** Retourne les sujets triés par pertinence : tous les termes doivent apparaître quelque part. */
export function chercher(sujets, q) {
  const termes = termesDe(q);
  if (!termes.length) return [];
  const sortie = [];
  for (const s of sujets) {
    const ix = indexer(s);
    let score = 0;
    const tous = termes.every((t) => {
      const dans = [ix.titre.includes(t) && 6, ix.resume.some((r) => r.includes(t)) && 3, ix.sources.some((r) => r.includes(t)) && 2, ix.articles.some((r) => r.includes(t)) && 1].filter(Boolean);
      score += dans.reduce((a, b) => a + b, 0);
      return dans.length > 0;
    });
    if (tous) sortie.push({ s, score: score + s.importance });
  }
  return sortie.sort((a, b) => b.score - a.score).map((r) => r.s);
}

/** Échappe le texte et entoure les termes trouvés de <mark>. */
export function surligner(texte, termes) {
  const norm = normaliser(texte);
  const plages = [];
  for (const t of termes) {
    for (let i = norm.indexOf(t); i >= 0; i = norm.indexOf(t, i + t.length)) plages.push([i, i + t.length]);
  }
  plages.sort((a, b) => a[0] - b[0]);
  const fusion = [];
  for (const p of plages) {
    const d = fusion[fusion.length - 1];
    if (d && p[0] <= d[1]) d[1] = Math.max(d[1], p[1]); else fusion.push([...p]);
  }
  let html = "";
  let pos = 0;
  for (const [a, b] of fusion) {
    html += `${esc(texte.slice(pos, a))}<mark>${esc(texte.slice(a, b))}</mark>`;
    pos = b;
  }
  return html + esc(texte.slice(pos));
}

/** Première phrase ou extrait qui contient un terme, coupé autour de la première occurrence. */
export function extraitAutour(s, termes, largeur = 150) {
  const { brut } = indexer(s);
  const candidats = [...brut.resume, ...brut.articles];
  const norm = candidats.map(normaliser);
  const i = norm.findIndex((n) => termes.some((t) => n.includes(t)));
  if (i < 0) return "";
  const texte = candidats[i];
  const pos = Math.max(0, Math.min(...termes.map((t) => norm[i].indexOf(t)).filter((p) => p >= 0)));
  const debut = Math.max(0, pos - Math.floor(largeur / 3));
  const bloc = texte.slice(debut, debut + largeur);
  return `${debut > 0 ? "…" : ""}${bloc}${debut + largeur < texte.length ? "…" : ""}`;
}
